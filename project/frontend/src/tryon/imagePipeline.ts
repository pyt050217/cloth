/**
 * 浏览器端轻量试穿的图像处理工具。
 *
 * 全部在本地 Canvas 上完成，不请求任何服务，也不上传图片。
 * 只用传统图像处理（颜色距离 + 连通域 + 形态学），不依赖模型。
 */

/** RGBA 像素缓冲区。 */
export interface Rgba {
  width: number
  height: number
  data: Uint8ClampedArray
}

export function readImage(image: HTMLImageElement): Rgba {
  const canvas = document.createElement('canvas')
  canvas.width = image.naturalWidth || image.width
  canvas.height = image.naturalHeight || image.height
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) throw new Error('无法创建 2D 上下文')
  ctx.drawImage(image, 0, 0)
  const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height)
  return { width: canvas.width, height: canvas.height, data: imageData.data }
}

/** 从四角采样背景色，取中位数以抗噪。 */
export function estimateBackground(img: Rgba): { r: number; g: number; b: number } {
  const { width: w, height: h, data } = img
  const pts: [number, number][] = [
    [2, 2], [w - 3, 2], [2, h - 3], [w - 3, h - 3],
    [w >> 1, 2], [w >> 1, h - 3], [2, h >> 1], [w - 3, h >> 1],
  ]
  const sample = pts.map(([x, y]) => {
    const i = (y * w + x) * 4
    return [data[i], data[i + 1], data[i + 2]]
  })
  const median = (idx: number) => {
    const v = sample.map((s) => s[idx]).sort((a, b) => a - b)
    return v[v.length >> 1]
  }
  return { r: median(0), g: median(1), b: median(2) }
}

/**
 * 由背景色估计前景 alpha。
 *
 * 用「与背景色的距离」做软阈值：距离小于 lo 视为背景，大于 hi 视为前景，
 * 中间做线性过渡。比硬阈值更耐得住压缩噪点。
 */
export function matteByBackground(img: Rgba, tolLo = 26, tolHi = 64): Rgba {
  const bg = estimateBackground(img)
  const { width: w, height: h, data } = img
  const out = new Uint8ClampedArray(data.length)
  // 背景若是浅色/白色，纯颜色距离无法区分「白 T 恤」和「白背景」。
  // 此时额外用局部亮度方差判断：衣物有褶皱与阴影，背景是平坦的。
  const lightBackground = bg.r + bg.g + bg.b > 690
  const localVar = lightBackground ? localVariance(data, w, h) : null
  for (let i = 0; i < data.length; i += 4) {
    const dr = data[i] - bg.r
    const dg = data[i + 1] - bg.g
    const db = data[i + 2] - bg.b
    const dist = Math.sqrt(dr * dr + dg * dg + db * db)
    let t = Math.min(1, Math.max(0, (dist - tolLo) / (tolHi - tolLo)))
    if (localVar) {
      // 方差低的区域视为平坦背景；衣物内部纹理/褶皱方差更高。
      const v = localVar[i / 4]
      const vt = Math.min(1, Math.max(0, (v - 12) / 70))
      t = Math.max(t, vt)
    }
    out[i] = data[i]
    out[i + 1] = data[i + 1]
    out[i + 2] = data[i + 2]
    out[i + 3] = Math.round(t * 255)
  }
  return { width: w, height: h, data: out }
}

/** 3×3 邻域亮度标准差（每像素一个值）。 */
function localVariance(data: Uint8ClampedArray, w: number, h: number): Float32Array {
  const lum = new Float32Array(w * h)
  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    lum[p] = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]
  }
  const out = new Float32Array(w * h)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sum = 0
      let sum2 = 0
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const nx = Math.min(w - 1, Math.max(0, x + dx))
          const ny = Math.min(h - 1, Math.max(0, y + dy))
          const v = lum[ny * w + nx]
          sum += v
          sum2 += v * v
        }
      }
      const mean = sum / 9
      out[y * w + x] = Math.sqrt(Math.max(0, sum2 / 9 - mean * mean))
    }
  }
  return out
}

/** 3×3 中值滤波，去掉孤立噪点。 */
export function medianFilter(img: Rgba): Rgba {
  const { width: w, height: h, data } = img
  const out = new Uint8ClampedArray(data.length)
  const window: number[] = new Array(9)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4
      out[i] = data[i]
      out[i + 1] = data[i + 1]
      out[i + 2] = data[i + 2]
      let k = 0
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const nx = Math.min(w - 1, Math.max(0, x + dx))
          const ny = Math.min(h - 1, Math.max(0, y + dy))
          window[k++] = data[(ny * w + nx) * 4 + 3]
        }
      }
      window.sort((a, b) => a - b)
      out[i + 3] = window[4]
    }
  }
  return { width: w, height: h, data: out }
}

