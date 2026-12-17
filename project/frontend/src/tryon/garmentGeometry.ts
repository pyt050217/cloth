/**
 * 试穿：从人体网格派生服装几何。
 *
 * ## 为什么不让服装是独立建模的网格
 * v9 人体带 10 个形态键（肩/胸/腰/臀/身高的 inc 与 dec）。
 * 独立网格不会跟着这些形态键变形——身高一拉长，裤子还停在原处（穿模或悬空）。
 * 旧版资产（MHCLO 服装）实测就是这样：人体高 1.66 m 时衣服高 1.34 m，
 * 人体拉到 1.91 m 后衣服仍是 1.34 m。
 *
 * 所以这里的做法是：**服装 = 人体表面的一部分，沿法线向外推开一段距离**，
 * 并原样继承人体的 morph target（顶点位移）。
 * 好处：
 *   - 衣服与皮肤同源，永不穿模；
 *   - 任何形态键（含身高整体拉伸）都会精确带动衣服；
 *   - 不需要为每种身形重新拟合。
 *
 * ## 边界
 * 推开后的开口边缘会露出「纸片感」，所以给边界补一圈向内收的厚度带（rim）。
 * 裙摆这类没有对应贴身表面的部分，用环形采样单独构造（见 buildSkirt），
 * 环上的形态键位移从人体同一高度复制，保证跟随臀围/身高变化。
 */

import * as THREE from 'three'

/** 每个顶点在人体局部坐标里的附加信息，供区域筛选使用。 */
export interface VertexInfo {
  index: number
  x: number
  y: number
  z: number
  /** 沿手臂轴线的参数（0=肩关节，1=手腕）；非手臂顶点通常为负 */
  armT: number
  /** 到手臂轴线的垂直距离（米） */
  armDist: number
  /** 属于左腿(-1)/右腿(1)/躯干中线(0) */
  legSide: -1 | 0 | 1
}

export interface ArmAxis {
  origin: THREE.Vector3
  direction: THREE.Vector3
  length: number
}

/**
 * 实测的右臂轴线（v9 基础网格，面朝 +Z、A-pose）。
 * 左臂由 x 取绝对值后共用同一条轴线。数值由
 * scripts/analyze_avatar_geometry.py 量出。
 */
export const RIGHT_ARM_AXIS: ArmAxis = {
  origin: new THREE.Vector3(0.198, 1.201, -0.061),
  direction: new THREE.Vector3(0.492, -0.653, 0.576).normalize(),
  length: 0.554,
}

export interface BodyLandmarks {
  height: number
  /** 颈根（肩线上缘） */
  neckY: number
  /** 肩关节高度 */
  shoulderY: number
  /** 腋下：躯干与手臂分开的位置 */
  armpitY: number
  /** 腰最细处 */
  waistY: number
  /** 臀最宽处 */
  hipY: number
  /** 裆部：双腿开始分开 */
  crotchY: number
  kneeY: number
  ankleY: number
}

/** v9 基础网格实测值（米）。 */
export const BODY_LANDMARKS: BodyLandmarks = {
  height: 1.5517,
  neckY: 1.325,
  shoulderY: 1.201,
  armpitY: 1.12,
  waistY: 1.075,
  hipY: 0.78,
  crotchY: 0.72,
  kneeY: 0.44,
  ankleY: 0.12,
}

/** 给每个顶点标注手臂轴线参数与左右腿。 */
export function annotateVertices(geometry: THREE.BufferGeometry): VertexInfo[] {
  const position = geometry.getAttribute('position')
  const out: VertexInfo[] = []
  const axis = RIGHT_ARM_AXIS
  const v = new THREE.Vector3()
  for (let i = 0; i < position.count; i += 1) {
    const x = position.getX(i)
    const y = position.getY(i)
    const z = position.getZ(i)
    // 右臂用原坐标，左臂镜像取绝对值后共用右侧轴线
    v.set(Math.abs(x), y, z).sub(axis.origin)
    const along = v.dot(axis.direction)
    const t = along / axis.length
    const dist = v.clone().sub(axis.direction.clone().multiplyScalar(along)).length()
    out.push({
      index: i,
      x,
      y,
      z,
      armT: t,
      armDist: dist,
      legSide: x < -0.02 ? -1 : x > 0.02 ? 1 : 0,
    })
  }
  return out
}

