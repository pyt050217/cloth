/**
 * 试穿合成：把去背后的衣物贴到 3D 人体渲染图上。
 *
 * 步骤（全部在 Canvas 2D 上）：
 * 1. 取人体渲染图的躯干区域（由 3D 场景按相机参数投影得到）。
 * 2. 从衣物图估计关键点（肩、袖口、腰、下摆）。
 * 3. 用 TPS 把衣物控制点映射到人体对应位置。
 * 4. 按网格分三角形绘制，得到非刚性变形后的衣物。
 * 5. 用人体轮廓遮罩裁掉超出身体的部分，再做边缘羽化。
 */

import { ThinPlateSpline, type Point } from './tps'
import type { GarmentKeypoints, Rgba } from './imagePipeline'

/** 人体正面投影的关键点（图片像素坐标）。 */
export interface BodyAnchors {
  /** 领口中点 */
  neck: Point
  shoulderL: Point
  shoulderR: Point
  /** 袖口（短袖时为上臂中段，长袖时为手腕） */
  cuffL: Point
  cuffR: Point
  waistL: Point
  waistR: Point
  hemL: Point
  hemR: Point
  /** 躯干轮廓遮罩（与渲染图同尺寸，alpha>0 表示在人体内） */
  silhouette: Uint8ClampedArray
  width: number
  height: number
}

/**
 * 生成「凸包式」轮廓遮罩：逐行取最左到最右，填满中间空隙。
 *
 * 裙摆横跨双腿，若直接用人体轮廓会把两腿之间裁空。下装/连衣裙用这个
 * 版本更合理；上衣仍用真实轮廓，让手臂边缘保持自然。
 */
export function fillSilhouette(silhouette: Uint8ClampedArray, width: number, height: number): Uint8ClampedArray {
  const out = new Uint8ClampedArray(silhouette.length)
  for (let y = 0; y < height; y++) {
    let left = -1
    let right = -1
    for (let x = 0; x < width; x++) {
      if (silhouette[y * width + x] > 40) {
        if (left < 0) left = x
        right = x
      }
    }
    if (left < 0) continue
    for (let x = left; x <= right; x++) out[y * width + x] = 255
  }
  return out
}

/** 把图像缓冲区转成可绘制到 canvas 的 ImageBitmap 风格。 */
function toCanvas(img: Rgba): HTMLCanvasElement {
  const c = document.createElement('canvas')
  c.width = img.width
  c.height = img.height
  const ctx = c.getContext('2d')!
  const data = ctx.createImageData(img.width, img.height)
  data.data.set(img.data)
  ctx.putImageData(data, 0, 0)
  return c
}

/**
 * 用 TPS 变形并合成衣物。
 *
 * `keypoints` 是衣物的归一化关键点，`anchors` 是人体像素坐标。
 * `grid` 越大越平滑但越慢；24 在普通笔记本上仍是毫秒级。
 */