/** 8-连通域标记；返回每个像素的标签（0 = 背景）与每个标签的像素数。 */
export function labelComponents(alpha: Uint8ClampedArray, width: number, height: number, threshold = 96): {
  labels: Int32Array
  sizes: number[]
} {
  const n = width * height
  const labels = new Int32Array(n)
  const sizes = [0]
  let next = 1
  const stack: number[] = []
  for (let start = 0; start < n; start++) {
    if (labels[start] !== 0 || alpha[start * 4 + 3] < threshold) continue
    const id = next++
    let count = 0
    stack.push(start)
    labels[start] = id
    while (stack.length) {
      const p = stack.pop()!
      count++
      const px = p % width
      const py = (p / width) | 0
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          if (dx === 0 && dy === 0) continue
          const nx = px + dx
          const ny = py + dy
          if (nx < 0 || ny < 0 || nx >= width || ny >= height) continue
          const q = ny * width + nx
          if (labels[q] !== 0 || alpha[q * 4 + 3] < threshold) continue
          labels[q] = id
          stack.push(q)
        }
      }
    }
    sizes[id] = count
  }
  return { labels, sizes }
}

/** 只保留最大的连通域（通常是衣物主体），并把其余像素设为透明。 */
export function keepLargestComponent(img: Rgba, threshold = 96): { image: Rgba; keepRatio: number } {
  const { labels, sizes } = labelComponents(img.data, img.width, img.height, threshold)
  let best = 0
  let bestSize = 0
  for (let i = 1; i < sizes.length; i++) {
    if (sizes[i] > bestSize) {
      bestSize = sizes[i]
      best = i
    }
  }
  // 只保留最大连通域。次要大块通常是照片里的另一件物品或背景，
  // 保留它们会把无关物体贴到袖子上。
  const keep = new Set<number>([best])
  const out = new Uint8ClampedArray(img.data)
  let total = 0
  for (let p = 0; p < labels.length; p++) {
    if (keep.has(labels[p]) && img.data[p * 4 + 3] >= threshold) total++
    if (!keep.has(labels[p])) out[p * 4 + 3] = 0
  }
  return {
    image: { width: img.width, height: img.height, data: out },
    keepRatio: total / Math.max(1, labels.length),
  }
}

export interface Bounds {
  minX: number
  minY: number
  maxX: number
  maxY: number
  width: number
  height: number
}

/** 不透明像素的包围盒。 */
export function alphaBounds(img: Rgba, threshold = 24): Bounds | null {
  const { width: w, height: h, data } = img
  let minX = w
  let minY = h
  let maxX = -1
  let maxY = -1
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (data[(y * w + x) * 4 + 3] < threshold) continue
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (y < minY) minY = y
      if (y > maxY) maxY = y
    }
  }
  if (maxX < 0) return null
  return { minX, minY, maxX, maxY, width: maxX - minX + 1, height: maxY - minY + 1 }
}

/** 把图像裁剪到包围盒，返回新缓冲区。 */
/**
 * 只保留用户指定的矩形区域（手动裁剪回退）。
 *
 * 当自动去背景把背景布条或相邻物体留下时，用户可以框出真正是衣服的区域。
 * `rect` 用归一化坐标 0–1。
 */
export function cropToRect(
  img: Rgba,
  rect: { x: number; y: number; width: number; height: number },
): Rgba {
  const x0 = Math.max(0, Math.round(rect.x * img.width))
  const y0 = Math.max(0, Math.round(rect.y * img.height))
  const x1 = Math.min(img.width, x0 + Math.round(rect.width * img.width))
  const y1 = Math.min(img.height, y0 + Math.round(rect.height * img.height))
  if (x1 <= x0 || y1 <= y0) throw new Error('裁剪区域为空')
  return cropToBounds(img, {
    minX: x0,
    minY: y0,
    maxX: x1 - 1,
    maxY: y1 - 1,
    width: x1 - x0,
    height: y1 - y0,
  })
}

export function cropToBounds(img: Rgba, b: Bounds): Rgba {
  const out = new Uint8ClampedArray(b.width * b.height * 4)
  for (let y = 0; y < b.height; y++) {
    for (let x = 0; x < b.width; x++) {
      const src = ((y + b.minY) * img.width + (x + b.minX)) * 4
      const dst = (y * b.width + x) * 4
      out[dst] = img.data[src]
      out[dst + 1] = img.data[src + 1]
      out[dst + 2] = img.data[src + 2]
      out[dst + 3] = img.data[src + 3]
    }
  }
  return { width: b.width, height: b.height, data: out }
}