export interface DeriveOptions {
  /** 选中哪些顶点；只有三个顶点都选中的三角形才会保留 */
  select: (info: VertexInfo) => boolean
  /** 沿法线向外推开的距离（米），可随位置变化以做出宽松版型 */
  offset: (info: VertexInfo) => number
  /** 可选：对最终位置再做修正（例如把鞋底压平） */
  adjust?: (point: THREE.Vector3, info: VertexInfo) => void
  /**
   * 可选：把靠近开口边界的顶点吸附到边界上。
   *
   * 为什么需要：顶点是按人体原始网格分布的，按高度「切」一条边必然参差，
   * 直接渲染出来下摆/袖口/裤脚是锯齿（2026-12-16 实测）。
   * 把边界带内的顶点拉到同一高度/同一轴线位置后，开口就成了一条整齐的线。
   *
   * `boundaryOnly` 为 true 时，只有**真正位于开口边界上**的顶点会被吸附。
   * 这很关键：下摆以上 2 cm 的顶点如果也被拉下来，布料侧面就会向内塌陷，
   * 渲染出一道道阶梯状缺口（2026-12-16 实测，下摆两侧各缺一块）。
   */
  snap?: (point: THREE.Vector3, info: VertexInfo) => void
  boundaryOnly?: boolean
  /** 是否在开口边界补厚度带；默认 true */
  rim?: boolean
}

/** 找边界边（只被一个三角形使用的边）。 */
function borderEdges(indices: number[]): { a: number; b: number }[] {
  const seen = new Map<string, { a: number; b: number; count: number }>()
  for (let t = 0; t < indices.length; t += 3) {
    const tri = [indices[t], indices[t + 1], indices[t + 2]]
    for (let k = 0; k < 3; k += 1) {
      const a = tri[k]
      const b = tri[(k + 1) % 3]
      const key = a < b ? `${a}_${b}` : `${b}_${a}`
      const hit = seen.get(key)
      if (hit) hit.count += 1
      else seen.set(key, { a: Math.min(a, b), b: Math.max(a, b), count: 1 })
    }
  }
  return [...seen.values()].filter((edge) => edge.count === 1).map(({ a, b }) => ({ a, b }))
}

interface BuiltGeometry {
  positions: number[]
  normals: number[]
  indices: number[]
  /** 目标顶点 → 人体源顶点（复制 morph 位移用） */
  sourceOf: number[]
  /**
   * 可选：管状布料的 morph 位移换算。
   * 返回该顶点的方位向量 (cos, sin) 与「布料半径 / 皮肤半径」的比例，
   * 使布料在围度变化时按比例外扩，而不是复制皮肤顶点的位移。
   */
  morphScale?: (dst: number) => { cos: number; sin: number; scale: number }
}

/**
 * 组装几何并复制 morph target。
 *
 * 每个输出顶点都登记了它来自人体的哪个顶点，morph 位移按该源顶点复制，
 * 因此布料与折边永远和皮肤同步变形，形态变化时不会裂开。
 */
/**
 * 组装几何并复制 morph target。
 *
 * 每个输出顶点都登记了它来自人体的哪个顶点，morph 位移按该源顶点复制，
 * 因此布料与折边永远和皮肤同步变形，形态变化时不会裂开。
 *
 * `dictionary` 必须由调用方传入：three.js 把 morphTargetDictionary 放在 Mesh 上，
 * 不在 BufferGeometry 上，派生时只能从人体 Mesh 取。
 */
