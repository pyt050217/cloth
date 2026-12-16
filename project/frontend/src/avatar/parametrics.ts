/**
 * 参数化人体：MPFB hm08 基础网格 + 命名 morph + 基础衣物材质。
 *
 * 资产来源与许可见 docs/param-avatar.md。三个关键点：
 * - 形态不是整体缩放：肩/胸/腰/臀/身高分别是独立的 morph target，
 *   由 Blender + MPFB 的 measure-* target 烘焙而来。
 * - 衣物与人体同一个网格，按材质槽区分上衣与长裤，所以永远不会穿模，
 *   也天然跟随全部 morph。
 * - 三围通过 calibration.json 的实测增量反推 morph 权重，不是拍脑袋的比例。
 */

import calibration from './calibration.json'
import fitTable from './fitTable.json'
import type { HairStyle } from './modelV9'

/** 基础人体在 Blender 里的实测尺寸（米）。 */
export const BASE = calibration.base as unknown as {
  height: number
  shoulder: number
  bust: number
  waist: number
  hip: number
}

type MorphName = 'shoulder' | 'bust' | 'waist' | 'hip' | 'height'

export interface AvatarParams {
  /** 身高 cm */
  heightCm: number
  /** 体重 kg（用于估算三围） */
  weightKg: number
  /** 肤色 hex */
  skin: string
  /** 身材类型 */
  bodyType: BodyShape
  /** 发型（v9 三种：长直发 / 马尾 / 短发） */
  hair: HairStyle
  /** 三围 cm（可选；填了就优先使用） */
  bustCm: number | null
  waistCm: number | null
  hipCm: number | null
}

export type BodyShape = 'hourglass' | 'pear' | 'apple' | 'rectangle' | 'inverted'

export interface MorphWeights {
  shoulder_inc: number
  shoulder_dec: number
  bust_inc: number
  bust_dec: number
  waist_inc: number
  waist_dec: number
  hip_inc: number
  hip_dec: number
  height_inc: number
  height_dec: number
}

export const DEFAULT_PARAMS: AvatarParams = {
  heightCm: 165,
  weightKg: 55,
  skin: '#c08a63',
  bodyType: 'hourglass',
  hair: 'long',
  bustCm: null,
  waistCm: null,
  hipCm: null,
}

export const SKIN_TONES = [
  { id: 'porcelain', label: '瓷白', hex: '#f0d8c4' },
  { id: 'fair', label: '白皙', hex: '#e6bf9d' },
  { id: 'warm', label: '暖麦', hex: '#c08a63' },
  { id: 'tan', label: '蜜色', hex: '#a06e46' },
  { id: 'deep', label: '深棕', hex: '#6d452c' },
  { id: 'ebony', label: '乌木', hex: '#4a2d1d' },
]

export const BODY_SHAPES: { id: BodyShape; label: string; hint: string }[] = [
  { id: 'hourglass', label: '沙漏型', hint: '肩臀接近，腰明显内收' },
  { id: 'pear', label: '梨型', hint: '臀比肩宽，下半身丰满' },
  { id: 'apple', label: '苹果型', hint: '腰腹较厚，四肢较细' },
  { id: 'rectangle', label: '矩形', hint: '肩腰臀接近，线条平直' },
  { id: 'inverted', label: '倒三角型', hint: '肩宽大于臀' },
]

