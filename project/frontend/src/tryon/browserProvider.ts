/**
 * 浏览器端预览提供者：把真实衣物照片合成到参数化人体渲染图上。
 *
 * 全部计算在浏览器本地完成（Canvas 2D + TPS），不请求任何服务，
 * 不上传衣物照片与身体参数。
 */

import { compositeGarment } from './composite'
import { renderBodyFront } from './bodyRender'
import {
  alphaBounds,
  cropToBounds,
  estimateGarmentKeypoints,
  keepLargestComponent,
  matteByBackground,
  medianFilter,
  readImage,
  type GarmentKind,
} from './imagePipeline'
import { cropToRect } from './imagePipeline'
import type {
  TryOnGarment,
  TryOnProviderResultBase,
  TryOnRequest,
  VirtualTryOnProvider,
} from './provider'
import type { AvatarParams, BodyShape } from '../avatar/parametrics'
import type { BodyAnchors } from './bodyRender'

/**
 * 通过 fetch + Blob 取照片，而不是直接给 <img src>。
 *
 * 照片接口需要登录 Cookie；直接 <img> 在某些上下文会丢失凭据或返回错误页，
 * 用 fetch（credentials: same-origin）能明确拿到 401/404 并给出可读提示。
 */
async function loadImage(url: string): Promise<HTMLImageElement> {
  // 照片接口带 Cache-Control: private, max-age=300。用户替换照片后，试穿会
  // 继续用旧图长达 5 分钟——试穿必须反映当前照片，所以每次重新校验
  // （'no-cache' 允许 304，不会重复下载未变化的字节）。
  const response = await fetch(url, { credentials: 'same-origin', cache: 'no-cache' })
  if (!response.ok) {
    throw new Error(
      response.status === 401
        ? '照片需要登录后才能读取，请重新登录后再试'
        : `衣物照片读取失败（HTTP ${response.status}）`,
    )
  }
  const blob = await response.blob()
  if (!blob.type.startsWith('image/')) {
    throw new Error('衣物照片接口返回的不是图片')
  }
  const objectUrl = URL.createObjectURL(blob)
  try {
    return await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => reject(new Error('衣物照片解码失败'))
      img.src = objectUrl
    })
  } finally {
    // 图片解码后即可释放，绘制时用的是已解码位图。
    setTimeout(() => URL.revokeObjectURL(objectUrl), 5000)
  }
}

function kindOf(category: string): GarmentKind | null {
  if (category === 'top') return 'top'
  if (category === 'bottom') return 'bottom'
  if (category === 'dress') return 'dress'
  return null
}

/** 下装锚点：腰头在上，裤脚/裙摆在脚踝附近。 */
function lowerAnchors(base: BodyAnchors): BodyAnchors {
  const toPx = (xFrac: number, yFrac: number): [number, number] => [
    base.width / 2 + xFrac * base.width,
    base.height * yFrac,
  ]
  return {
    ...base,
    neck: toPx(0, 0.4),
    shoulderL: toPx(-0.115, 0.4),
    shoulderR: toPx(0.115, 0.4),
    cuffL: toPx(-0.13, 0.47),
    cuffR: toPx(0.13, 0.47),
    waistL: toPx(-0.1, 0.4),
    waistR: toPx(0.1, 0.4),
    hemL: toPx(-0.09, 0.94),
    hemR: toPx(0.09, 0.94),
  }
}

/** 连衣裙锚点：上身沿用真实躯干，只把下摆下移到膝盖附近。 */
function dressAnchors(base: BodyAnchors): BodyAnchors {
  const waistHalf = (base.waistR[0] - base.waistL[0]) / 2
  const hipHalf = waistHalf * 1.28
  const hemY = base.height * 0.78
  return {
    ...base,
    hemL: [base.width / 2 - hipHalf, hemY],
    hemR: [base.width / 2 + hipHalf, hemY],
  }
}