function finalize(
  body: THREE.BufferGeometry,
  built: BuiltGeometry,
  dictionary: Record<string, number>,
): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry()
  const count = built.positions.length / 3
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(built.positions, 3))
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(built.normals, 3))
  geometry.setIndex(built.indices)

  const morphs = body.morphAttributes.position ?? []
  morphs.forEach((morph, targetIndex) => {
    const data = new Float32Array(count * 3)
    for (let dst = 0; dst < count; dst += 1) {
      const src = built.sourceOf[dst]
      if (src === undefined) continue
      if (built.morphScale) {
        /**
         * 管状布料（高度图重建）的 morph 位移换算。
         *
         * 不能直接复制源顶点位移：管上的顶点位置是按「环心 + 半径 + 放量」
         * 重算的，和源顶点不重合；直接复制会让布料在围度大幅变化时被拉进皮肤
         * （2026-12-16 实测：丰满体型胸前、腰侧成片黑斑）。
         *
         * 也不能只沿自身方位径向放大：胸围 morph 主要让前胸**向前**凸，
         * 方位不一定是正前，按方位缩放后仍会穿模。
         *
         * 正确做法：取源顶点位移在布料方位上的**切向投影**，横向分量按
         * 「布料半径 / 皮肤半径」放大（布料在皮肤外侧，随围度增减同比例外移），
         * 沿方位的切向分量原样保留，竖直分量原样保留。
         */
        const meta = built.morphScale(dst)
        const dx = morph.getX(src)
        const dy = morph.getY(src)
        const dz = morph.getZ(src)
        const radial = dx * meta.cos + dz * meta.sin
        // 切向（垂直于方位）的分量：原样保留，让布料跟着皮肤侧向滑动
        const tx = dx - meta.cos * radial
        const tz = dz - meta.sin * radial
        const grown = radial * meta.scale
        data[dst * 3] = meta.cos * grown + tx
        data[dst * 3 + 1] = dy
        data[dst * 3 + 2] = meta.sin * grown + tz
        continue
      }
      data[dst * 3] = morph.getX(src)
      data[dst * 3 + 1] = morph.getY(src)
      data[dst * 3 + 2] = morph.getZ(src)
    }
    geometry.morphAttributes.position = geometry.morphAttributes.position ?? []
    geometry.morphAttributes.position[targetIndex] = new THREE.BufferAttribute(data, 3)
  })
  geometry.morphTargetsRelative = true
  /** 名称 → 索引，供渲染层给 Mesh 设置 morphTargetDictionary。 */
  geometry.userData.morphDictionary = { ...dictionary }
  geometry.computeBoundingSphere()
  return geometry
}

/**
 * 从人体网格派生一件服装。
 *
 * 顶点位置 = 原位置 + 法线 × offset。只保留三个顶点都被选中的三角形，
 * 避免出现撕裂的锯齿边。
 */
export function deriveGarment(
  body: THREE.BufferGeometry,
  info: VertexInfo[],
  options: DeriveOptions,
  dictionary: Record<string, number> = {},
): THREE.BufferGeometry {
  const position = body.getAttribute('position') as THREE.BufferAttribute
  const normal = body.getAttribute('normal') as THREE.BufferAttribute
  const index = body.getIndex()
  if (!index) throw new Error('人体几何必须带索引')

  const selected = new Uint8Array(position.count)
  for (let i = 0; i < position.count; i += 1) selected[i] = options.select(info[i]) ? 1 : 0

  const remap = new Map<number, number>()
  const sourceOf: number[] = []
  const positions: number[] = []
  const normals: number[] = []
  const indices: number[] = []
  const tmp = new THREE.Vector3()
  // 记录哪些输出顶点可以吸附：boundaryOnly 时先建完全部三角形，
  // 再按「开口边界」筛选，不能在建顶点时边建边判。
  const emit = (src: number): number => {
    const hit = remap.get(src)
    if (hit !== undefined) return hit
    const meta = info[src]
    const nx = normal.getX(src)
    const ny = normal.getY(src)
    const nz = normal.getZ(src)
    const d = options.offset(meta)
    tmp.set(position.getX(src) + nx * d, position.getY(src) + ny * d, position.getZ(src) + nz * d)
    if (!options.boundaryOnly) options.snap?.(tmp, meta)
    options.adjust?.(tmp, meta)
    const dst = sourceOf.length
    remap.set(src, dst)
    sourceOf.push(src)
    positions.push(tmp.x, tmp.y, tmp.z)
    normals.push(nx, ny, nz)
    return dst
  }

  for (let t = 0; t < index.count; t += 3) {
    const a = index.getX(t)
    const b = index.getX(t + 1)
    const c = index.getX(t + 2)
    if (!selected[a] || !selected[b] || !selected[c]) continue
    indices.push(emit(a), emit(b), emit(c))
  }
  if (indices.length === 0) return new THREE.BufferGeometry()

  // 边界顶点吸附：只处理真正在开口边上的顶点
  if (options.boundaryOnly && options.snap) {
    const onBorder = new Set<number>()
    for (const edge of borderEdges(indices)) {
      onBorder.add(edge.a)
      onBorder.add(edge.b)
    }
    for (const dst of onBorder) {
      const src = sourceOf[dst]
      const meta = info[src]
      const point = new THREE.Vector3(positions[dst * 3], positions[dst * 3 + 1], positions[dst * 3 + 2])
      options.snap(point, meta)
      positions[dst * 3] = point.x
      positions[dst * 3 + 1] = point.y
      positions[dst * 3 + 2] = point.z
    }
  }

  if (options.rim !== false) {
    const border = borderEdges(indices)
    for (const edge of border) {
      // 内圈顶点：位置向内收，法线朝内，用来做出折边的厚度感
      const inner = (outer: number): number => {
        const src = sourceOf[outer]
        const meta = info[src]
        const nx = normal.getX(src)
        const ny = normal.getY(src)
        const nz = normal.getZ(src)
        const d = options.offset(meta) * 0.3
        tmp.set(position.getX(src) + nx * d, position.getY(src) + ny * d, position.getZ(src) + nz * d)
        options.adjust?.(tmp, meta)
        const dst = sourceOf.length
        sourceOf.push(src)
        positions.push(tmp.x, tmp.y, tmp.z)
        normals.push(-nx, -ny, -nz)
        return dst
      }
      const ia = inner(edge.a)
      const ib = inner(edge.b)
      indices.push(edge.a, ib, edge.b, edge.a, ia, ib)
    }
  }
  return finalize(body, { positions, normals, indices, sourceOf }, dictionary)
}

