/**
 * 人体正面渲染与锚点投影。
 *
 * 试穿预览需要一个「标准正面」的人体图，以及知道肩、腰、下摆在图中的像素位置。
 * 用**正交相机**渲染正面，3D 世界坐标到像素就是线性映射，锚点可以直接算出来，
 * 不必依赖屏幕空间拾取。
 */

import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { BASE, actualMeasurements, morphWeights, type AvatarParams } from '../avatar/parametrics'
import {
  isBodyMesh,
  preloadSkinTextures,
  prepareAvatarScene,
  skinIdFromHex,
} from '../avatar/modelV9'

import type { Point } from './tps'
import type { BodyAnchors } from './composite'

export const PARAM_AVATAR_URL = '/avatar/v9/avatar_v9_main.glb'

export type { BodyAnchors }

export interface BodyRender {
  /** 合成后的画面（人体 + 背景） */
  canvas: HTMLCanvasElement
  /** 人体轮廓遮罩 alpha（每像素一个字节） */
  anchors: BodyAnchors
  /** 渲染耗时（毫秒） */
  renderMs: number
}

export interface RenderOptions {
  width?: number
  height?: number
  /** 背景色；试穿预览用浅色，避免与肤色混淆 */
  background?: string
}

let cachedScene: THREE.Group | null = null

async function loadBodyScene(): Promise<THREE.Group> {
  if (cachedScene) return cachedScene.clone(true)
  const gltf = await new Promise<{ scene: THREE.Group }>((resolve, reject) => {
    new GLTFLoader().load(
      PARAM_AVATAR_URL,
      (g) => resolve({ scene: g.scene }),
      undefined,
      (e) => reject(e),
    )
  })
  cachedScene = gltf.scene
  return gltf.scene.clone(true)
}

/** 与 3D 展示共用的整备流程：morph + 肤色贴图 + 材质整理。 */
async function prepare(scene: THREE.Object3D, params: AvatarParams): Promise<void> {
  // 必须等贴图真正加载完，否则材质会拿到没有 image 的 Texture，渲染成黑色
  const textures = await preloadSkinTextures(new THREE.TextureLoader())
  prepareAvatarScene(
    scene,
    morphWeights(params) as unknown as Record<string, number>,
    skinIdFromHex(params.skin),
    textures,
  )
}

/**
 * 只保留人体网格，其余（服装 / 头发 / 眼眉睫）从轮廓计算中移除。
 *
 * v9 的服装与发型是独立网格，若一起参与轮廓渲染，
 * 头发会顶到头顶、服装会撑宽腰臀，算出来的肩宽、腰围都是错的。
 */
function isolateBodyMesh(scene: THREE.Object3D): THREE.Object3D {
  const clone = scene.clone(true)
  const drop: THREE.Object3D[] = []
  clone.traverse((o) => {
    const m = o as THREE.Mesh
    if (m.isMesh && !isBodyMesh(m)) drop.push(o)
  })
  for (const o of drop) o.parent?.remove(o)
  return clone
}

/**
 * 渲染人体正面并返回锚点。
 *
 * 相机：正交，视野高度 = 身高 × 1.12，因此像素与米之间是固定比例。
 */
