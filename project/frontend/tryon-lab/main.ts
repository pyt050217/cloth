/**
 * 试穿算法独立验证页（不接入应用）。
 *
 * 用真实衣物照片跑完整管线，输出并排对比图与耗时。
 */

import {
  alphaBounds,
  cropToBounds,
  estimateGarmentKeypoints,
  keepLargestComponent,
  matteByBackground,
  medianFilter,
  readImage,
} from '../src/tryon/imagePipeline'
import { compositeGarment } from '../src/tryon/composite'
import { renderBodyFront, type BodyAnchors } from '../src/tryon/bodyRender'
import { DEFAULT_PARAMS, type AvatarParams, type BodyShape } from '../src/avatar/parametrics'

const GARMENTS = [
  { id: 'top', label: '短袖（印花）', url: '/tryon-test/top.jpg', kind: 'top' },
  { id: 'tshirt-blue', label: '短袖（蓝色纯色）', url: '/tryon-test/tshirt-blue.jpeg', kind: 'top' },
  { id: 'sweater', label: '长袖毛衣', url: '/tryon-test/sweater.jpg', kind: 'top' },
  { id: 'trousers', label: '长裤', url: '/tryon-test/trousers.jpg', kind: 'bottom' },
  { id: 'jeans', label: '牛仔裤', url: '/tryon-test/jeans.jpg', kind: 'bottom' },
  { id: 'polo', label: 'Polo 衫（白底）', url: '/tryon-test/polo.jpg', kind: 'top' },
  { id: 'tee-banfu5', label: '白底印花 T（蓝泡泡）', url: '/tryon-test/tee-banfu5.jpg', kind: 'top' },
  { id: 'tee-banfu2', label: '白底印花 T（蓝波纹）', url: '/tryon-test/tee-banfu2.jpg', kind: 'top' },
  { id: 'tee-drop', label: '白底印花 T（小图案）', url: '/tryon-test/tee-drop.jpg', kind: 'top' },
  { id: 'tee-fiorucci', label: '白底印花 T（横幅）', url: '/tryon-test/tee-fiorucci.jpg', kind: 'top' },
  { id: 'dress-bw', label: '黑白连衣裙（人台）', url: '/tryon-test/dress-bw.jpg', kind: 'dress' },
  { id: 'dress-floral', label: '印花连衣裙（白底）', url: '/tryon-test/dress-floral.jpg', kind: 'dress' },
  { id: 'dress', label: '连衣裙（杂背景，预期失败）', url: '/tryon-test/dress.jpg', kind: 'dress' },
]

const els = {
  select: document.getElementById('garment') as HTMLSelectElement,
  bust: document.getElementById('bust') as HTMLInputElement,
  waist: document.getElementById('waist') as HTMLInputElement,
  hip: document.getElementById('hip') as HTMLInputElement,
  heightCm: document.getElementById('heightCm') as HTMLInputElement,
  shape: document.getElementById('shape') as HTMLSelectElement,
  run: document.getElementById('run') as HTMLButtonElement,
  orig: document.getElementById('orig') as HTMLImageElement,
  cutout: document.getElementById('cutout') as HTMLCanvasElement,
  kp: document.getElementById('kp')!,
  body: document.getElementById('body') as HTMLCanvasElement,
  bodyStat: document.getElementById('bodyStat')!,
  result: document.getElementById('result') as HTMLCanvasElement,
  resultStat: document.getElementById('resultStat')!,
}

for (const g of GARMENTS) {
  const o = document.createElement('option')
  o.value = g.id
  o.textContent = g.label
  els.select.append(o)
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('图片加载失败: ' + url))
    img.src = url
  })
}

function drawRgba(canvas: HTMLCanvasElement, img: { width: number; height: number; data: Uint8ClampedArray }, bg = '#fff') {
  canvas.width = img.width
  canvas.height = img.height
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, img.width, img.height)
  const data = ctx.createImageData(img.width, img.height)
  data.data.set(img.data)
  const tmp = document.createElement('canvas')
  tmp.width = img.width
  tmp.height = img.height
  tmp.getContext('2d')!.putImageData(data, 0, 0)
  ctx.drawImage(tmp, 0, 0)
}