/** 一圈截面样本。 */
export interface RingSample {
  angle: number
  radius: number
  centerX: number
  centerZ: number
  sourceIndex: number
}/** 取人体某高度处的一圈截面（只取躯干，排除手臂），按角度排序。 */
export function sampleRing(body: THREE.BufferGeometry, y: number, band = 0.02): RingSample[] {
  const position = body.getAttribute('position') as THREE.BufferAttribute
  const raw: { angle: number; radius: number; x: number; z: number; index: number }[] = []
  let cx = 0
  let cz = 0
  for (let i = 0; i < position.count; i += 1) {
    if (Math.abs(position.getY(i) - y) > band) continue
    const px = position.getX(i)
    if (Math.abs(px) > 0.19) continue // 手臂
    const pz = position.getZ(i)
    raw.push({ angle: 0, radius: 0, x: px, z: pz, index: i })
    cx += px
    cz += pz
  }
  if (raw.length === 0) return []
  cx /= raw.length
  cz /= raw.length
  for (const point of raw) {
    point.radius = Math.hypot(point.x - cx, point.z - cz)
    point.angle = Math.atan2(point.z - cz, point.x - cx)
  }
  raw.sort((a, b) => a.angle - b.angle)
  // 按角度分桶取中位半径，得到均匀的一圈
  const buckets = 72
  const out: RingSample[] = []
  for (let b = 0; b < buckets; b += 1) {
    const lo = -Math.PI + (b / buckets) * Math.PI * 2
    const hi = -Math.PI + ((b + 1) / buckets) * Math.PI * 2
    const inBucket = raw.filter((point) => point.angle >= lo && point.angle < hi)
    if (inBucket.length === 0) continue
    // 用最靠外的一点，避免衣物贴着内侧顶点被拉进身体
    inBucket.sort((a, b2) => b2.radius - a.radius)
    const pick = inBucket[0]
    out.push({
      angle: (lo + hi) / 2,
      radius: pick.radius,
      centerX: cx,
      centerZ: cz,
      sourceIndex: pick.index,
    })
  }
  return out
}

/**
 * 构造裙子：从腰线沿身体表面下到臀线，再从臀线向下外扩成 A 字。
 *
 * 腰线以上跟随真实体表（所以腰细就收腰），臀线以下不再有体表可依，
 * 按 `flare` 线性放大。环上的形态键位移取自同高度的体表顶点，
 * 因此臀围或身高变化时裙摆跟着动。
 */
