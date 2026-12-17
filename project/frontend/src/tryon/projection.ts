/**
 * 运行时服装投影：把成品服装网格贴合到 v9 人体上，并继承人体的 10 个形态键。
 *
 * ## 为什么要投影而不是离线拟合
 * 「我的形象」用 `v9/avatar_v9_main.glb`（10 个 measure morph，含配套发型），
 * 而 CC0 服装只能绑定在 MPFB 现场生成的人体上——那具人体缺少 v9 的
 * target 数据，且导出时缩放/morph 会在 Blender 里丢失
 * （2026-12-17 实测：导出前数据正确，导出后变成 28.8 m 高、morph 全 0）。
 *
 * 与其继续和导出管线搏斗，不如：
 *   1. 人体直接用 v9 —— 与「我的形象」逐顶点一致，头发、肤色天然同步；
 *   2. 服装在运行时投影到 v9 表面 —— 位置由人体决定，形态键由最近顶点继承。
 *
 * ## 算法
 * 对每个服装顶点：
 *  - 找到 v9 人体上最近的顶点（KD-tree）；
 *  - 记录「相对偏移」= 服装顶点 − 最近人体顶点（通常只有几毫米）；
 *  - 该形态键的位移 = 最近人体顶点在同一形态键下的位移。
 *
 * 这样姿态（morph）变化时，服装跟着它下方的那块皮肤一起动，
 * 不会出现「身高拉长、衣服停在原地」或头发飘在头顶的问题——
 * 因为人体和头发是同一份 v9 资产，本来就同步。
 */

import * as THREE from 'three'

export interface ProjectionResult {
  /** 每个服装顶点最近的人体顶点索引 */
  nearest: Int32Array
  /** 服装顶点相对最近人体顶点的偏移（保持衣物与皮肤之间的间隙） */
  offset: Float32Array
  /** 原始服装几何（用于重置） */
  basePositions: Float32Array
}

/**
 * 建立投影关系。要求人体与服装都处于**基础形态**（所有 morph 权重为 0）。
 */
export function buildProjection(
  body: THREE.BufferGeometry,
  garment: THREE.BufferGeometry,
): ProjectionResult | null {
  const bodyPos = body.getAttribute('position') as THREE.BufferAttribute | undefined
  const garmentPos = garment.getAttribute('position') as THREE.BufferAttribute | undefined
  if (!bodyPos || !garmentPos) return null

  // 用 three 自带的 KD 加速结构不可直接用于 BufferAttribute，
  // 这里做一次手写网格哈希：按 2 cm 立方体分桶，查询时查邻域。
  const CELL = 0.02
  const buckets = new Map<string, number[]>()
  const keyOf = (x: number, y: number, z: number) =>
    `${Math.floor(x / CELL)},${Math.floor(y / CELL)},${Math.floor(z / CELL)}`

  for (let i = 0; i < bodyPos.count; i += 1) {
    const k = keyOf(bodyPos.getX(i), bodyPos.getY(i), bodyPos.getZ(i))
    let list = buckets.get(k)
    if (!list) {
      list = []
      buckets.set(k, list)
    }
    list.push(i)
  }

  const nearest = new Int32Array(garmentPos.count)
  const offset = new Float32Array(garmentPos.count * 3)
  const basePositions = new Float32Array(garmentPos.count * 3)

  for (let i = 0; i < garmentPos.count; i += 1) {
    const gx = garmentPos.getX(i)
    const gy = garmentPos.getY(i)
    const gz = garmentPos.getZ(i)
    basePositions[i * 3] = gx
    basePositions[i * 3 + 1] = gy
    basePositions[i * 3 + 2] = gz

    // 逐圈扩大搜索半径，直到找到候选
    let best = -1
    let bestDist = Infinity
    const cx = Math.floor(gx / CELL)
    const cy = Math.floor(gy / CELL)
    const cz = Math.floor(gz / CELL)
    for (let r = 0; r <= 6 && best < 0; r += 1) {
      for (let dx = -r; dx <= r; dx += 1) {
        for (let dy = -r; dy <= r; dy += 1) {
          for (let dz = -r; dz <= r; dz += 1) {
            // 只查当前这层壳
            if (Math.max(Math.abs(dx), Math.abs(dy), Math.abs(dz)) !== r) continue
            const list = buckets.get(`${cx + dx},${cy + dy},${cz + dz}`)
            if (!list) continue
            for (const j of list) {
              const ddx = bodyPos.getX(j) - gx
              const ddy = bodyPos.getY(j) - gy
              const ddz = bodyPos.getZ(j) - gz
              const d = ddx * ddx + ddy * ddy + ddz * ddz
              if (d < bestDist) {
                bestDist = d
                best = j
              }
            }
          }
        }
      }
    }
    if (best < 0) {
      // 极端情况（某种服装某顶点离人体太远）：标记为 -1，由调用方跳过
      nearest[i] = -1
      continue
    }
    nearest[i] = best
    offset[i * 3] = gx - bodyPos.getX(best)
    offset[i * 3 + 1] = gy - bodyPos.getY(best)
    offset[i * 3 + 2] = gz - bodyPos.getZ(best)
  }

  return { nearest, offset, basePositions }
}