/** 由身高体重估算三围（%）；仅供未填三围时使用。 */
export function estimateMeasurements(p: AvatarParams): {
  bust: number
  waist: number
  hip: number
} {
  // 基础围度以 165cm / 55kg（BMI 20.2）为基准。
  // 体重影响分两档：腰腹对体重最敏感，胸臀次之，接近真实的人体组成变化。
  const bmi = p.weightKg / Math.pow(p.heightCm / 100, 2)
  const heightScale = p.heightCm / 165
  const shape = SHAPE_PROFILE[p.bodyType]
  // 体重对围度的影响单调递增但增长放缓（平方根式），不会过早撞上限。
  // 低于基准 BMI 时按线性减细，高于时按 sqrt 放缓。
  const bmiDelta = bmi - 20.2
  const grow = (k: number) =>
    bmiDelta >= 0 ? k * Math.sqrt(bmiDelta) * 0.62 : k * bmiDelta
  const waistScale = 1 + grow(0.052)
  const upperScale = 1 + grow(0.034)
  const hipScale = 1 + grow(0.040)
  // 估算值必须有物理上限：人体 morph 的定义域有限，超出会明显失真。
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
  return {
    // 基准与 v9 资产的实际基底对齐（Base 胸 79.62 / 腰 60.51 / 臀 82.15 cm，
    // 由 calibrate_from_glb.py 从最终 GLB 实测得出），
    // 这样默认参数落在可达范围内，不会一开始就报误差。
    bust: clamp(BASE.bust * 100 * upperScale * shape.bust * heightScale, 62, 135),
    waist: clamp(BASE.waist * 100 * waistScale * shape.waist * heightScale, 48, 125),
    hip: clamp(BASE.hip * 100 * hipScale * shape.hip * heightScale, 68, 145),
  }
}

/** 不同身材类型对三围的相对影响（以标准体型为 1）。 */
const SHAPE_PROFILE: Record<BodyShape, { bust: number; waist: number; hip: number; shoulder: number }> = {
  // 差值要足够大，五种类型才看得出不同的几何形态，但不能大到把目标推出可达范围。
  // 2026-12-16 修正：hourglass 原 waist=0.88 叠加 BMI 修正后把默认目标腰压到 53.3cm
  // （基准 60.5，可达下限 51.0），几乎顶到边界，导致 UI 一直显示 +8.5cm 误差。
  // 改为 0.93，沙漏型仍有明显收腰，同时留出余量。
  hourglass: { bust: 1.04, waist: 0.93, hip: 1.05, shoulder: 1.0 },
  pear: { bust: 0.95, waist: 1.02, hip: 1.14, shoulder: 0.94 },
  apple: { bust: 1.05, waist: 1.18, hip: 0.98, shoulder: 1.02 },
  rectangle: { bust: 1.0, waist: 1.06, hip: 1.0, shoulder: 1.0 },
  inverted: { bust: 1.06, waist: 0.97, hip: 0.93, shoulder: 1.14 },
}

interface MorphCalibration {
  measure: MorphName
  inc_delta: number
  dec_delta: number
}

/**
 * 把目标三围换算成 morph 权重。
 *
 * 每个 morph 的 inc/dec 端都有实测增量（米）。目标差值用 inc 或 dec 那一边
 * 的比例来求权重，权重上限 1（单侧最多到实测端点），避免超出 morph 定义域。
 */
function weightsFor(name: MorphName, targetM: number, calibrationBase: number): [number, number] {
  const cal = (calibration.morphs as Record<string, MorphCalibration>)[name]
  if (!cal) return [0, 0]
  const diff = targetM - calibrationBase
  if (Math.abs(diff) < 1e-5) return [0, 0]
  if (diff > 0) {
    return [Math.min(1, diff / cal.inc_delta), 0]
  }
  return [0, Math.min(1, diff / cal.dec_delta)]
}

/**
 * 当前参数 → 每个 morph 的权重（三个三围可单独生效）。
 *
 * ⚠️ 权重不是直接按「目标差值 / 端点增量」算出来的，而是**迭代校准**过的。
 * Blender 实测（2026-12-16，见 verify_combo.py）证明多个 morph 非线性叠加：
 *   全部 inc=1.0 时，线性预测与实测相差 32.47cm。
 *   原因是身高 morph 会整体缩放，围度截面高度随之移动。
 * 这里先用线性初值，再用标定的「实测 → 尺寸」关系迭代几次，
 * 让 morphWeights 给出的权重真正能达到目标尺寸。
 */