export function compositeGarment(
  target: CanvasRenderingContext2D,
  garment: Rgba,
  keypoints: GarmentKeypoints,
  anchors: BodyAnchors,
  grid = 22,
  anchorsOverride?: BodyAnchors,
  fillHoles = false,
): void {
  const gw = garment.width
  const gh = garment.height
  const gsrc = toCanvas(garment)
  const A = anchorsOverride ?? anchors

  // 衣物控制点（源，像素）与目标点（人体渲染图）
  const srcPts: Point[] = [
    [keypoints.neck[0] * gw, keypoints.neck[1] * gh],
    [keypoints.shoulderL[0] * gw, keypoints.shoulderL[1] * gh],
    [keypoints.shoulderR[0] * gw, keypoints.shoulderR[1] * gh],
    [keypoints.cuffL[0] * gw, keypoints.cuffL[1] * gh],
    [keypoints.cuffR[0] * gw, keypoints.cuffR[1] * gh],
    [keypoints.waistL[0] * gw, keypoints.waistL[1] * gh],
    [keypoints.waistR[0] * gw, keypoints.waistR[1] * gh],
    [keypoints.hemL[0] * gw, keypoints.hemL[1] * gh],
    [keypoints.hemR[0] * gw, keypoints.hemR[1] * gh],
  ]
  const dstPts: Point[] = [
    A.neck,
    A.shoulderL,
    A.shoulderR,
    A.cuffL,
    A.cuffR,
    A.waistL,
    A.waistR,
    A.hemL,
    A.hemR,
  ]
  // 中段控制点：按衣身高度线性插值左右边界，避免大片区域被拉直
  const lerp = (a: Point, b: Point, t: number): Point => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
  if (keypoints.extra && A === anchors) {
    for (const e of keypoints.extra) {
      srcPts.push([e.src[0] * gw, e.src[1] * gh])
      const t = e.src[1]
      if (e.key === 'upperL') dstPts.push(lerp(A.shoulderL, A.waistL, 0.45))
      else if (e.key === 'upperR') dstPts.push(lerp(A.shoulderR, A.waistR, 0.45))
      else if (e.key === 'midL') dstPts.push(lerp(A.waistL, A.hemL, 0.5))
      else if (e.key === 'midR') dstPts.push(lerp(A.waistR, A.hemR, 0.5))
      else dstPts.push(lerp(lerp(A.hemL, A.hemR, 0.5), A.waistL, 0.5))
      void t
    }
  }

  // 先在离屏画布上绘制变形后的整件衣物
  const layer = document.createElement('canvas')
  layer.width = anchors.width
  layer.height = anchors.height
  const lctx = layer.getContext('2d')!
  lctx.imageSmoothingEnabled = true
  lctx.imageSmoothingQuality = 'high'

  // 目标区域：从控制点包围盒外扩一点
  const xs = dstPts.map((p) => p[0])
  const ys = dstPts.map((p) => p[1])
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const padX = (maxX - minX) * 0.12
  const padY = (maxY - minY) * 0.10

  // 用 TPS 求逆：把目标网格点映射回源图，逐三角形绘制
  // TPS 正向是 src→dst，绘制需要 dst→src，所以再解一次反向 TPS。
  // 过滤退化控制点：源或目标过近会让 TPS 病态（表现为整件衣物被斜切）。
  // 先把重复/极近的目标点合并，再解逆变换。
  const minSep = Math.max(4, gw * 0.02)
  const keptSrc: Point[] = []
  const keptDst: Point[] = []
  for (let i = 0; i < dstPts.length; i++) {
    const dup = keptDst.some(
      (p) => Math.hypot(p[0] - dstPts[i][0], p[1] - dstPts[i][1]) < minSep,
    )
    if (!dup) {
      keptSrc.push(srcPts[i])
      keptDst.push(dstPts[i])
    }
  }
  if (keptSrc.length < 4) {
    // 控制点太少：退化为「按包围盒仿射缩放」，仍不会编造衣物形状。
    drawBoundingBoxFit(lctx, gsrc, keypoints, A)
    return finishWithMask(target, layer, A, fillHoles)
  }
  const inverse = new ThinPlateSpline(keptDst, keptSrc)

  const stepX = (maxX - minX + padX * 2) / grid
  const stepY = (maxY - minY + padY * 2) / grid
  for (let gy = 0; gy < grid; gy++) {
    for (let gx = 0; gx < grid; gx++) {
      const x0 = minX - padX + gx * stepX
      const y0 = minY - padY + gy * stepY
      const x1 = x0 + stepX
      const y1 = y0 + stepY
      // 目标四边形四角
      const s00 = inverse.map(x0, y0)
      const s10 = inverse.map(x1, y0)
      const s01 = inverse.map(x0, y1)
      const s11 = inverse.map(x1, y1)
      drawTexTriangle(lctx, gsrc, s00, s10, s11, [x0, y0], [x1, y0], [x1, y1])
      drawTexTriangle(lctx, gsrc, s00, s11, s01, [x0, y0], [x1, y1], [x0, y1])
    }
  }

  finishWithMask(target, layer, A, fillHoles)
}

/** 围度盒仿射兜底：把整件衣物按控制点包围盒缩放贴上去。 */
function drawBoundingBoxFit(
  ctx: CanvasRenderingContext2D,
  image: CanvasImageSource,
  keypoints: GarmentKeypoints,
  A: BodyAnchors,
): void {
  const xs = [keypoints.shoulderL[0], keypoints.shoulderR[0], keypoints.hemL[0], keypoints.hemR[0]]
  const ys = [keypoints.shoulderL[1], keypoints.hemL[1]]
  const srcMinX = Math.min(...xs) * (image as HTMLCanvasElement).width
  const srcMaxX = Math.max(...xs) * (image as HTMLCanvasElement).width
  const srcMinY = Math.min(...ys) * (image as HTMLCanvasElement).height
  const srcMaxY = Math.max(...ys) * (image as HTMLCanvasElement).height
  const dstMinX = Math.min(A.shoulderL[0], A.hemL[0])
  const dstMaxX = Math.max(A.shoulderR[0], A.hemR[0])
  const dstMinY = A.shoulderL[1]
  const dstMaxY = A.hemL[1]
  const sx = (dstMaxX - dstMinX) / Math.max(1, srcMaxX - srcMinX)
  const sy = (dstMaxY - dstMinY) / Math.max(1, srcMaxY - srcMinY)
  ctx.save()
  ctx.translate(dstMinX, dstMinY)
  ctx.scale(sx, sy)
  ctx.translate(-srcMinX, -srcMinY)
  ctx.drawImage(image, 0, 0)
  ctx.restore()
}