export async function renderBodyFront(params: AvatarParams, options: RenderOptions = {}): Promise<BodyRender> {
  const started = performance.now()
  const width = options.width ?? 480
  const height = options.height ?? 720
  const background = options.background ?? '#f4f0e8'

  const scene = await loadBodyScene()
  await prepare(scene, params)
  scene.updateMatrixWorld(true)

  // 身高来自标定 + 当前权重，与 3D 几何一致
  const actual = actualMeasurements(morphWeights(params))
  const bodyHeight = actual.height

  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false })
  renderer.setPixelRatio(1)
  renderer.setSize(width, height)
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.05
  renderer.setClearColor(new THREE.Color(background), 1)

  const viewHeight = bodyHeight * 1.12
  const camera = new THREE.OrthographicCamera(
    (-viewHeight * width) / height / 2,
    (viewHeight * width) / height / 2,
    viewHeight / 2,
    -viewHeight / 2,
    0.01,
    10,
  )
  // 正面相机必须在 +Z 一侧。
  // 2026-12-16 用最小复现测试确认：相机在 +Z 看到脸与 V 领正面，
  // 在 -Z 看到后脑勺与背部。GLB 的节点无旋转，朝向由几何本身决定。
  camera.position.set(0, bodyHeight / 2, 3)
  camera.lookAt(0, bodyHeight / 2, 0)

  // 光必须从相机同一侧（-Z）打过来，否则正面全在阴影里，
  // 渲染出来像一张黑脸（2026-12-16 实测）。
  const key = new THREE.DirectionalLight(0xfff1dd, 2.0)
  key.position.set(1.6, bodyHeight + 1.2, 2.2)
  const fill = new THREE.DirectionalLight(0xeef3ff, 0.75)
  fill.position.set(-1.8, bodyHeight * 0.9, 1.6)
  const ambient = new THREE.AmbientLight(0xffffff, 0.62)
  scene.parent?.remove(scene)
  const root = new THREE.Scene()
  root.background = new THREE.Color(background)
  root.add(scene, key, fill, ambient)

  renderer.render(root, camera)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  canvas.getContext('2d')!.drawImage(renderer.domElement, 0, 0)

  // 轮廓遮罩：用纯白平涂再渲染一次，白色 = 人体
  // 轮廓只取人体：v9 的服装与发型是独立网格，不能算进人体尺寸
  const silhouette = renderSilhouette(isolateBodyMesh(scene), camera, width, height, bodyHeight)
  renderer.dispose()

  const anchors = computeAnchors(bodyHeight, viewHeight, width, height, silhouette)
  return { canvas, anchors, renderMs: performance.now() - started }
}

/** 用 MeshBasicMaterial 平涂渲染，得到人体 alpha 遮罩。 */
function renderSilhouette(
  scene: THREE.Object3D,
  camera: THREE.Camera,
  width: number,
  height: number,
  bodyHeight: number,
): Uint8ClampedArray {
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true })
  renderer.setPixelRatio(1)
  renderer.setSize(width, height)
  renderer.setClearColor(0x000000, 0)
  const root = new THREE.Scene()
  const clone = scene.clone(true)
  const white = new THREE.MeshBasicMaterial({ color: 0xffffff })
  clone.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (mesh.isMesh) mesh.material = white
  })
  root.add(clone)
  renderer.render(root, camera)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!
  ctx.drawImage(renderer.domElement, 0, 0)
  const data = ctx.getImageData(0, 0, width, height).data
  const alpha = new Uint8ClampedArray(width * height)
  for (let i = 0; i < alpha.length; i++) alpha[i] = data[i * 4 + 3]
  renderer.dispose()
  void bodyHeight
  return alpha
}

/**
 * 由实测围度与身高推算正面锚点。
 *
 * 使用人体比例常数的近似值（肩高 0.82H、腰高 0.62H、胯高 0.50H），
 * 横向宽度取实测肩宽 / 围度换算的宽度，再投影到像素。
 */
function computeAnchors(
  bodyHeight: number,
  viewHeight: number,
  width: number,
  height: number,
  silhouette: Uint8ClampedArray,
): BodyAnchors {
  // 世界 → 像素：正交相机，纵向覆盖 viewHeight，中心在 bodyHeight/2
  const pxPerM = height / viewHeight
  const toPx = (xM: number, yM: number): Point => [
    width / 2 + xM * pxPerM,
    height / 2 - (yM - bodyHeight / 2) * pxPerM,
  ]

  const H = bodyHeight

  /**
   * 按高度扫描轮廓，得到躯干左右边界（像素）。
   *
   * 比用固定比例更准：人的姿态是 T-pose，手臂会干扰，所以只在水平中心
   * ±35% 宽度内取「连续段」，并从中心向外走，遇到空隙就停。
   */
  const torsoEdgesAt = (yPx: number): { left: number; right: number } | null => {
    const row = Math.round(yPx)
    if (row < 0 || row >= height) return null
    const mid = width >> 1
    let left = mid
    let right = mid
    const limit = Math.round(width * 0.35)
    while (left > mid - limit && silhouette[row * width + left - 1] > 40) left--
    while (right < mid + limit && silhouette[row * width + right + 1] > 40) right++
    if (right - left < width * 0.04) return null
    return { left, right }
  }

  /** 在某一高度的躯干半宽（米），用轮廓反推而不是估算公式。 */
  const torsoHalfAt = (worldY: number): number => {
    const yPx = height / 2 - (worldY - bodyHeight / 2) * pxPerM
    const e = torsoEdgesAt(yPx)
    return e ? (e.right - e.left) / 2 / pxPerM : 0
  }

  // 关键高度（按人体比例）：肩 0.82H、胸 0.745H、腰 0.63H、下摆 0.545H
  const shoulderY = H * 0.82
  const waistY = H * 0.63
  const hemY = H * 0.545
  const cuffY = H * 0.72

  const shoulderHalf = torsoHalfAt(shoulderY) * 1.06
  const waistHalf = torsoHalfAt(waistY)
  const hemHalf = torsoHalfAt(hemY) * 1.04
  const cuffHalf = torsoHalfAt(cuffY) * 1.85

  const neckY = H * 0.855
  return {
    neck: toPx(0, neckY),
    shoulderL: toPx(-shoulderHalf, shoulderY),
    shoulderR: toPx(shoulderHalf, shoulderY),
    cuffL: toPx(-cuffHalf, cuffY),
    cuffR: toPx(cuffHalf, cuffY),
    waistL: toPx(-waistHalf, waistY),
    waistR: toPx(waistHalf, waistY),
    hemL: toPx(-hemHalf, hemY),
    hemR: toPx(hemHalf, hemY),
    silhouette,
    width,
    height,
  }
}

