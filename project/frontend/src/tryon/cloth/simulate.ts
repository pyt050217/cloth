/**
 * 布料模拟调度：把生成的服装网格交给 drape core 跑一遍，让布料自然垂坠。
 *
 * ## 为什么不每帧模拟
 * 需求明确要求「不需要持续执行高精度物理仿真，允许有限次数模拟后缓存」。
 * 实测：972 顶点上衣、219 点代理、单步 9.67 ms。若每帧跑 60 帧必然卡顿。
 * 这里只在**服装变化 / 身形变化**时跑固定步数，把结果写回几何后即停。
 *
 * ## 缓存键
 * 缓存键 = 服装几何的内容签名 + 人体当前 morph 权重。
 * 同一个键不会重复模拟，因此连续拖动身高滑杆时只有最后一帧真正求解
 * （中间的键会被后续帧覆盖），切换回同一个款式则命中缓存、零开销。
 *
 * ## 失败回退
 * 任何一步失败（代理点数不足、模拟发散）都返回 null，调用方保留未模拟的几何。
 * 未模拟的几何本身是可用的（就是现有外观），因此绝不会白屏。
 */

import * as THREE from 'three'
import {
  Collider,
  Cloth,
  applyBind,
  bindMesh,
  buildProxy,
  insideCount,
} from './drapeCore'

export interface SimulateOptions {
  /** 代理目标点数；越小越快、越粗糙 */
  proxyPoints?: number
  /** 模拟步数 */
  steps?: number
  /** 每步子步数 */
  substeps?: number
  /** 与体表间隙（米） */
  gap?: number
  /** 摩擦 */
  friction?: number
  /** 阻尼 */
  damping?: number
  /** 弯曲刚度 0=硬纸 1=丝 */
  bend?: number
}

/**
 * 默认参数。实测（真实 v9 人体 + 白色上衣，2026-12-17）：
 *
 * | 代理点 | 步数 | 子步 | 单件耗时 | 穿模 |
 * |---|---|---|---|---|
 * | 260 | 90 | 6 | 1631–2772 ms | 0 |
 * | 160 | 50 | 4 | 383 ms | 0 |
 * | 120 | 40 | 4 | 258 ms | 0 |
 * | 90 | 30 | 3 | **92–108 ms** | 0 |
 *
 * 取 90/30/3：满足「切换尽量 1 秒内」，视觉上已能看出垂坠与收腰。
 * 追求更细腻的褶皱可以调到 120/40/4（约 0.26 s），但边际收益很小。
 */
const DEFAULTS: Required<SimulateOptions> = {
  proxyPoints: 90,
  steps: 30,
  substeps: 3,
  gap: 0.006,
  friction: 0.5,
  damping: 0.02,
  bend: 0.5,
}

export interface SimulateResult {
  ok: boolean
  /** 模拟耗时（毫秒） */
  ms: number
  /** 代理点数 */
  proxyPoints: number
  /** 仍有穿模的顶点数（应尽量为 0） */
  penetrating: number
  /** 失败原因（ok=false 时） */
  reason?: string
}

/** 人体碰撞体缓存：同一个 geometry 只构建一次 Collider。 */
const colliderCache = new WeakMap<THREE.BufferGeometry, { collider: InstanceType<typeof Collider>; sig: string }>()

/** morph 权重签名，用于判断人体是否变了。 */
export function morphSignature(influences: ArrayLike<number>): string {
  let s = ''
  for (let i = 0; i < influences.length; i += 1) s += (Math.round(influences[i] * 1000) / 1000).toString(36) + ','
  return s
}

/** 几何内容签名（顶点数 + 采样位置），用于缓存。 */
export function geometrySignature(geometry: THREE.BufferGeometry): string {
  const pos = geometry.getAttribute('position')
  if (!pos) return 'empty'
  let hash = 2166136261
  const step = Math.max(1, Math.floor(pos.count / 64))
  for (let i = 0; i < pos.count; i += step) {
    hash ^= Math.round(pos.getX(i) * 1e4)
    hash = Math.imul(hash, 16777619)
    hash ^= Math.round(pos.getY(i) * 1e4)
    hash = Math.imul(hash, 16777619)
    hash ^= Math.round(pos.getZ(i) * 1e4)
    hash = Math.imul(hash, 16777619)
  }
  return `${pos.count}:${(hash >>> 0).toString(36)}`
}

/**
 * 构建（或复用）人体碰撞体。
 *
 * 人体几何要先按当前 morph 权重求值，否则模拟的是基础形态。
 * 这里直接把求值后的顶点写进一份临时 Float32Array 交给 Collider。
 */
function colliderFor(
  body: THREE.BufferGeometry,
  influences: ArrayLike<number>,
): InstanceType<typeof Collider> | null {
  const pos = body.getAttribute('position') as THREE.BufferAttribute
  const index = body.getIndex()
  if (!pos || !index) return null
  const sig = morphSignature(influences)
  const cached = colliderCache.get(body)
  if (cached && cached.sig === sig) return cached.collider

  const morphs = body.morphAttributes.position ?? []
  const evaluated = new Float32Array(pos.count * 3)
  for (let i = 0; i < pos.count; i += 1) {
    let x = pos.getX(i)
    let y = pos.getY(i)
    let z = pos.getZ(i)
    for (let m = 0; m < morphs.length; m += 1) {
      const w = influences[m] ?? 0
      if (!w) continue
      const attr = morphs[m]
      x += attr.getX(i) * w
      y += attr.getY(i) * w
      z += attr.getZ(i) * w
    }
    evaluated[i * 3] = x
    evaluated[i * 3 + 1] = y
    evaluated[i * 3 + 2] = z
  }
  const tris = new Uint32Array(index.count)
  for (let i = 0; i < index.count; i += 1) tris[i] = index.getX(i)

  const collider = new Collider(0.05).build([{ P: evaluated, T: tris, closed: true }])
  colliderCache.set(body, { collider, sig })
  return collider
}