export function morphWeights(p: AvatarParams): MorphWeights {
  const est = estimateMeasurements(p)
  const bustCm = p.bustCm ?? est.bust
  const waistCm = p.waistCm ?? est.waist
  const hipCm = p.hipCm ?? est.hip

  // 身高直接按比例驱动（morph 端点是 ±0.72m / -0.36m）
  const heightScale = p.heightCm / (BASE.height * 100)
  const heightDelta = (heightScale - 1) * BASE.height
  const [height_inc, height_dec] = weightsFor('height', BASE.height + heightDelta, BASE.height)

  // 肩宽跟随身材类型（倒三角更宽、梨型更窄）
  const shoulderTarget = BASE.shoulder * SHAPE_PROFILE[p.bodyType].shoulder
  const [shoulder_inc, shoulder_dec] = weightsFor('shoulder', shoulderTarget, BASE.shoulder)

  // 在实测查表里搜索最接近目标的权重组合。
  //
  // 为什么不像旧版那样「目标差值 / 端点增量 + 迭代」：
  // Blender 实测证明 morph 非线性叠加（全部 inc=1.0 时线性误差 32.47cm），
  // 而按端点增量迭代会因雅可比不准而收敛到 2~10cm 的残差。
  // 查表每一行都是真实几何测量值，直接在行上找最接近目标的组合最可靠。
  const best = searchBestWeights(bustCm, waistCm, hipCm)
  const bi = best.bust_inc, bd = best.bust_dec
  const wi = best.waist_inc, wd = best.waist_dec
  const hi = best.hip_inc, hd = best.hip_dec

  return {
    shoulder_inc,
    shoulder_dec,
    bust_inc: bi,
    bust_dec: bd,
    waist_inc: wi,
    waist_dec: wd,
    hip_inc: hi,
    hip_dec: hd,
    height_inc,
    height_dec,
  }
}

/**
 * 在查表 + 局部细化中搜索最接近目标围度的权重组合。
 *
 * 步骤：
 *   1. 先线性给初值（作为细化起点）。
 *   2. 在初值附近以 0.1 步长做坐标下降，损失 = 三围加权平方误差。
 *   3. 每步用查表插值评估，避免在错误的线性模型上优化。
 *
 * 损失里对腰围给略高的权重，因为腰围对体重变化最敏感、用户最容易察觉误差。
 */
function searchBestWeights(bustCm: number, waistCm: number, hipCm: number): {
  bust_inc: number; bust_dec: number
  waist_inc: number; waist_dec: number
  hip_inc: number; hip_dec: number
} {
  const tb = bustCm / 100, tw = waistCm / 100, th = hipCm / 100
  type Pair = [number, number]
  const loss = (b: Pair, wa: Pair, h: Pair): number => {
    const got = lookupRaw(b[0], b[1], wa[0], wa[1], h[0], h[1], 0)
    if (!got) return Infinity
    const db = got.bust - tb
    const dw = got.waist - tw
    const dh = got.hip - th
    return db * db + dw * dw * 1.2 + dh * dh
  }

  const cal = calibration.morphs as unknown as Record<
    string, { inc_delta: number; dec_delta: number }
  >
  const lin = (target: number, base: number, name: string): [number, number] => {
    const diff = target - base
    if (Math.abs(diff) < 1e-6) return [0, 0]
    if (diff > 0) return [Math.min(1, diff / cal[name].inc_delta), 0]
    return [0, Math.min(1, diff / -cal[name].dec_delta)]
  }

  let b = lin(tb, TABLE.base.bust, 'bust')
  let wa = lin(tw, TABLE.base.waist, 'waist')
  let h = lin(th, TABLE.base.hip, 'hip')
  let bestLoss = loss(b, wa, h)

  for (let round = 0; round < 4; round++) {
    const step = 0.25 / Math.pow(2, round)
    let improved = false
    for (const [slot, setter] of [
      ['b', (v: Pair) => (b = v)],
      ['w', (v: Pair) => (wa = v)],
      ['h', (v: Pair) => (h = v)],
    ] as [string, (v: Pair) => void][]) {
      // 当前值的两个方向各试一步
      const cur = slot === 'b' ? b : slot === 'w' ? wa : h
      // inc / dec 互斥：只在当前方向上移动，或跨到另一侧
      for (const cand of [
        [Math.min(1, cur[0] + step), Math.max(0, cur[1] - step)] as Pair,
        [Math.max(0, cur[0] - step), Math.min(1, cur[1] + step)] as Pair,
      ]) {
        const nb = slot === 'b' ? cand : b
        const nw = slot === 'w' ? cand : wa
        const nh = slot === 'h' ? cand : h
        const l = loss(nb, nw, nh)
        if (l < bestLoss - 1e-9) {
          bestLoss = l
          setter(cand)
          improved = true
        }
      }
    }
    if (!improved && round > 0) break
  }

  return { bust_inc: b[0], bust_dec: b[1], waist_inc: wa[0], waist_dec: wa[1],
           hip_inc: h[0], hip_dec: h[1] }
}