/** 把已绘制好的衣物层按人体轮廓裁一遍并贴到目标画布。 */
function finishWithMask(
  target: CanvasRenderingContext2D,
  layer: HTMLCanvasElement,
  A: BodyAnchors,
  fillHoles: boolean,
): void {
  const maskCanvas = document.createElement('canvas')
  maskCanvas.width = A.width
  maskCanvas.height = A.height
  const mctx = maskCanvas.getContext('2d')!
  const maskSource = fillHoles ? fillSilhouette(A.silhouette, A.width, A.height) : A.silhouette
  const maskData = mctx.createImageData(A.width, A.height)
  for (let i = 0; i < maskSource.length; i++) {
    maskData.data[i * 4] = 255
    maskData.data[i * 4 + 1] = 255
    maskData.data[i * 4 + 2] = 255
    maskData.data[i * 4 + 3] = maskSource[i]
  }
  mctx.putImageData(maskData, 0, 0)
  const clipped = document.createElement('canvas')
  clipped.width = A.width
  clipped.height = A.height
  const cctx = clipped.getContext('2d')!
  cctx.drawImage(layer, 0, 0)
  cctx.globalCompositeOperation = 'destination-in'
  cctx.drawImage(maskCanvas, 0, 0)
  cctx.globalCompositeOperation = 'source-over'
  target.save()
  target.shadowColor = 'rgba(40,34,26,0.18)'
  target.shadowBlur = 6
  target.shadowOffsetY = 2
  target.drawImage(clipped, 0, 0)
  target.restore()
}

/** 绘制一个「源三角 → 目标三角」的纹理映射。 */
function drawTexTriangle(
  ctx: CanvasRenderingContext2D,
  image: CanvasImageSource,
  s0: Point, s1: Point, s2: Point,
  d0: Point, d1: Point, d2: Point,
): void {
  const denom = s0[0] * (s1[1] - s2[1]) + s1[0] * (s2[1] - s0[1]) + s2[0] * (s0[1] - s1[1])
  if (Math.abs(denom) < 1e-9) return
  const a = (d0[0] * (s1[1] - s2[1]) + d1[0] * (s2[1] - s0[1]) + d2[0] * (s0[1] - s1[1])) / denom
  const c = (d0[0] * (s2[0] - s1[0]) + d1[0] * (s0[0] - s2[0]) + d2[0] * (s1[0] - s0[0])) / denom
  const e = (d0[0] * (s1[0] * s2[1] - s2[0] * s1[1]) + d1[0] * (s2[0] * s0[1] - s0[0] * s2[1]) + d2[0] * (s0[0] * s1[1] - s1[0] * s0[1])) / denom
  const b = (d0[1] * (s1[1] - s2[1]) + d1[1] * (s2[1] - s0[1]) + d2[1] * (s0[1] - s1[1])) / denom
  const d = (d0[1] * (s2[0] - s1[0]) + d1[1] * (s0[0] - s2[0]) + d2[1] * (s1[0] - s0[0])) / denom
  const f = (d0[1] * (s1[0] * s2[1] - s2[0] * s1[1]) + d1[1] * (s2[0] * s0[1] - s0[0] * s2[1]) + d2[1] * (s0[0] * s1[1] - s1[0] * s0[1])) / denom

  // 把裁剪三角形向外扩张 ~0.7px，消除相邻三角形之间的抗锯齿接缝
  // （否则会看到网格线）。
  const cx = (d0[0] + d1[0] + d2[0]) / 3
  const cy = (d0[1] + d1[1] + d2[1]) / 3
  const grow = (p: Point): Point => {
    const vx = p[0] - cx
    const vy = p[1] - cy
    const len = Math.hypot(vx, vy) || 1
    return [p[0] + (vx / len) * 0.8, p[1] + (vy / len) * 0.8]
  }
  const g0 = grow(d0)
  const g1 = grow(d1)
  const g2 = grow(d2)
  ctx.save()
  ctx.beginPath()
  ctx.moveTo(g0[0], g0[1])
  ctx.lineTo(g1[0], g1[1])
  ctx.lineTo(g2[0], g2[1])
  ctx.closePath()
  ctx.clip()
  ctx.setTransform(a, b, c, d, e, f)
  ctx.drawImage(image, 0, 0)
  ctx.restore()
}