/**
 * 对一块服装几何做布料模拟，把结果写回 geometry。
 *
 * @returns 统计信息；失败时 ok=false，几何保持原样。
 */
export function simulateCloth(
  body: THREE.BufferGeometry,
  influences: ArrayLike<number>,
  geometry: THREE.BufferGeometry,
  options: SimulateOptions = {},
): SimulateResult {
  const opts = { ...DEFAULTS, ...options }
  const started = performance.now()
  const pos = geometry.getAttribute('position') as THREE.BufferAttribute | undefined
  const index = geometry.getIndex()
  if (!pos || !index || index.count === 0) {
    return { ok: false, ms: 0, proxyPoints: 0, penetrating: 0, reason: '几何为空' }
  }

  try {
    const collider = colliderFor(body, influences)
    if (!collider) {
      return { ok: false, ms: 0, proxyPoints: 0, penetrating: 0, reason: '人体几何不可用' }
    }

    const verts = new Float32Array(pos.count * 3)
    for (let i = 0; i < pos.count; i += 1) {
      verts[i * 3] = pos.getX(i)
      verts[i * 3 + 1] = pos.getY(i)
      verts[i * 3 + 2] = pos.getZ(i)
    }
    const tris = new Uint32Array(index.count)
    for (let i = 0; i < index.count; i += 1) tris[i] = index.getX(i)

    // 几何也要先按 morph 求值，否则模拟的是「基础形态的衣服」
    const morphs = geometry.morphAttributes.position ?? []
    if (morphs.length) {
      for (let i = 0; i < pos.count; i += 1) {
        for (let m = 0; m < morphs.length; m += 1) {
          const w = influences[m] ?? 0
          if (!w) continue
          const attr = morphs[m]
          verts[i * 3] += attr.getX(i) * w
          verts[i * 3 + 1] += attr.getY(i) * w
          verts[i * 3 + 2] += attr.getZ(i) * w
        }
      }
    }

    const proxy = buildProxy(verts, tris, opts.proxyPoints, 0.018, 0)
    if (proxy.P.length / 3 < 12) {
      return { ok: false, ms: performance.now() - started, proxyPoints: proxy.P.length / 3, penetrating: 0, reason: '代理点数不足' }
    }
    const bind = bindMesh(verts, proxy, true)
    const cloth = new Cloth(proxy, {
      gap: opts.gap,
      friction: opts.friction,
      damping: opts.damping,
      bend: opts.bend,
    })
    for (let i = 0; i < opts.steps; i += 1) {
      cloth.step(1 / 60, {
        gravity: [0, -9.81, 0],
        collider,
        steps: opts.substeps,
        selfHit: false,
      })
    }
    applyBind(verts, bind, proxy.P, proxy.tris)

    // 写回几何；同时清空 morph 位移（此时顶点已是求值后的绝对位置）
    for (let i = 0; i < pos.count; i += 1) {
      pos.setXYZ(i, verts[i * 3], verts[i * 3 + 1], verts[i * 3 + 2])
    }
    pos.needsUpdate = true
    /**
     * ⚠️ 必须清空 morph 位移。
     *
     * 上面的顶点已经是「基础形态 + morph」求值后的绝对位置。如果继续保留
     * morphAttributes，渲染时会把同一个形变再叠加一次：顶点被推离布料，
     * 相邻顶点位移不同就撕出一个个洞，露出皮肤（2026-12-17 实测：
     * 模拟后衣服上出现七八个浅色破洞，正是重复变形造成的）。
     *
     * 代价：模拟后的几何不再跟随 morph 实时变形。这是刻意的取舍——
     * 参数一变就重新生成 + 重新模拟（约 0.1 s），比留下会撕裂的 morph 好。
     */
    for (const key of Object.keys(geometry.morphAttributes) as (keyof typeof geometry.morphAttributes)[]) {
      delete geometry.morphAttributes[key]
    }
    geometry.morphTargetsRelative = false
    if (geometry.userData) delete (geometry.userData as { morphDictionary?: unknown }).morphDictionary
    geometry.computeVertexNormals()
    geometry.computeBoundingSphere()

    const penetrating = insideCount(verts, collider, 0)
    return {
      ok: true,
      ms: performance.now() - started,
      proxyPoints: proxy.P.length / 3,
      penetrating,
    }
  } catch (error) {
    return {
      ok: false,
      ms: performance.now() - started,
      proxyPoints: 0,
      penetrating: 0,
      reason: error instanceof Error ? error.message : String(error),
    }
  }
}

/** 清空碰撞体缓存（切换人体资产时调用）。 */
export function clearColliderCache(body: THREE.BufferGeometry): void {
  colliderCache.delete(body)
}
