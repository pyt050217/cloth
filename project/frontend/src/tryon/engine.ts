/**
 * 试穿引擎：把「人体几何 + 服装规格」变成一组可渲染的网格。
 *
 * 纯 three.js，不依赖 React，也不碰渲染器——因此可以在页面里用，
 * 也可以在无头浏览器里单独跑，验证几何是否正确。
 *
 * 关键约束（都来自实测，改动前先看注释）：
 * 1. 服装必须从人体几何派生并继承 morph target，否则不跟随身形（见 garmentGeometry.ts）。
 * 2. 自带的运动服网格（female_sportsuit01）在试穿时必须隐藏，否则会和试穿的衣服重叠。
 * 3. 所有服装网格共享人体的 morphTargetInfluences，参数一变就一起变形。
 */

import * as THREE from 'three'
import {
  annotateVertices,
  buildHeightfield,
  buildSkirt,
  deriveGarment,
  type TubeOptions,
  type VertexInfo,
} from './garmentGeometry'
import { regionFor, type TubeSpec } from './region'
import type { GarmentSpec } from './spec'
import { TOP_TEMPLATES, buildTop, pickTemplate } from './topSurface'
import { simulateCloth, type SimulateResult } from './cloth/simulate'

export interface TryOnPiece {
  spec: GarmentSpec
  mesh: THREE.Mesh
}

export interface TryOnResult {
  group: THREE.Group
  pieces: TryOnPiece[]
  /** 每件服装实际用于源几何的人体顶点（便于诊断） */
  stats: { id: string; triangles: number }[]
  /** 布料模拟统计（未模拟时为空数组） */
  simulation: SimulateResult[]
}

/** 每种服装的材质参数：布料粗糙无金属，鞋面稍亮。 */
function materialFor(spec: GarmentSpec): THREE.MeshStandardMaterial {
  const color = new THREE.Color(spec.colorHex)
  const isShoe = spec.category === 'shoes'
  return new THREE.MeshStandardMaterial({
    color,
    roughness: isShoe ? 0.55 : 0.82,
    metalness: 0,
    /**
     * 必须单面渲染。
     *
     * 服装是从肤面外推几毫米得到的薄壳，背面就是皮肤。用 DoubleSide 时
     * 会同时画出朝内的内表面（法线翻转、受光不同），在裤腿和大腿上表现为
     * 一道道横向条纹（2026-12-16 实测，改成 FrontSide 后条纹全部消失）。
     * 开口边缘已由 deriveGarment 的折边补上厚度，不需要双面。
     */
    side: THREE.FrontSide,
  })
}

/** 跟着人体一起变形的服装网格。 */
function buildMesh(
  geometry: THREE.BufferGeometry,
  body: THREE.Mesh,
  spec: GarmentSpec,
): THREE.Mesh {
  const mesh = new THREE.Mesh(geometry, materialFor(spec))
  /**
   * 只接收阴影、不投射阴影。
   *
   * 服装是贴着皮肤往外几毫米的薄壳，投射阴影时会和皮肤互相自遮挡，
   * 在布料上留下大片随机黑斑（2026-12-16 实测：关掉投影后立刻干净）。
   * 布料本来也几乎不该在身体上投下阴影，关掉在视觉上更真实。
   */
  mesh.castShadow = false
  mesh.receiveShadow = true
  mesh.frustumCulled = false
  // 服装的 morph 顺序与人体一致，权重在 syncTryOnMorphs 里逐帧对齐
  const count = geometry.morphAttributes.position?.length ?? 0
  mesh.morphTargetInfluences = new Array(count).fill(0)
  const dictionary = geometry.userData.morphDictionary as Record<string, number> | undefined
  mesh.morphTargetDictionary = { ...(dictionary ?? body.morphTargetDictionary ?? {}) }
  mesh.userData.garmentId = spec.id
  return mesh
}