/** 把一件衣物照片处理成可合成的裁剪图 + 关键点。 */
async function prepareGarment(garment: TryOnGarment, kind: GarmentKind) {
  const img = await loadImage(garment.photoUrl)
  const raw = readImage(img)
  if (garment.manualCrop) {
    // 用户手动圈定区域：直接按矩形裁剪，再在矩形内做一次颜色抠图。
    const matted = matteByBackground(raw)
    const denoised = medianFilter(matted)
    const rect = cropToRect(denoised, garment.manualCrop)
    const bounds = alphaBounds(rect)
    const cropped = bounds ? cropToBounds(rect, bounds) : rect
    return { cropped, keypoints: estimateGarmentKeypoints(cropped, kind) }
  }
  const matted = matteByBackground(raw)
  const denoised = medianFilter(matted)
  const { image } = keepLargestComponent(denoised)
  const bounds = alphaBounds(image)
  if (!bounds) {
    throw new Error(
      '去背景后没有可用区域。请换一张背景更干净的衣物照片，或用「手动裁剪」圈出衣物。',
    )
  }
  const cropped = cropToBounds(image, bounds)
  return { cropped, keypoints: estimateGarmentKeypoints(cropped, kind) }
}

/** 在给定画布上把一件衣物合成到人体。 */
function drawGarment(
  ctx: CanvasRenderingContext2D,
  garment: { cropped: ReturnType<typeof cropToBounds>; keypoints: ReturnType<typeof estimateGarmentKeypoints> },
  base: BodyAnchors,
  kind: GarmentKind,
) {
  const anchors =
    kind === 'bottom' ? lowerAnchors(base) : kind === 'dress' ? dressAnchors(base) : base
  compositeGarment(ctx, garment.cropped, garment.keypoints, base, 22, anchors, kind !== 'top')
}

export const browserProvider: VirtualTryOnProvider = {
  id: 'browser-preview',
  label: '浏览器近似预览',
  async available() {
    return { ok: true }
  },
  async generate(request: TryOnRequest) {
    const started = performance.now()
    const kind = kindOf(request.garment.category)
    if (!kind) {
      throw new Error('该类别暂不支持预览')
    }

    // 1. 主衣物
    const main = await prepareGarment(request.garment, kind)
    // 1b. 可选的下装（组合试穿）：先画上衣再画下装，下装压在腰线上更自然
    const bottomKind: GarmentKind = 'bottom'
    const extra =
      request.plusBottom && kind === 'top'
        ? await prepareGarment(request.plusBottom, bottomKind)
        : null

    // 2. 人体：参数化渲染 + 锚点
    const avatarParams: AvatarParams = {
      heightCm: request.avatar.heightCm,
      weightKg: request.avatar.weightKg,
      skin: request.avatar.skin,
      bodyType: request.avatar.bodyType as BodyShape,
      // v9 的发型只影响 3D 展示；二维试穿用的是人体正面渲染，发型不参与，
      // 但 AvatarParams 需要这个字段。
      hair: 'long',
      bustCm: request.avatar.bustCm,
      waistCm: request.avatar.waistCm,
      hipCm: request.avatar.hipCm,
    }
    const body = await renderBodyFront(avatarParams)

    // 3. 合成
    const canvas = document.createElement('canvas')
    canvas.width = body.canvas.width
    canvas.height = body.canvas.height
    const ctx = canvas.getContext('2d')!
    ctx.drawImage(body.canvas, 0, 0)
    drawGarment(ctx, main, body.anchors, kind)
    if (extra) drawGarment(ctx, extra, body.anchors, bottomKind)

    return {
      imageUrl: canvas.toDataURL('image/png'),
      provider: 'browser-preview',
      exactClothSimulation: false,
      elapsedMs: Math.round(performance.now() - started),
      note: extra
        ? '浏览器端二维近似预览（上衣 + 下装）：只做正面图像变形，不是三维布料仿真。'
        : '浏览器端二维近似预览：只做正面图像变形，不是三维布料仿真。',
    } satisfies TryOnProviderResultBase
  },
}