/** 人体形态键索引 → 名称（用于把服装的键和人体对齐）。 */
export function morphNames(mesh: THREE.Mesh): string[] {
  const dict = mesh.morphTargetDictionary
  if (!dict) return []
  const out: string[] = []
  for (const [name, index] of Object.entries(dict)) out[index] = name
  return out
}

/**
 * 把人体在当前权重下的位移复制给服装，并保持投影间隙。
 *
 * @param body 人体 mesh（带着当前的 morphTargetInfluences）
 * @param garment 服装 mesh
 * @param projection buildProjection 的结果
 */
export function applyProjection(
  body: THREE.Mesh,
  garment: THREE.Mesh,
  projection: ProjectionResult,
): void {
  const bodyPos = body.geometry.getAttribute('position') as THREE.BufferAttribute
  const bodyNormal = body.geometry.getAttribute('normal') as THREE.BufferAttribute
  const garmentPos = garment.geometry.getAttribute('position') as THREE.BufferAttribute
  const bodyInfl = body.morphTargetInfluences ?? []
  const bodyMorphs = body.geometry.morphAttributes.position ?? []
  if (bodyMorphs.length === 0) return

  const { nearest, offset } = projection
  const tmp = new THREE.Vector3()

  /**
   * 最小间隙：布料必须始终在皮肤外侧。
   *
   * 只按「最近点 + 固定偏移」计算时，胸部这类曲率大的部位会被皮肤顶穿，
   * 渲染出一块块破洞（2026-12-17 实测：190 cm 时胸口露出两处肤色）。
   * 这里沿人体顶点法线再外推 4 mm，保证布料不会掉进身体里。
   */
  const MIN_GAP = 0.004

  for (let i = 0; i < garmentPos.count; i += 1) {
    const src = nearest[i]
    if (src < 0) continue
    // 从人体基础位置出发，累加当前权重下的位移
    tmp.set(bodyPos.getX(src), bodyPos.getY(src), bodyPos.getZ(src))
    for (let m = 0; m < bodyMorphs.length; m += 1) {
      const w = bodyInfl[m] ?? 0
      if (!w) continue
      const attr = bodyMorphs[m]
      tmp.x += attr.getX(src) * w
      tmp.y += attr.getY(src) * w
      tmp.z += attr.getZ(src) * w
    }
    const nx = tmp.x + offset[i * 3] + bodyNormal.getX(src) * MIN_GAP
    const ny = tmp.y + offset[i * 3 + 1] + bodyNormal.getY(src) * MIN_GAP
    const nz = tmp.z + offset[i * 3 + 2] + bodyNormal.getZ(src) * MIN_GAP
    garmentPos.setXYZ(i, nx, ny, nz)
  }

  garmentPos.needsUpdate = true
  garment.geometry.computeVertexNormals()
  garment.geometry.computeBoundingSphere()
}