export function buildSkirt(
  body: THREE.BufferGeometry,
  options: { waistY: number; hipY: number; hemY: number; flare: number; clearance: number },
  dictionary: Record<string, number> = {},
): THREE.BufferGeometry {
  const base = sampleRing(body, options.hipY)
  if (base.length === 0) return new THREE.BufferGeometry()
  const segments = 16
  const positions: number[] = []
  const normals: number[] = []
  const sourceOf: number[] = []
  const indices: number[] = []

  // 每一层的半径与环心：臀线以上查体表，以下按 flare 放大
  const layers: { y: number; radii: number[]; cx: number; cz: number }[] = []
  for (let s = 0; s <= segments; s += 1) {
    const k = s / segments
    const y = options.waistY + (options.hemY - options.waistY) * k
    if (y >= options.hipY) {
      const ring = sampleRing(body, y)
      if (ring.length > 0) {
        layers.push({
          y,
          radii: base.map((sample) => nearestRadius(ring, sample.angle)),
          cx: ring[0].centerX,
          cz: ring[0].centerZ,
        })
        continue
      }
    }
    const below = Math.max(0, (options.hipY - y) / Math.max(1e-6, options.hipY - options.hemY))
    const grow = 1 + (options.flare - 1) * below
    layers.push({
      y,
      radii: base.map((sample) => (sample.radius + options.clearance) * grow),
      cx: base[0].centerX,
      cz: base[0].centerZ,
    })
  }

  for (let s = 0; s <= segments; s += 1) {
    const layer = layers[s]
    for (let i = 0; i < base.length; i += 1) {
      const sample = base[i]
      const r = layer.radii[i]
      positions.push(
        layer.cx + Math.cos(sample.angle) * r,
        layer.y,
        layer.cz + Math.sin(sample.angle) * r,
      )
      normals.push(Math.cos(sample.angle), 0, Math.sin(sample.angle))
      sourceOf.push(sample.sourceIndex)
    }
  }
  for (let s = 0; s < segments; s += 1) {
    for (let i = 0; i < base.length; i += 1) {
      const next = (i + 1) % base.length
      const a = s * base.length + i
      const b = s * base.length + next
      const c = (s + 1) * base.length + i
      const d = (s + 1) * base.length + next
      indices.push(a, c, b, b, c, d)
    }
  }
  // 裙摆开口补一圈折边，避免看到单面纸片
  const lastRow = segments * base.length
  const innerRow: number[] = []
  for (let i = 0; i < base.length; i += 1) {
    const sample = base[i]
    const layer = layers[segments]
    const r = layer.radii[i] * 0.96
    innerRow.push(sourceOf.length)
    positions.push(
      layer.cx + Math.cos(sample.angle) * r,
      layer.y + 0.01,
      layer.cz + Math.sin(sample.angle) * r,
    )
    normals.push(-Math.cos(sample.angle), 0, -Math.sin(sample.angle))
    sourceOf.push(sample.sourceIndex)
  }
  for (let i = 0; i < base.length; i += 1) {
    const next = (i + 1) % base.length
    indices.push(
      lastRow + i, innerRow[i], lastRow + next,
      lastRow + next, innerRow[i], innerRow[next],
    )
  }
  return finalize(body, { positions, normals, indices, sourceOf }, dictionary)
}

/** 在环上按角度找最近的半径。 */
function nearestRadius(ring: RingSample[], angle: number): number {
  let best = ring[0]
  let bestGap = Infinity
  for (const sample of ring) {
    let gap = Math.abs(sample.angle - angle)
    if (gap > Math.PI) gap = Math.PI * 2 - gap
    if (gap < bestGap) {
      bestGap = gap
      best = sample
    }
  }
  return best.radius
}

/** 按名称取 morph 权重数组（顺序与人体 morphTargetDictionary 一致）。 */
export function weightsArray(
  dictionary: Record<string, number> | undefined,
  weights: Record<string, number>,
): number[] {
  if (!dictionary) return []
  const out: number[] = []
  for (const [name, idx] of Object.entries(dictionary)) out[idx] = weights[name] ?? 0
  return out
}

/**
 * 按「逐高度采样身体截面」重建布料（高度图法）。
 *
 * 为什么不用「从人体三角形里挑一部分」：
 * 按高度切出来的一圈不会正好落在网格的某排顶点上，被选中的三角形在边界处
 * 参差不齐，渲染出来下摆是阶梯状缺口（2026-12-16 实测，换过多种吸附方案都治不干净）。
 *
 * 这里改为：在每一层高度上，沿身体表面采样一圈「方位 → 半径」，
 * 再按固定层数与固定方位数连成四边形。开口高度由参数决定，
 * 因此下摆/腰头/袖口都是精确的水平线，不受原始网格分布影响。
 *
 * 形态键位移仍取自同高度的体表顶点，所以放宽/长高时布料跟着变。
 *
 * @param spec 采样范围：每层从 `yStart` 到 `yEnd`，方位范围可限定（用于只做前/侧片）。
 */