/**
 * 权重 → 实测尺寸（米）。
 *
 * 用 Blender 实测的查表（fitTable.json，373 行）做最近邻 + 距离加权插值，
 * **不是**线性外推。
 *
 * 为什么不能用线性：Blender 实测（verify_combo.py）证明多个 morph 非线性叠加，
 *   全部 inc=1.0 时线性预测与实测相差 32.47cm。
 * 查表的每一行都是「给定权重组合 → 真实几何测量值」，
 * 因此能覆盖身高改变导致的截面高度漂移等非线性效应。
 */
type FitRow = [number, number, number, number, number, number, number,
               number | null, number | null, number | null, number | null]

interface FitTable {
  levels: number[]
  base: { bust: number; waist: number; hip: number; height: number }
  rows: FitRow[]
}

const TABLE = fitTable as unknown as FitTable

/** 在查表里找与目标权重最近的若干行，按距离加权。 */
function lookupRaw(
  bi: number, bd: number, wi: number, wd: number, hi: number, hd: number, hh: number,
): { bust: number; waist: number; hip: number; height: number } | null {
  const scored: { d: number; row: FitRow }[] = []
  for (const row of TABLE.rows) {
    const d =
      Math.abs(row[0] - bi) + Math.abs(row[1] - bd) +
      Math.abs(row[2] - wi) + Math.abs(row[3] - wd) +
      Math.abs(row[4] - hi) + Math.abs(row[5] - hd) +
      Math.abs(row[6] - hh)
    scored.push({ d, row })
  }
  scored.sort((a, b) => a.d - b.d)
  // 精确命中（距离 0）直接用
  if (scored[0].d < 1e-9) {
    const r = scored[0].row
    return {
      bust: r[7] ?? TABLE.base.bust,
      waist: r[8] ?? TABLE.base.waist,
      hip: r[9] ?? TABLE.base.hip,
      height: r[10] ?? TABLE.base.height,
    }
  }
  // 否则取最近 8 行做距离加权（距离越小权重越大）
  const near = scored.slice(0, 8)
  let wsum = 0, bs = 0, ws = 0, hs = 0, Hs = 0
  for (const { d, row } of near) {
    const w = 1 / (d + 1e-6)
    const b = row[7] ?? TABLE.base.bust
    const wa = row[8] ?? TABLE.base.waist
    const h = row[9] ?? TABLE.base.hip
    const H = row[10] ?? TABLE.base.height
    bs += b * w; ws += wa * w; hs += h * w; Hs += H * w; wsum += w
  }
  return { bust: bs / wsum, waist: ws / wsum, hip: hs / wsum, height: Hs / wsum }
}

