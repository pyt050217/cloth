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
    // 基准与资产实际基底对齐（Base 胸 90.4 / 腰 62.4 / 臀 79.5 cm），
    // 这样默认参数落在可达范围内，不会一开始就报误差。
    bust: clamp(88 * upperScale * shape.bust * heightScale, 62, 135),
    waist: clamp(62 * waistScale * shape.waist * heightScale, 48, 125),
    hip: clamp(80 * hipScale * shape.hip * heightScale, 68, 145),
  }
}

/** 不同身材类型对三围的相对影响（以标准体型为 1）。 */
const SHAPE_PROFILE: Record<BodyShape, { bust: number; waist: number; hip: number; shoulder: number }> = {
  // 差值要足够大，五种类型才看得出不同的几何形态。
  hourglass: { bust: 1.04, waist: 0.88, hip: 1.05, shoulder: 1.0 },
  pear: { bust: 0.95, waist: 1.0, hip: 1.16, shoulder: 0.94 },
  apple: { bust: 1.05, waist: 1.24, hip: 0.98, shoulder: 1.02 },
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

/** 当前参数 → 每个 morph 的权重（三个三围可单独生效）。 */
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

  const [bust_inc, bust_dec] = weightsFor('bust', bustCm / 100, BASE.bust)
  const [waist_inc, waist_dec] = weightsFor('waist', waistCm / 100, BASE.waist)
  const [hip_inc, hip_dec] = weightsFor('hip', hipCm / 100, BASE.hip)

  return {
    shoulder_inc,
    shoulder_dec,
    bust_inc,
    bust_dec,
    waist_inc,
    waist_dec,
    hip_inc,
    hip_dec,
    height_inc,
    height_dec,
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


/** 每个 morph 在给定权重下的实际尺寸（米）。 */
export function actualMeasurements(w: MorphWeights): {
  height: number
  shoulder: number
  bust: number
  waist: number
  hip: number
} {
  const c = calibration as unknown as {
    base: Record<string, number>
    morphs: Record<string, { inc_delta: number; dec_delta: number }>
  }
  const apply = (name: string) =>
    c.base[name] + (w[`${name}_inc` as keyof MorphWeights] ?? 0) * c.morphs[name].inc_delta +
    (w[`${name}_dec` as keyof MorphWeights] ?? 0) * c.morphs[name].dec_delta
  return {
    height: apply('height'),
    shoulder: apply('shoulder'),
    bust: apply('bust'),
    waist: apply('waist'),
    hip: apply('hip'),
  }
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