/**
 * 生成试穿内容。
 *
 * @param body 人体网格（必须已经带好 morph target）
 * @param specs 要穿上的服装（已按互斥规则过滤，见 spec.activeGarments）
 */
export interface BuildTryOnOptions {
  /** 传 false 关闭布料模拟（测试/对比用） */
  simulate?: false | import('./cloth/simulate').SimulateOptions
}

export function buildTryOn(
  body: THREE.Mesh,
  specs: GarmentSpec[],
  options?: BuildTryOnOptions,
): TryOnResult {
  const geometry = body.geometry as THREE.BufferGeometry
  const info: VertexInfo[] = annotateVertices(geometry)
  const group = new THREE.Group()
  group.name = 'tryon'
  const pieces: TryOnPiece[] = []
  const stats: { id: string; triangles: number }[] = []
  const simulation: SimulateResult[] = []
  const influences = body.morphTargetInfluences ?? []

  for (const spec of specs) {
    const rule = regionFor(spec)
    const meshes: THREE.Mesh[] = []

    const dictionary = body.morphTargetDictionary ?? {}

    /**
     * 上衣走「躯干水平环 + 肩袖从肤面派生」的两块组合（topSurface，第三版）。
     *
     * 前两版都试过把袖子单独造出来再缝：第一版按角度外拉（A-pose 下拉不到手臂），
     * 第二版沿手臂轴线造管再缝（起点 y 1.20 与缝合环 y 1.31 差 11 cm，缝出飘布）。
     * 第三版不再造袖：肩与手臂在人体表面本来就连续，直接派生并外推即可，
     * 袖根不存在接缝。
     */
    if (spec.category === 'top') {
      const role = pickTemplate(spec.sleeve, spec.fit)
      const built = buildTop(geometry, TOP_TEMPLATES[role])
      const trunkCount = built.trunk.getIndex()?.count ?? 0
      if (trunkCount > 0) meshes.push(buildMesh(built.trunk, body, spec))
      const sleeveCount = built.sleeves?.getIndex()?.count ?? 0
      if (built.sleeves && sleeveCount > 0) meshes.push(buildMesh(built.sleeves, body, spec))
    } else {
      // 躯干管：领口到下摆（或腰头）一圈规则网格，开口是精确水平线
      if (rule.torsoTube) {
        const tube = buildHeightfield(geometry, tubeOptions(rule.torsoTube), dictionary)
        if (tube.getIndex() && tube.getIndex()!.count > 0) meshes.push(buildMesh(tube, body, spec))
      }

      // 袖子 / 鞋 / 领口这类贴合部件：仍从肤面派生
      const bodyGeometry = deriveGarment(geometry, info, {
        select: rule.select,
        offset: rule.offset,
        adjust: rule.adjust,
        snap: rule.snap,
        boundaryOnly: true,
      }, dictionary)
      if (bodyGeometry.getIndex() && bodyGeometry.getIndex()!.count > 0) {
        meshes.push(buildMesh(bodyGeometry, body, spec))
      }
    }

    // 裤腿：每条腿一根管，裆部分开
    if (rule.legTubes) {
      for (const leg of rule.legTubes) {
        const tube = buildHeightfield(geometry, tubeOptions(leg), dictionary)
        if (tube.getIndex() && tube.getIndex()!.count > 0) meshes.push(buildMesh(tube, body, spec))
      }
    }

    // 裙子 / 连衣裙下摆：环形构造
    if (rule.skirt) {
      const skirtGeometry = buildSkirt(geometry, {
        waistY: rule.skirt.waistY,
        hipY: rule.skirt.hipY,
        hemY: rule.skirt.hemY,
        flare: rule.skirt.flare,
        clearance: rule.skirt.clearance,
      }, body.morphTargetDictionary ?? {})
      if (skirtGeometry.getIndex() && skirtGeometry.getIndex()!.count > 0) {
        meshes.push(buildMesh(skirtGeometry, body, spec))
      }
    }

    if (meshes.length === 0) {
      stats.push({ id: spec.id, triangles: 0 })
      continue
    }
    /**
     * 布料模拟：同一件衣服的每一块几何**各自**模拟。
     *
     * 试过先把多块合并成一张网格再模拟，结果更糟：合并时各块的绕序/法线
     * 不一致，模拟方向跟着错乱，上衣与裤子互相穿插、大面积破洞
     * （2026-12-17 实测）。逐块模拟时每块都贴着同一副人体、用同一个 gap，
     * 最终会稳定在同一层，接缝处的重叠是正常的衣物层次。
     *
     * 模拟只在生成时跑一次（有限步数），结果写回几何后即停——
     * 不做每帧仿真（需求：1 核 1 GB 服务器 + 普通电脑浏览器）。
     */
    if (options?.simulate !== false) {
      for (const mesh of meshes) {
        simulation.push(simulateCloth(geometry, influences, mesh.geometry, options?.simulate || {}))
      }
    }

    let triangles = 0
    for (const mesh of meshes) {
      triangles += (mesh.geometry.getIndex()?.count ?? 0) / 3
      group.add(mesh)
      pieces.push({ spec, mesh })
    }
    stats.push({ id: spec.id, triangles })
  }
  return { group, pieces, stats, simulation }
}

