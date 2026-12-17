/**
 * 上衣（T 恤类）—— 第三版：躯干管 + 肩袖区从人体表面派生。
 *
 * ## 前两版为什么失败（2026-12-17 逐次真实渲染实测）
 * - 第一版：想把袖子做成「躯干环外缘沿角度拉出去」。A-pose 手臂斜向前下方，
 *   拉出来的点不在手臂上 → 上衣只剩一条横布，袖子是两片飘板。
 * - 第二版：袖子改成沿手臂轴线的独立圆管，再与躯干肩部环缝合。
 *   袖环起点在肩关节（y≈1.20），而缝合目标是颈根那一圈（y≈1.31），
 *   差 11 cm，过渡带被拉成一大片飘布；即便按角度配对也没用。
 *
 * ## 第三版做法
 * 肩与手臂在人体表面**本来就是连续的**（腋下相连）。因此不要再自己造袖管，
 * 而是直接从人体肤面派生「肩 + 上臂」这一整块区域并外推——它天然与身体
 * 共形、天然连续，袖根不可能出现接缝。
 *
 * 结构：
 *   - 躯干：水平环（领口 → 下摆），已验证稳定；
 *   - 肩袖：从肤面派生，选择条件 = 「在手臂轴线上靠肩的一段」∪「肩峰附近」；
 *   - 两块在肩部重叠，都是白色同一材质，视觉上是一整件。
 *
 * 开口：领口、袖口（肤面派生的自然边界）、下摆。
 */

import * as THREE from 'three'
import {
  BODY_LANDMARKS,
  RIGHT_ARM_AXIS,
  annotateVertices,
  deriveGarment,
  type VertexInfo,
} from './garmentGeometry'

/** 上衣服型参数（每种模板一套，互不缩放）。 */
export interface TopTemplate {
  name: string
  /** 袖子端点在手臂轴线上的位置（0=肩，1=腕）；0 表示无袖 */
  sleeveEnd: number
  /** 衣身与皮肤的基础间隙 */
  clearance: number
  /** 腋下额外间隙（宽松款更大） */
  armpitClearance: number
  /** 下摆高度（米，基础形态坐标） */
  hemY: number
  /** 肩部外扩（落肩款更大） */
  shoulderOut: number
}

export interface TopBuildResult {
  /** 躯干几何（水平环） */
  trunk: THREE.BufferGeometry
  /** 肩袖几何（从肤面派生）；无袖款为 null */
  sleeves: THREE.BufferGeometry | null
  info: { trunkVerts: number; sleeveVerts: number }
}

const SECTORS = 40

type P3 = [number, number, number]

function ringPoints(cx: number, cz: number, radii: number[], y: number, out: P3[]): void {
  const n = radii.length
  for (let s = 0; s < n; s += 1) {
    const a = (s / n) * Math.PI * 2 + Math.PI
    out.push([cx + Math.cos(a) * radii[s], y, cz + Math.sin(a) * radii[s]])
  }
}