async function run() {
  els.run.disabled = true
  try {
    const item = GARMENTS.find((g) => g.id === els.select.value) ?? GARMENTS[0]
    const img = await loadImage(item.url)
    els.orig.src = item.url

    const t0 = performance.now()
    const raw = readImage(img)
    const matted = matteByBackground(raw)
    const denoised = medianFilter(matted)
    const { image: cut, keepRatio } = keepLargestComponent(denoised)
    const bounds = alphaBounds(cut)
    if (!bounds) throw new Error('去背景后没有可用区域')
    const cropped = cropToBounds(cut, bounds)
    const kind = item.kind as 'top' | 'bottom' | 'dress'
    const kp = estimateGarmentKeypoints(cropped, kind)
    const tCut = performance.now() - t0

    drawRgba(els.cutout, cropped)
    // 在缩略图上画出关键点
    const cctx = els.cutout.getContext('2d')!
    cctx.fillStyle = '#e04040'
    const pts: [number, number][] = [kp.neck, kp.shoulderL, kp.shoulderR, kp.cuffL, kp.cuffR, kp.waistL, kp.waistR, kp.hemL, kp.hemR]
    for (const [x, y] of pts) {
      cctx.beginPath()
      cctx.arc(x * cropped.width, y * cropped.height, 4, 0, Math.PI * 2)
      cctx.fill()
    }
    els.kp.textContent = `去背景 ${tCut.toFixed(0)}ms · 保留主区域 ${(keepRatio * 100).toFixed(1)}% · ${cropped.width}×${cropped.height} · ${kp.longSleeve ? '长袖' : '短袖'} · 衣身宽度比 ${kp.bodyRatio.toFixed(2)}`

    const params: AvatarParams = {
      ...DEFAULT_PARAMS,
      heightCm: Number(els.heightCm.value) || 165,
      bustCm: Number(els.bust.value) || null,
      waistCm: Number(els.waist.value) || null,
      hipCm: Number(els.hip.value) || null,
      bodyType: els.shape.value as BodyShape,
    }

    const t1 = performance.now()
    const body = await renderBodyFront(params)
    const tBody = performance.now() - t1
    els.body.width = body.canvas.width
    els.body.height = body.canvas.height
    els.body.getContext('2d')!.drawImage(body.canvas, 0, 0)
    els.bodyStat.textContent = `3D 渲染 ${tBody.toFixed(0)}ms · ${body.canvas.width}×${body.canvas.height}`

    const t2 = performance.now()
    els.result.width = body.canvas.width
    els.result.height = body.canvas.height
    const rctx = els.result.getContext('2d')!
    rctx.drawImage(body.canvas, 0, 0)
    // 下装：把关键点映射到下半身锚点，复用同一套 TPS 合成
    let anchors = body.anchors
    if (kind === 'dress') {
      // 连衣裙：肩/胸用人体锚点，裙摆落到膝盖上方而不是腰。
      const toPx = (x: number, yFrac: number): [number, number] => [
        body.anchors.width / 2 + x * body.anchors.width,
        body.anchors.height * yFrac,
      ]
      // 上身沿用真实躯干锚点（肩/胸/腰），只把下摆下移到膝盖附近。
      // 裙摆横向宽度按「胯宽 + 一点展开」，而不是腰宽的比例——否则 A 字裙会被压细。
      const waistHalf = (body.anchors.waistR[0] - body.anchors.waistL[0]) / 2
      const hipHalf = waistHalf * 1.28
      const hemYPx = body.anchors.height * 0.78
      anchors = {
        ...body.anchors,
        waistL: body.anchors.waistL,
        waistR: body.anchors.waistR,
        hemL: [body.anchors.width / 2 - hipHalf, hemYPx],
        hemR: [body.anchors.width / 2 + hipHalf, hemYPx],
      } satisfies BodyAnchors
    }
    if (kind === 'bottom') {
      const H = body.anchors.height
      // 由身高比例推算腰头 / 胯 / 脚踝的像素位置与左右边界
      const pxPerM = body.anchors.height / (body.anchors.height * 1.12)
      void pxPerM
      const toPx = (x: number, yFrac: number): [number, number] => [
        body.anchors.width / 2 + x * body.anchors.width,
        body.anchors.height * yFrac,
      ]
      anchors = {
        ...body.anchors,
        neck: toPx(0, 0.40),
        shoulderL: toPx(-0.115, 0.40),
        shoulderR: toPx(0.115, 0.40),
        cuffL: toPx(-0.13, 0.47),
        cuffR: toPx(0.13, 0.47),
        waistL: toPx(-0.10, 0.40),
        waistR: toPx(0.10, 0.40),
        hemL: toPx(-0.09, 0.94),
        hemR: toPx(0.09, 0.94),
      } satisfies BodyAnchors
      void H
    }
    compositeGarment(rctx, cropped, kp, body.anchors, 22, anchors, kind !== 'top')
    const tComp = performance.now() - t2
    els.resultStat.textContent = `合成 ${tComp.toFixed(0)}ms · 总计 ${(tCut + tBody + tComp).toFixed(0)}ms`
    ;(window as unknown as { __anchors: unknown }).__anchors = {
      base: { w: body.anchors.width, h: body.anchors.height, waistL: body.anchors.waistL, waistR: body.anchors.waistR, shoulderL: body.anchors.shoulderL, shoulderR: body.anchors.shoulderR, hemL: body.anchors.hemL, hemR: body.anchors.hemR },
      used: { hemL: anchors.hemL, hemR: anchors.hemR, waistL: anchors.waistL, waistR: anchors.waistR, neck: anchors.neck },
      kp: { neck: kp.neck, shoulderL: kp.shoulderL, shoulderR: kp.shoulderR, waistL: kp.waistL, waistR: kp.waistR, hemL: kp.hemL, hemR: kp.hemR, extra: kp.extra ?? null },
      garment: { w: cropped.width, h: cropped.height },
    }
  } catch (e) {
    els.resultStat.innerHTML = `<span class="err">${String(e)}</span>`
    console.error(e)
  } finally {
    els.run.disabled = false
  }
}

els.run.addEventListener('click', () => void run())
void run()