/**
 * 估计衣物的关键点（相对坐标 0–1）。
 *
 * 传统做法不依赖模型：从 alpha 轮廓的逐行宽度分布推断
 * 肩线、袖口、腰身与下摆，并区分「上衣 / 下装 / 连衣裙」的结构。
 */
export interface GarmentKeypoints {
  /** 领口中点 */
  neck: [number, number]
  /** 左/右肩点 */
  shoulderL: [number, number]
  shoulderR: [number, number]
  /** 左/右袖口（无袖时为肩外侧） */
  cuffL: [number, number]
  cuffR: [number, number]
  /** 左侧/右侧腰部最窄处 */
  waistL: [number, number]
  waistR: [number, number]
  /** 左下/右下摆 */
  hemL: [number, number]
  hemR: [number, number]
  /** 衣身宽度相对图像宽度的比例，用于判断版型 */
  bodyRatio: number
  /** 是否为长袖 */
  longSleeve: boolean
  /** 额外的中段控制点（可选）：沿衣身纵向补点，减少 TPS 拉直布料走向。 */
  extra?: { src: [number, number]; key: 'upperL' | 'upperR' | 'midL' | 'midR' | 'hemMid' }[]
}

export type GarmentKind = 'top' | 'bottom' | 'dress'

export function estimateGarmentKeypoints(img: Rgba, kind: GarmentKind = 'top'): GarmentKeypoints {
  const { width: w, height: h, data } = img
  // 逐行左右边界与宽度
  const rows: { y: number; left: number; right: number; width: number }[] = []
  for (let y = 0; y < h; y++) {
    let left = -1
    let right = -1
    for (let x = 0; x < w; x++) {
      if (data[(y * w + x) * 4 + 3] > 96) {
        if (left < 0) left = x
        right = x
      }
    }
    if (left >= 0) rows.push({ y, left, right, width: right - left + 1 })
  }
  if (rows.length === 0) throw new Error('衣物区域为空')

  const top = rows[0]
  const widest = Math.max(...rows.map((r) => r.width))
  // 中段宽度（40%–80% 行）比 max 更稳：照片底部的背景条往往比衣身还宽，
  // 用 max 的比例筛会把背景条当成下摆。
  const midWidths = rows
    .slice(Math.floor(rows.length * 0.4), Math.floor(rows.length * 0.8))
    .map((r) => r.width)
    .sort((a, b) => a - b)
  const bodyWidth = midWidths.length ? midWidths[midWidths.length >> 1] : widest
  const bottom =
    [...rows].reverse().find(
      (r) => r.width >= bodyWidth * 0.55 && r.width <= bodyWidth * 1.35,
    ) ?? rows[rows.length - 1]

  if (kind === 'bottom') {
    // 下装：腰头在顶部，裤脚/裙摆在底部。没有袖子，袖口位置用腰头两侧代替。
    const waistRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * 0.06))]
    const hipRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * 0.28))]
    const norm2 = (v: number, d: number) => +(v / d).toFixed(4)
    return {
      neck: [norm2((waistRow.left + waistRow.right) / 2, w), norm2(waistRow.y, h)],
      shoulderL: [norm2(waistRow.left, w), norm2(waistRow.y, h)],
      shoulderR: [norm2(waistRow.right, w), norm2(waistRow.y, h)],
      cuffL: [norm2(hipRow.left, w), norm2(hipRow.y, h)],
      cuffR: [norm2(hipRow.right, w), norm2(hipRow.y, h)],
      waistL: [norm2(waistRow.left, w), norm2(waistRow.y, h)],
      waistR: [norm2(waistRow.right, w), norm2(waistRow.y, h)],
      hemL: [norm2(bottom.left, w), norm2(bottom.y, h)],
      hemR: [norm2(bottom.right, w), norm2(bottom.y, h)],
      bodyRatio: rows[Math.floor(rows.length * 0.3)].width / w,
      longSleeve: false,
      extra: [
        { src: [norm2(hipRow.left, w), norm2(hipRow.y, h)], key: 'midL' },
        { src: [norm2(hipRow.right, w), norm2(hipRow.y, h)], key: 'midR' },
      ],
    }
  }
  if (kind === 'dress') {
    // 连衣裙：肩/领口在顶部，裙摆是下半部最宽处，腰部是胸与裙摆之间最窄处。
    // 之前按固定比例取点，遇到 A 字裙会把「最宽的裙摆」当成腰，导致裙摆被压成竖条。
    const shoulderRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * 0.10))]
    const bustRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * 0.28))]
    // 裙摆：下半部（55% 以下）最宽的那一行
    const lowerHalf = rows.slice(Math.floor(rows.length * 0.55))
    const skirtRow = lowerHalf.reduce((a, b) => (b.width > a.width ? b : a), lowerHalf[0] ?? bottom)
    // 腰：胸线到裙摆之间最窄的一行
    const midRows = rows.filter((r) => r.y > bustRow.y && r.y < skirtRow.y)
    const waistRow = midRows.length
      ? midRows.reduce((a, b) => (b.width < a.width ? b : a), midRows[0])
      : skirtRow
    const norm2 = (v: number, d: number) => +(v / d).toFixed(4)
    return {
      neck: [norm2((shoulderRow.left + shoulderRow.right) / 2, w), norm2(shoulderRow.y, h)],
      shoulderL: [norm2(shoulderRow.left, w), norm2(shoulderRow.y, h)],
      shoulderR: [norm2(shoulderRow.right, w), norm2(shoulderRow.y, h)],
      cuffL: [norm2(bustRow.left, w), norm2(bustRow.y, h)],
      cuffR: [norm2(bustRow.right, w), norm2(bustRow.y, h)],
      waistL: [norm2(waistRow.left, w), norm2(waistRow.y, h)],
      waistR: [norm2(waistRow.right, w), norm2(waistRow.y, h)],
      hemL: [norm2(skirtRow.left, w), norm2(skirtRow.y, h)],
      hemR: [norm2(skirtRow.right, w), norm2(skirtRow.y, h)],
      bodyRatio: bustRow.width / w,
      longSleeve: false,
      extra: [
        { src: [norm2(shoulderRow.left, w), norm2(rows[Math.floor(rows.length * 0.22)].y, h)], key: 'upperL' },
        { src: [norm2(shoulderRow.right, w), norm2(rows[Math.floor(rows.length * 0.22)].y, h)], key: 'upperR' },
        { src: [norm2(waistRow.left, w), norm2(waistRow.y, h)], key: 'midL' },
        { src: [norm2(waistRow.right, w), norm2(waistRow.y, h)], key: 'midR' },
      ],
    }
  }
  const maxWidth = Math.max(...rows.map((r) => r.width))
  const widestRow = rows.find((r) => r.width === maxWidth)!

  // 肩线：衣物顶部往下 8%。T 恤的肩缝就在最上面几行；取更高会把领口
  // 以下的图案压到腰上。
  const shoulderRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * 0.08))]
  // 最宽行通常对应袖子展开处
  const bodyRatio = maxWidth / w

  // 长袖判断：最宽处位于衣物上半部且显著宽于肩部
  const longSleeve = widestRow.y - top.y > rows.length * 0.45 && maxWidth > shoulderRow.width * 1.15

  // 腰部：45%–85% 高度之间最窄的一行。
  // 不设上限会落到照片最底部（背景条上的缝），把腰锚点推到脚边。
  const start = Math.floor(rows.length * 0.45)
  const end = Math.floor(rows.length * 0.85)
  let waistRow = rows[Math.min(start, rows.length - 1)]
  for (let i = start; i <= end && i < rows.length; i++) {
    if (rows[i].width < waistRow.width) waistRow = rows[i]
  }

  const norm = (v: number, d: number) => +(v / d).toFixed(4)
  const midX = (r: { left: number; right: number }) => (r.left + r.right) / 2

  // 袖口：左侧从上到下的中点偏下（长袖）或肩外侧（短袖）
  const cuffRow = rows[Math.min(rows.length - 1, Math.floor(rows.length * (longSleeve ? 0.62 : 0.30)))]
  const shoulderL: [number, number] = [norm(shoulderRow.left, w), norm(shoulderRow.y, h)]
  const shoulderR: [number, number] = [norm(shoulderRow.right, w), norm(shoulderRow.y, h)]

  return {
    neck: [norm(midX(shoulderRow), w), norm(shoulderRow.y + (shoulderRow.width * 0.02), h)],
    shoulderL,
    shoulderR,
    cuffL: [norm(cuffRow.left, w), norm(cuffRow.y, h)],
    cuffR: [norm(cuffRow.right, w), norm(cuffRow.y, h)],
    waistL: [norm(waistRow.left, w), norm(waistRow.y, h)],
    waistR: [norm(waistRow.right, w), norm(waistRow.y, h)],
    hemL: [norm(bottom.left, w), norm(bottom.y, h)],
    hemR: [norm(bottom.right, w), norm(bottom.y, h)],
    bodyRatio,
    longSleeve,
  }
}