/** 采样某高度处的躯干截面（排除手臂）。 */
function trunkRadii(
  position: THREE.BufferAttribute,
  y: number,
  band: number,
  sectors: number,
): { radii: number[]; cx: number; cz: number; source: number[] } | null {
  const pts: { a: number; r: number; x: number; z: number; i: number }[] = []
  let cx = 0
  let cz = 0
  for (let i = 0; i < position.count; i += 1) {
    if (Math.abs(position.getY(i) - y) > band) continue
    const x = position.getX(i)
    const z = position.getZ(i)
    if (Math.abs(x) > 0.30) continue
    const vx = Math.abs(x) - RIGHT_ARM_AXIS.origin.x
    const vy = y - RIGHT_ARM_AXIS.origin.y
    const vz = z - RIGHT_ARM_AXIS.origin.z
    const d = RIGHT_ARM_AXIS.direction
    const along = vx * d.x + vy * d.y + vz * d.z
    const t = along / RIGHT_ARM_AXIS.length
    const dist = Math.hypot(vx - d.x * along, vy - d.y * along, vz - d.z * along)
    if (t > -0.25 && dist < 0.13) continue
    pts.push({ a: 0, r: 0, x, z, i })
    cx += x
    cz += z
  }
  if (pts.length < 8) return null
  cx /= pts.length
  cz /= pts.length
  const radii: number[] = new Array(sectors).fill(Number.NaN)
  const source: number[] = new Array(sectors).fill(-1)
  for (const p of pts) {
    p.a = Math.atan2(p.z - cz, p.x - cx)
    p.r = Math.hypot(p.x - cx, p.z - cz)
    const norm = (p.a - Math.PI + Math.PI * 4) % (Math.PI * 2)
    const s = Math.min(sectors - 1, Math.floor((norm / (Math.PI * 2)) * sectors))
    if (Number.isNaN(radii[s]) || p.r > radii[s]) {
      radii[s] = p.r
      source[s] = p.i
    }
  }
  for (let s = 0; s < sectors; s += 1) {
    if (!Number.isNaN(radii[s])) continue
    for (let d2 = 1; d2 < sectors; d2 += 1) {
      const a = (s - d2 + sectors) % sectors
      const b = (s + d2) % sectors
      if (!Number.isNaN(radii[a])) { radii[s] = radii[a]; source[s] = source[a]; break }
      if (!Number.isNaN(radii[b])) { radii[s] = radii[b]; source[s] = source[b]; break }
    }
  }
  const smooth = radii.slice()
  for (let s = 0; s < sectors; s += 1) {
    smooth[s] = radii[s] * 0.6 + radii[(s - 1 + sectors) % sectors] * 0.2 + radii[(s + 1) % sectors] * 0.2
  }
  return { radii: smooth, cx, cz, source }
}

/** 躯干：领口 → 下摆 的水平环网格。 */
function buildTrunk(
  body: THREE.BufferGeometry,
  template: TopTemplate,
): { geometry: THREE.BufferGeometry; sourceOf: number[] } {
  const position = body.getAttribute('position') as THREE.BufferAttribute
  const L = BODY_LANDMARKS
  const gap = template.clearance
  const yTop = L.neckY - 0.010
  const yHem = template.hemY
  const yArmpit = L.armpitY

  const positions: number[] = []
  const normals: number[] = []
  const sourceOf: number[] = []
  const rows: number[][] = []
  const layers = 30

  for (let l = 0; l < layers; l += 1) {
    const k = l / (layers - 1)
    const y = yTop + (yHem - yTop) * Math.pow(k, 0.85)
    let got = null
    for (const band of [0.012, 0.02, 0.03, 0.045]) {
      got = trunkRadii(position, y, band, SECTORS)
      if (got) break
    }
    if (!got) { rows.push([]); continue }
    const nearArmpit = Math.abs(y - yArmpit) < 0.06
    const extra = nearArmpit ? template.armpitClearance : 0
    const neckScale = k < 0.05 ? 0.7 : 1
    const radii = got.radii.map((r) => (r + gap + extra) * neckScale)
    const pts: P3[] = []
    ringPoints(got.cx, got.cz, radii, y, pts)
    const row: number[] = []
    for (let s = 0; s < SECTORS; s += 1) {
      const a = (s / SECTORS) * Math.PI * 2 + Math.PI
      const id = positions.length / 3
      positions.push(pts[s][0], pts[s][1], pts[s][2])
      normals.push(Math.cos(a), 0, Math.sin(a))
      sourceOf.push(got.source[s] >= 0 ? got.source[s] : 0)
      row.push(id)
    }
    rows.push(row)
  }

  const indices: number[] = []
  for (let l = 0; l + 1 < rows.length; l += 1) {
    const a0 = rows[l]
    const a1 = rows[l + 1]
    if (!a0.length || !a1.length) continue
    for (let s = 0; s < SECTORS; s += 1) {
      const s2 = (s + 1) % SECTORS
      indices.push(a0[s], a0[s2], a1[s], a0[s2], a1[s2], a1[s])
    }
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3))
  geometry.setIndex(indices)
  return { geometry, sourceOf }
}

/**
 * 肩袖：直接从人体肤面派生。
 *
 * 选择条件刻意做成「肩与上臂的并集」，覆盖腋下那一圈——人体在这里是连续的，
 * 外推后也连续，所以不会出现接缝或空洞。
 */
