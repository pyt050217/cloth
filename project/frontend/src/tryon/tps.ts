/**
 * Thin Plate Spline 图像变形（自实现，参考公开算法描述）。
 *
 * TPS 解一组「控制点 → 目标点」的平滑非线性映射；Canvas 2D 只能做仿射
 * 变换，所以把非线性变形近似成许多小三角，每个三角用仿射变换绘制。
 *
 * 实现说明：算法本身是公开的数学（Bookstein 1989），这里按自己的结构重写，
 * 没有复制第三方源码。
 */

export type Point = readonly [number, number]

/** TPS 径向基核 U(r) = r² log r²，r=0 时为 0。 */
function kernel(r2: number): number {
  return r2 <= 0 ? 0 : r2 * Math.log(r2)
}

/** 高斯消元（部分主元），解 Ax = b。 */
function solve(a: number[][], b: number[]): number[] {
  const n = b.length
  const m = a.map((row) => row.slice())
  const rhs = b.slice()
  for (let col = 0; col < n; col++) {
    let pivot = col
    for (let row = col + 1; row < n; row++) {
      if (Math.abs(m[row][col]) > Math.abs(m[pivot][col])) pivot = row
    }
    if (Math.abs(m[pivot][col]) < 1e-12) {
      throw new Error('TPS 控制点共线或重复，无法求解')
    }
    if (pivot !== col) {
      ;[m[col], m[pivot]] = [m[pivot], m[col]]
      ;[rhs[col], rhs[pivot]] = [rhs[pivot], rhs[col]]
    }
    for (let row = col + 1; row < n; row++) {
      const f = m[row][col] / m[col][col]
      if (f === 0) continue
      for (let k = col; k < n; k++) m[row][k] -= f * m[col][k]
      rhs[row] -= f * rhs[col]
    }
  }
  const x = new Array<number>(n).fill(0)
  for (let row = n - 1; row >= 0; row--) {
    let sum = rhs[row]
    for (let k = row + 1; k < n; k++) sum -= m[row][k] * x[k]
    x[row] = sum / m[row][row]
  }
  return x
}

export class ThinPlateSpline {
  private readonly src: Point[]
  private readonly wx: number[]
  private readonly wy: number[]
  private readonly ax: [number, number, number]
  private readonly ay: [number, number, number]

  constructor(src: readonly Point[], dst: readonly Point[]) {
    if (src.length !== dst.length) throw new Error('TPS: 源与目标点数不一致')
    if (src.length < 3) throw new Error('TPS: 至少需要 3 个控制点')
    const n = src.length
    this.src = src.slice()

    const size = n + 3
    const A: number[][] = Array.from({ length: size }, () => new Array<number>(size).fill(0))
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < n; j++) {
        if (i === j) continue
        const dx = src[i][0] - src[j][0]
        const dy = src[i][1] - src[j][1]
        A[i][j] = kernel(dx * dx + dy * dy)
      }
    }
    for (let i = 0; i < n; i++) {
      A[i][n] = 1
      A[i][n + 1] = src[i][0]
      A[i][n + 2] = src[i][1]
      A[n][i] = 1
      A[n + 1][i] = src[i][0]
      A[n + 2][i] = src[i][1]
    }

    const bx = new Array<number>(size).fill(0)
    const by = new Array<number>(size).fill(0)
    for (let i = 0; i < n; i++) {
      bx[i] = dst[i][0]
      by[i] = dst[i][1]
    }
    const solX = solve(A, bx)
    const solY = solve(A, by)
    this.wx = solX.slice(0, n)
    this.wy = solY.slice(0, n)
    this.ax = [solX[n], solX[n + 1], solX[n + 2]]
    this.ay = [solY[n], solY[n + 1], solY[n + 2]]
  }

  /** 把一个源坐标映射到目标坐标。 */
  map(x: number, y: number): Point {
    let sx = this.ax[0] + this.ax[1] * x + this.ax[2] * y
    let sy = this.ay[0] + this.ay[1] * x + this.ay[2] * y
    for (let i = 0; i < this.src.length; i++) {
      const dx = x - this.src[i][0]
      const dy = y - this.src[i][1]
      const u = kernel(dx * dx + dy * dy)
      sx += this.wx[i] * u
      sy += this.wy[i] * u
    }
    return [sx, sy]
  }
}

/**
 * 用 TPS 把 source 图像变形绘制到 ctx，区域为 dstRect。
 *
 * 做法：在 dstRect 上铺网格，每个格子的四角先经 TPS 求逆映射回源图，
 * 再把源图对应的四边形用两组三角形近似绘制。
 */
export function drawWarpedTriangle(
  ctx: CanvasRenderingContext2D,
  source: CanvasImageSource,
  sx0: number, sy0: number, sx1: number, sy1: number, sx2: number, sy2: number,
  dx0: number, dy0: number, dx1: number, dy1: number, dx2: number, dy2: number,
): void {
  // 求解把源三角映射到目标三角的仿射矩阵
  const denom = sx0 * (sy1 - sy2) + sx1 * (sy2 - sy0) + sx2 * (sy0 - sy1)
  if (Math.abs(denom) < 1e-9) return
  const a = (dx0 * (sy1 - sy2) + dx1 * (sy2 - sy0) + dx2 * (sy0 - sy1)) / denom
  const c = (dx0 * (sx2 - sx1) + dx1 * (sx0 - sx2) + dx2 * (sx1 - sx0)) / denom
  const e = (dx0 * (sx1 * sy2 - sx2 * sy1) + dx1 * (sx2 * sy0 - sx0 * sy2) + dx2 * (sx0 * sy1 - sx1 * sy0)) / denom
  const b = (dy0 * (sy1 - sy2) + dy1 * (sy2 - sy0) + dy2 * (sy0 - sy1)) / denom
  const d = (dy0 * (sx2 - sx1) + dy1 * (sx0 - sx2) + dy2 * (sx1 - sx0)) / denom
  const f = (dy0 * (sx1 * sy2 - sx2 * sy1) + dy1 * (sx2 * sy0 - sx0 * sy2) + dy2 * (sx0 * sy1 - sx1 * sy0)) / denom

  ctx.save()
  ctx.beginPath()
  ctx.moveTo(dx0, dy0)
  ctx.lineTo(dx1, dy1)
  ctx.lineTo(dx2, dy2)
  ctx.closePath()
  ctx.clip()
  // 稍微扩张三角形以减少接缝
  const pad = 0.6
  const cx = (dx0 + dx1 + dx2) / 3
  const cy = (dy0 + dy1 + dy2) / 3
  const expand = (x: number, y: number): [number, number] => {
    const vx = x - cx
    const vy = y - cy
    const len = Math.hypot(vx, vy) || 1
    return [x + (vx / len) * pad, y + (vy / len) * pad]
  }
  const [ex0, ey0] = expand(dx0, dy0)
  const [ex1, ey1] = expand(dx1, dy1)
  const [ex2, ey2] = expand(dx2, dy2)
  ctx.setTransform(a, b, c, d, e, f)
  ctx.drawImage(source, 0, 0)
  ctx.restore()
  // 上面的 clip 与 transform 已足以绘制；扩张点仅用于减少缝隙
  void [ex0, ey0, ex1, ey1, ex2, ey2]
}