/** TubeSpec → buildHeightfield 的参数；xRange 由腿管决定。 */
function tubeOptions(spec: TubeSpec): TubeOptions {
  return {
    yStart: spec.yStart,
    yEnd: spec.yEnd,
    layers: spec.layers,
    sectors: spec.sectors,
    clearance: (y: number) => spec.clearance(y),
    include: spec.include ? (angle: number) => spec.include!(angle) : undefined,
    xRange: spec.xRange,
    freeBelow: spec.freeBelow,
  }
}

/** 把人体当前的 morph 权重同步到所有服装。 */
export function syncTryOnMorphs(pieces: TryOnPiece[], body: THREE.Mesh): void {
  const influences = body.morphTargetInfluences
  if (!influences) return
  for (const piece of pieces) {
    if (!piece.mesh.morphTargetInfluences) continue
    for (let i = 0; i < piece.mesh.morphTargetInfluences.length; i += 1) {
      piece.mesh.morphTargetInfluences[i] = influences[i] ?? 0
    }
  }
}

/** 释放整组试穿网格的几何与材质。 */
export function disposeTryOn(result: TryOnResult): void {
  for (const piece of result.pieces) {
    piece.mesh.geometry.dispose()
    const material = piece.mesh.material
    if (Array.isArray(material)) material.forEach((m) => m.dispose())
    else material.dispose()
  }
}

/** 自带运动服网格的名字；试穿时隐藏它，避免与试穿衣服重叠。 */
export function isBundledClothMesh(name: string): boolean {
  return /sportsuit/i.test(name)
}

/**
 * 把人体当前的 morph 权重同步到「其他身体部件」（眉毛、睫毛、眼球）。
 *
 * 为什么必须做：身高 morph 会整体放大人体，但 eyebrow001 / eyelashes01 /
 * high-poly 三个网格各自也有 height_inc/height_dec。只给人体 BodyClean 设置权重时，
 * 头被拉高了、眉毛和睫毛却停在原位，渲染出来是下巴处一团黑色残留
 * （2026-12-16 实测，侧视尤其明显）。
 *
 * 按名称匹配权重，不按索引：high-poly 只有 2 个 morph（height_inc/height_dec），
 * 索引与人体不同。
 */
export function syncPartMorphs(
  root: THREE.Object3D,
  weights: Record<string, number>,
): void {
  root.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh || !mesh.morphTargetDictionary || !mesh.morphTargetInfluences) return
    if (isBundledClothMesh(mesh.name)) return
    for (const [name, index] of Object.entries(mesh.morphTargetDictionary)) {
      const value = weights[name]
      if (value === undefined) continue
      mesh.morphTargetInfluences[index] = value
    }
  })
}