/** 下装试穿需要的锚点：腰头、胯、脚踝。 */
export interface LowerAnchors {
  waistL: Point
  waistR: Point
  hipL: Point
  hipR: Point
  hemL: Point
  hemR: Point
}

export function lowerAnchors(anchors: BodyAnchors, bodyHeightM: number): LowerAnchors {
  const m = (worldY: number): Point => {
    // 复用正交投影：纵向从 0（脚）到 bodyHeightM（头顶）
    const t = 1 - worldY / bodyHeightM
    return [anchors.width / 2, t * anchors.height]
  }
  void m
  // 直接用躯干锚点与身高比例推算下半身位置
  const H = bodyHeightM
  const pxPerM = anchors.height / (H * 1.12)
  const toPx = (xM: number, yM: number): Point => [
    anchors.width / 2 + xM * pxPerM,
    anchors.height / 2 - (yM - H / 2) * pxPerM,
  ]
  const waistY = H * 0.63
  const hipY = H * 0.5
  const ankleY = H * 0.06
  // 用轮廓在对应高度实测左右边界，比固定系数准确。
  const edgesAt = (yPx: number): { left: number; right: number } | null => {
    const row = Math.round(yPx)
    if (row < 0 || row >= anchors.height) return null
    let left = -1
    let right = -1
    for (let x = 0; x < anchors.width; x++) {
      if (anchors.silhouette[row * anchors.width + x] > 40) {
        if (left < 0) left = x
        right = x
      }
    }
    return left >= 0 ? { left, right } : null
  }
  const yPxOf = (worldY: number) => anchors.height / 2 - (worldY - H / 2) * pxPerM
  const waistEdge = edgesAt(yPxOf(waistY))
  const hipEdge = edgesAt(yPxOf(hipY))
  const ankleEdge = edgesAt(yPxOf(ankleY))

  return {
    waistL: waistEdge ? [waistEdge.left, yPxOf(waistY)] : toPx(-0.14, waistY),
    waistR: waistEdge ? [waistEdge.right, yPxOf(waistY)] : toPx(0.14, waistY),
    hipL: hipEdge ? [hipEdge.left, yPxOf(hipY)] : toPx(-0.17, hipY),
    hipR: hipEdge ? [hipEdge.right, yPxOf(hipY)] : toPx(0.17, hipY),
    hemL: ankleEdge ? [ankleEdge.left, yPxOf(ankleY)] : toPx(-0.11, ankleY),
    hemR: ankleEdge ? [ankleEdge.right, yPxOf(ankleY)] : toPx(0.11, ankleY),
  }
}

/** 供界面显示的实测摘要。 */
export function bodySummary(params: AvatarParams): string {
  const m = actualMeasurements(morphWeights(params))
  return `身高 ${(m.height * 100).toFixed(0)} · 胸 ${(m.bust * 100).toFixed(0)} · 腰 ${(m.waist * 100).toFixed(0)} · 臀 ${(m.hip * 100).toFixed(0)} cm`
}

export { BASE }