export interface TubeOptions {
  /** 起始高度（米，基础形态坐标），通常是布料上缘 */
  yStart: number
  /** 结束高度，通常是布料下缘 */
  yEnd: number
  /** 纵向层数 */
  layers: number
  /** 每层方位采样数 */
  sectors: number
  /** 该高度处是否要覆盖这个方位（返回 false 时该方位在此层不出顶点） */
  include?: (angle: number, y: number) => boolean
  /** 该高度、该方位的外推量（米） */
  clearance: (y: number, angle: number) => number
  /** 只采该横向范围内的体表顶点（裤腿用：避免把两条腿混成一根） */
  xRange?: [number, number]
  /** 上缘 / 下缘是否补折边 */
  capTop?: boolean
  capBottom?: boolean
  /**
   * 自由环：该高度以下不再采样体表，而是沿用此高度的环并外扩。
   *
   * 裙子必须用：臀线以下身体分成两条腿，继续采样体表会采到大腿截面，
   * 裙摆因此变成贴着腿的窄筒（2026-12-16 实测：连衣裙裙摆只是个空心环）。
   * 给定自由环高度后，下面各层都从这一圈的半径按比例放大。
   */
  freeBelow?: number
}

/**
 * 采样某高度处体表的一圈极坐标（相对环心）。
 * 与 sampleRing 不同，这里返回**均匀方位**的半径（缺数据的方位用相邻插值），
 * 这样不同层可以直接按方位对齐连面。
 */
/**
 * 判断某点是否在手臂轴线上（含上臂）。
 *
 * 与 region.ts 的判定口径一致：左臂镜像到右侧坐标系后共用右侧轴线。
 * 采样躯干截面时必须排除手臂，否则胸口高度会把上臂顶点算进躯干。
 */
function isArmPoint(x: number, y: number, z: number): boolean {
  const vx = Math.abs(x) - RIGHT_ARM_AXIS.origin.x
  const vy = y - RIGHT_ARM_AXIS.origin.y
  const vz = z - RIGHT_ARM_AXIS.origin.z
  const dir = RIGHT_ARM_AXIS.direction
  const along = vx * dir.x + vy * dir.y + vz * dir.z
  const t = along / RIGHT_ARM_AXIS.length
  const dist = Math.hypot(vx - dir.x * along, vy - dir.y * along, vz - dir.z * along)
  return t > -0.16 && dist < 0.11
}