function buildSleeves(
  body: THREE.BufferGeometry,
  template: TopTemplate,
  info: VertexInfo[],
  dictionary: Record<string, number>,
): THREE.BufferGeometry | null {
  if (template.sleeveEnd <= 0.02) return null
  const L = BODY_LANDMARKS
  const gap = template.clearance + template.armpitClearance * 0.5
  const shoulderTop = L.neckY - 0.02

  const geometry = deriveGarment(
    body,
    info,
    {
      select: (v: VertexInfo) => {
        if (v.y > shoulderTop) return false
        // 手臂轴线：从肩到袖口
        if (v.armT > -0.30 && v.armT <= template.sleeveEnd && v.armDist < 0.10 + template.shoulderOut) {
          return true
        }
        // 肩峰：肩关节附近、位于身体侧面的一圈
        if (Math.abs(v.y - L.shoulderY) < 0.075 && Math.abs(v.x) > 0.115 && Math.abs(v.x) < 0.24) {
          return true
        }
        return false
      },
      offset: () => gap,
      // 边界补厚度，避免球面外推后边缘是纸片
      rim: true,
    },
    dictionary,
  )
  const count = geometry.getIndex()?.count ?? 0
  return count > 0 ? geometry : null
}

/**
 * 构造一件上衣：返回躯干与肩袖两块几何（调用方各建一个 mesh）。
 */
export function buildTop(
  body: THREE.BufferGeometry,
  template: TopTemplate,
): TopBuildResult {
  const dictionary = { ...(body.userData.morphDictionary ?? {}) }
  const trunk = buildTrunk(body, template)
  const info = annotateVertices(body)
  const sleeves = buildSleeves(body, template, info, dictionary)

  // 躯干几何也要带 morph（与肩袖同一套）
  const morphs = body.morphAttributes.position ?? []
  const trunkTotal = trunk.geometry.getAttribute('position').count
  morphs.forEach((morph, ti) => {
    const data = new Float32Array(trunkTotal * 3)
    for (let v = 0; v < trunkTotal; v += 1) {
      const src = trunk.sourceOf[v]
      data[v * 3] = morph.getX(src)
      data[v * 3 + 1] = morph.getY(src)
      data[v * 3 + 2] = morph.getZ(src)
    }
    trunk.geometry.morphAttributes.position = trunk.geometry.morphAttributes.position ?? []
    trunk.geometry.morphAttributes.position[ti] = new THREE.BufferAttribute(data, 3)
  })
  trunk.geometry.morphTargetsRelative = true
  trunk.geometry.userData.morphDictionary = dictionary
  trunk.geometry.computeBoundingSphere()

  return {
    trunk: trunk.geometry,
    sleeves,
    info: {
      trunkVerts: trunkTotal,
      sleeveVerts: sleeves ? sleeves.getAttribute('position').count : 0,
    },
  }
}

/** 模板 → 具体参数（每种版型独立，不缩放同一个网格）。 */
export const TOP_TEMPLATES: Record<string, TopTemplate> = {
  tee: {
    name: '短袖 T 恤',
    sleeveEnd: 0.42,
    clearance: 0.016,
    armpitClearance: 0.008,
    hemY: BODY_LANDMARKS.hipY + 0.015,
    shoulderOut: 0.02,
  },
  fitted: {
    name: '修身短袖',
    sleeveEnd: 0.38,
    clearance: 0.009,
    armpitClearance: 0.003,
    hemY: BODY_LANDMARKS.hipY + 0.005,
    shoulderOut: 0.008,
  },
  oversized: {
    name: '落肩宽松',
    sleeveEnd: 0.5,
    clearance: 0.038,
    armpitClearance: 0.024,
    hemY: BODY_LANDMARKS.hipY - 0.045,
    shoulderOut: 0.05,
  },
  longsleeve: {
    name: '长袖上衣',
    sleeveEnd: 0.92,
    clearance: 0.014,
    armpitClearance: 0.005,
    hemY: BODY_LANDMARKS.hipY + 0.01,
    shoulderOut: 0.018,
  },
  knit: {
    name: '针织上衣',
    sleeveEnd: 0.88,
    clearance: 0.026,
    armpitClearance: 0.014,
    hemY: BODY_LANDMARKS.hipY - 0.02,
    shoulderOut: 0.032,
  },
}

/** 按规格选模板：袖长 + 版型决定。 */
export function pickTemplate(sleeve: string | undefined, fit: string): string {
  if (sleeve === 'long') return fit === 'loose' ? 'knit' : 'longsleeve'
  if (fit === 'loose') return 'oversized'
  if (fit === 'tight') return 'fitted'
  return 'tee'
}