export function measureFromWeights(w: MorphWeights): {
  height: number
  shoulder: number
  bust: number
  waist: number
  hip: number
} {
  const got = lookupRaw(
    w.bust_inc, w.bust_dec, w.waist_inc, w.waist_dec,
    w.hip_inc, w.hip_dec, w.height_inc,
  )
  if (got) {
    const cal = calibration as unknown as { base: Record<string, number> }
    return {
      height: got.height,
      shoulder:
        cal.base.shoulder +
        (w.shoulder_inc ?? 0) * calibration.morphs.shoulder.inc_delta +
        (w.shoulder_dec ?? 0) * calibration.morphs.shoulder.dec_delta,
      bust: got.bust,
      waist: got.waist,
      hip: got.hip,
    }
  }
  // 查表失败时才回落到线性（正常不会走到这里）
  const cal = calibration as unknown as {
    base: Record<string, number>
    morphs: Record<string, { inc_delta: number; dec_delta: number }>
  }
  const apply = (name: 'height' | 'shoulder' | 'bust' | 'waist' | 'hip') =>
    cal.base[name] +
    (w[`${name}_inc` as keyof MorphWeights] ?? 0) * cal.morphs[name].inc_delta +
    (w[`${name}_dec` as keyof MorphWeights] ?? 0) * cal.morphs[name].dec_delta
  const height = apply('height')
  const ratio = height / cal.base.height
  const girthScale = 1 + 0.35 * (ratio - 1)
  return {
    height,
    shoulder: apply('shoulder') * (1 + 0.05 * (ratio - 1)),
    bust: apply('bust') * girthScale,
    waist: apply('waist') * girthScale,
    hip: apply('hip') * girthScale,
  }
}

/** 当前参数对应的实测/估算尺寸（cm），用于界面回显与误差提示。 */
export function resolvedMeasurements(p: AvatarParams): {
  bust: number
  waist: number
  hip: number
  estimated: boolean
} {
  const est = estimateMeasurements(p)
  const estimated = p.bustCm == null || p.waistCm == null || p.hipCm == null
  return {
    bust: p.bustCm ?? est.bust,
    waist: p.waistCm ?? est.waist,
    hip: p.hipCm ?? est.hip,
    estimated,
  }
}

export function actualMeasurements(w: MorphWeights): {
  height: number
  shoulder: number
  bust: number
  waist: number
  hip: number
} {
  return measureFromWeights(w)
}

/** 可达范围（米），由每个 morph 的两端决定。 */
export function reachableRange(name: 'bust' | 'waist' | 'hip' | 'height'): [number, number] {
  const c = calibration as unknown as {
    base: Record<string, number>
    morphs: Record<string, { inc_delta: number; dec_delta: number }>
  }
  const m = c.morphs[name]
  return [c.base[name] + m.dec_delta, c.base[name] + m.inc_delta]
}

export interface FitReport {
  /** 用户目标（cm） */
  target: { bust: number; waist: number; hip: number }
  /** 模型实际达到的（cm） */
  actual: { bust: number; waist: number; hip: number }
  /** 每个指标的误差（cm，actual - target）。 */
  error: { bust: number; waist: number; hip: number }
  /** 是否有任一指标超出可达范围 */
  clamped: boolean
}

/** 计算目标与实际之间的拟合误差；超出范围时如实报告。 */
export function fitReport(p: AvatarParams): FitReport {
  const w = morphWeights(p)
  const actualM = actualMeasurements(w)
  const est = resolvedMeasurements(p)
  const target = { bust: est.bust, waist: est.waist, hip: est.hip }
  const actual = {
    bust: actualM.bust * 100,
    waist: actualM.waist * 100,
    hip: actualM.hip * 100,
  }
  const error = {
    bust: actual.bust - target.bust,
    waist: actual.waist - target.waist,
    hip: actual.hip - target.hip,
  }
  const inRange = (v: number, name: 'bust' | 'waist' | 'hip') => {
    const [lo, hi] = reachableRange(name)
    return v >= lo * 100 - 0.01 && v <= hi * 100 + 0.01
  }
  return {
    target,
    actual,
    error,
    clamped:
      !inRange(target.bust, 'bust') ||
      !inRange(target.waist, 'waist') ||
      !inRange(target.hip, 'hip'),
  }
}