function ringAt(
  body: THREE.BufferGeometry,
  y: number,
  sectors: number,
  band = 0.03,
  xRange?: [number, number],
): { radii: number[]; cx: number; cz: number; source: number[] } | null {
  const position = body.getAttribute('position') as THREE.BufferAttribute
  const points: { angle: number; radius: number; index: number }[] = []
  let cx = 0
  let cz = 0
  let count = 0
  for (let i = 0; i < position.count; i += 1) {
    if (Math.abs(position.getY(i) - y) > band) continue
    const px = position.getX(i)
    if (Math.abs(px) > 0.20) continue // 明显的手/前臂
    // 手臂与躯干同高时用轴线判定排除。
    // 只按 |x| 判断不够：胸口高度上臂的 x 约 0.177，低于 0.20 的阈值，
    // 会被当成躯干顶点，半径突然变大，布料就穿出上衣
    // （2026-12-16 实测：胸口冒出一块黑色碎片）。
    if (isArmPoint(px, position.getY(i), position.getZ(i))) continue
    // 裤腿：只采该腿的顶点，否则会把另一条腿也算进来（环心跑到两腿之间）
    if (xRange && (px < xRange[0] || px > xRange[1])) continue
    cx += px
    cz += position.getZ(i)
    count += 1
    points.push({ angle: 0, radius: 0, index: i })
  }
  if (count < sectors / 2) return null
  cx /= count
  cz /= count
  for (const point of points) {
    const px = position.getX(point.index)
    const pz = position.getZ(point.index)
    point.angle = Math.atan2(pz - cz, px - cx)
    point.radius = Math.hypot(px - cx, pz - cz)
  }
  // 均匀方位：每个扇区取该扇区内最外侧的点（贴着皮肤外沿）
  const radii: number[] = []
  const source: number[] = []
  for (let s = 0; s < sectors; s += 1) {
    const lo = -Math.PI + (s / sectors) * Math.PI * 2
    const hi = -Math.PI + ((s + 1) / sectors) * Math.PI * 2
    const inSector: { angle: number; radius: number; index: number }[] = []
    for (const point of points) {
      if (point.angle < lo || point.angle >= hi) continue
      inSector.push(point)
    }
    if (inSector.length === 0) {
      radii[s] = Number.NaN
      source[s] = -1
      continue
    }
    // 取扇区内的最大半径，并记录来源顶点
    inSector.sort((a, b) => b.radius - a.radius)
    radii[s] = inSector[0].radius
    source[s] = inSector[0].index
  }
  // 缺数据的扇区用左右最近的已知值填上，保证每层方位连续
  for (let s = 0; s < sectors; s += 1) {
    if (!Number.isNaN(radii[s])) continue
    for (let d = 1; d < sectors; d += 1) {
      const a = (s - d + sectors) % sectors
      const b = (s + d) % sectors
      if (!Number.isNaN(radii[a])) { radii[s] = radii[a]; source[s] = source[a]; break }
      if (!Number.isNaN(radii[b])) { radii[s] = radii[b]; source[s] = source[b]; break }
    }
  }
  /**
   * 沿方位做一次平滑（3 点加权）。
   *
   * 每个扇区取的是「最外侧一点」，胸部这种局部凸起会在相邻扇区形成尖峰，
   * 连面后胸部出现黑色折痕/尖角（2026-12-16 实测：胸口一个黑色三角）。
   * 平滑后管壁仍贴着皮肤轮廓，但不会把两个乳房的凸起放大成尖刺。
   */
  const smoothed = radii.slice()
  for (let s = 0; s < sectors; s += 1) {
    const prev = radii[(s - 1 + sectors) % sectors]
    const next = radii[(s + 1) % sectors]
    smoothed[s] = radii[s] * 0.6 + prev * 0.2 + next * 0.2
  }
  return { radii: smoothed, cx, cz, source }
}

/**
 * 用高度图法构造一件管状布料（上衣下半身、裤子、裙子都可用）。
 *
 * 网格是规则四边形：层 × 方位。边界由 yStart / yEnd 直接决定，
 * 因此开口天生整齐，不会出现阶梯缺口。
 */
