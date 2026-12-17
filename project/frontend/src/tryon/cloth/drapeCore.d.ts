/**
 * MeshTailor drape core 的类型声明（本项目新增）。
 *
 * 实现是原样内联的第三方 JS（MIT），这里只描述我们实际用到的接口。
 * 参数语义按原始源码核对：
 * - buildProxy(pos, index, target, minCell, wall)：target 是**目标点数**
 * - bindMesh(pos, proxy, smooth)
 * - applyBind(out, bind, proxyP, proxyTris)
 * - Cloth.prototype.step(dt, { gravity, collider, steps, selfHit })
 */
export interface DrapeProxy {
  P: Float32Array
  tris: Uint32Array
  of: Int32Array
}

export interface DrapeBind {
  tri: Int32Array
  bary: Float32Array
  off: Float32Array
  sm?: unknown
  mode?: Uint8Array
  N?: Float32Array
}

export interface DrapeCollider {
  build(parts: { P: Float32Array; T: Uint32Array; closed?: boolean }[]): DrapeCollider
}

export interface DrapeCloth {
  n: number
  x: Float32Array
  step(dt: number, world: {
    gravity: [number, number, number]
    collider: DrapeCollider
    steps?: number
    selfHit?: boolean
  }): void
}

export const buildProxy: (
  pos: Float32Array,
  index: Uint32Array,
  target: number,
  minCell?: number,
  wall?: number,
) => DrapeProxy
export const bindMesh: (pos: Float32Array, proxy: DrapeProxy, smooth?: boolean) => DrapeBind
export const applyBind: (
  out: Float32Array,
  bind: DrapeBind,
  proxyP: Float32Array,
  proxyTris: Uint32Array,
) => void
export const Collider: new (cell: number) => DrapeCollider
export const Cloth: new (
  proxy: DrapeProxy,
  opts?: { gap?: number; friction?: number; damping?: number; bend?: number; stretchGive?: number },
) => DrapeCloth
export const insideCount: (pos: Float32Array, collider: DrapeCollider, margin?: number) => number
export const bounds: (pos: Float32Array) => { lo: number[]; hi: number[]; diag: number }