export function buildHeightfield(
  body: THREE.BufferGeometry,
  options: TubeOptions,
  dictionary: Record<string, number> = {},
): THREE.BufferGeometry {
  const { layers, sectors } = options
  const rows: { y: number; radii: number[]; cx: number; cz: number; source: number[] }[] = []
  let freeBase: { radii: number[]; cx: number; cz: number; source: number[] } | null = null
  for (let l = 0; l <= layers; l += 1) {
    const y = options.yStart + ((options.yEnd - options.yStart) * l) / layers
    if (options.freeBelow !== undefined && y < options.freeBelow) {
      // 自由环以下：沿用基准环，按离基准环的距离等比放大
      if (!freeBase) {
        const base = rows[rows.length - 1]
        freeBase = base
          ? { radii: base.radii.slice(), cx: base.cx, cz: base.cz, source: base.source.slice() }
          : null
      }
      if (freeBase) {
        const t = (options.freeBelow - y) / Math.max(1e-6, options.freeBelow - options.yEnd)
        rows.push({
          y,
          radii: freeBase.radii.map((r) => r * (1 + 0.55 * t)),
          cx: freeBase.cx,
          cz: freeBase.cz,
          source: freeBase.source.slice(),
        })
        continue
      }
    }
    /**
     * 采样带自适应：先试 1.2 cm，采不到足够顶点再逐步放宽容。
     *
     * 带太宽会把上方/下方那一圈的顶点也卷进来，裤腰就越过腰线堆到肋部
     * 甚至胸口（2026-12-16 实测）；带太窄则在大腿上采不到顶点，整条裤腿消失。
     */
    let ring: ReturnType<typeof ringAt> = null
    for (const band of [0.012, 0.02, 0.03, 0.045]) {
      ring = ringAt(body, y, sectors, band, options.xRange)
      if (ring) break
    }
    if (!ring) return new THREE.BufferGeometry()
    rows.push({ y, ...ring })
  }

  const positions: number[] = []
  const normals: number[] = []
  const sourceOf: number[] = []
  const indices: number[] = []
  const include: boolean[][] = []
  // 每个顶点的方位与「布料半径 / 皮肤半径」，供 morph 位移按比例外扩
  const radialOf: { cos: number; sin: number; scale: number }[] = []

  for (const row of rows) {
    const flags: boolean[] = []
    for (let s = 0; s < sectors; s += 1) {
      const angle = -Math.PI + ((s + 0.5) / sectors) * Math.PI * 2
      const ok = options.include ? options.include(angle, row.y) : true
      flags.push(ok)
    }
    include.push(flags)
  }

  const indexOf = new Map<string, number>()
  const addVertex = (row: number, s: number): number => {
    const key = `${row}_${s}`
    const hit = indexOf.get(key)
    if (hit !== undefined) return hit
    const data = rows[row]
    const angle = -Math.PI + ((s + 0.5) / sectors) * Math.PI * 2
    const baseR = data.radii[s]
    const r = baseR + options.clearance(data.y, angle)
    const dst = sourceOf.length
    indexOf.set(key, dst)
    positions.push(data.cx + Math.cos(angle) * r, data.y, data.cz + Math.sin(angle) * r)
    normals.push(Math.cos(angle), 0, Math.sin(angle))
    sourceOf.push(data.source[s] >= 0 ? data.source[s] : 0)
    radialOf.push({ cos: Math.cos(angle), sin: Math.sin(angle), scale: r / Math.max(1e-4, baseR) })
    return dst
  }

  for (let l = 0; l < layers; l += 1) {
    for (let s = 0; s < sectors; s += 1) {
      const s2 = (s + 1) % sectors
      if (!include[l][s] || !include[l][s2] || !include[l + 1][s] || !include[l + 1][s2]) continue
      const a = addVertex(l, s)
      const b = addVertex(l, s2)
      const c = addVertex(l + 1, s)
      const d = addVertex(l + 1, s2)
      // 绕序：从管外看必须逆时针，否则法线朝内、单面渲染时整个管会被剔除，
      // 只剩棱边可见（2026-12-16 实测：裤子看起来像两道黑边）。
      indices.push(a, b, c, b, d, c)
    }
  }
  if (indices.length === 0) return new THREE.BufferGeometry()

  // 上下缘折边：向内收一圈，避免单面薄壳看起来像纸片
  const cap = (row: number, inwardY: number) => {
    const outer: number[] = []
    const inner: number[] = []
    for (let s = 0; s < sectors; s += 1) {
      if (!include[row][s]) { outer.push(-1); inner.push(-1); continue }
      const data = rows[row]
      const angle = -Math.PI + ((s + 0.5) / sectors) * Math.PI * 2
      const r = data.radii[s] + options.clearance(data.y, angle)
      const o = addVertex(row, s)
      const dst = sourceOf.length
      positions.push(data.cx + Math.cos(angle) * (r - 0.004), data.y + inwardY, data.cz + Math.sin(angle) * (r - 0.004))
      normals.push(-Math.cos(angle), 0, -Math.sin(angle))
      sourceOf.push(data.source[s] >= 0 ? data.source[s] : 0)
      radialOf.push({ cos: Math.cos(angle), sin: Math.sin(angle), scale: r / Math.max(1e-4, data.radii[s]) })
      outer.push(o)
      inner.push(dst)
    }
    for (let s = 0; s < sectors; s += 1) {
      const s2 = (s + 1) % sectors
      if (!include[row][s] || !include[row][s2]) continue
      if (outer[s] < 0 || outer[s2] < 0) continue
      indices.push(outer[s], outer[s2], inner[s], outer[s2], inner[s2], inner[s])
    }
  }
  if (options.capTop !== false) cap(0, 0.004)
  if (options.capBottom !== false) cap(layers, -0.004)

  return finalize(body, { positions, normals, indices, sourceOf, morphScale: (dst) => radialOf[dst] }, dictionary)
}
