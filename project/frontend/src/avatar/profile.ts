/**
 * 统一的个人形象数据源（AvatarProfile）。
 *
 * ## 背景：为什么需要这个模块
 * 改造前「我的形象」与「虚拟试穿」是两套互不相干的实现：
 * - 我的形象：`pages/ParamAvatarPage.tsx` 自己读写 localStorage，
 *   用 `avatar/v9/avatar_v9_main.glb`（10 个 measure morph）；
 * - 虚拟试穿：`pages/TryOnPage.tsx` 完全没有读形象，用 `outfit/body.glb`
 *   （只有 body_slim / body_full 两个键）。
 * 结果就是：试穿页永远显示默认人体，与用户在「我的形象」里设的参数无关。
 *
 * ## 现在的约定
 * 全站只有 `AvatarParams` 一种形象参数结构（见 `avatar/parametrics.ts`），
 * 存在 localStorage 的**同一个键**下，按 userId 隔离。
 * 两个页面都通过本模块读写，谁也不许再自己拼 key。
 *
 * 试穿用它算 morph 权重（`morphWeights`），「我的形象」用它驱动 3D 视图，
 * 因此两边的身高、三围、肤色、发型必然一致。
 */

import {
  BODY_SHAPES,
  DEFAULT_PARAMS,
  SKIN_TONES,
  morphWeights,
  type AvatarParams,
  type MorphWeights,
} from '../avatar/parametrics'
import type { HairStyle } from '../avatar/modelV9'

/** localStorage 键前缀。按用户隔离，换账号不会读到别人的形象。 */
const STORAGE_PREFIX = 'ai-wardrobe:param-avatar:'

export interface AvatarProfile {
  params: AvatarParams
  /** 这个用户是否已经保存过形象（false 表示仍是默认值） */
  saved: boolean
  /** 保存时间（ISO 字符串），未保存时为 null */
  savedAt: string | null
}

/** 某个用户的存储键。导出供测试与迁移使用。 */
export function profileKey(userId: string): string {
  return `${STORAGE_PREFIX}${userId}`
}

/**
 * 读取形象。没有值的字段用默认值补齐（旧版本可能缺少某些字段）。
 *
 * 注意：**不写回默认值**。用户没保存过就是 `saved: false`，
 * 由页面决定是否提示去设置，避免「打开试穿就把默认体型固化成用户数据」。
 */
export function readAvatarProfile(userId: string): AvatarProfile {
  try {
    const raw = localStorage.getItem(profileKey(userId))
    if (!raw) return { params: DEFAULT_PARAMS, saved: false, savedAt: null }
    const parsed = JSON.parse(raw) as Partial<AvatarParams> & { savedAt?: string }
    const { savedAt, ...rest } = parsed
    return {
      params: { ...DEFAULT_PARAMS, ...rest },
      saved: true,
      savedAt: savedAt ?? null,
    }
  } catch {
    // 隐私模式或数据损坏：退回默认值，但不覆盖磁盘上的内容
    return { params: DEFAULT_PARAMS, saved: false, savedAt: null }
  }
}

/** 保存形象。写入失败（隐私模式/配额满）时返回 false，调用方应提示。 */
export function writeAvatarProfile(userId: string, params: AvatarParams): boolean {
  try {
    const payload = { ...params, savedAt: new Date().toISOString() }
    localStorage.setItem(profileKey(userId), JSON.stringify(payload))
    return true
  } catch {
    return false
  }
}

/** 当前形象 → morph 权重（两页共用同一套计算）。 */
export function profileMorphWeights(params: AvatarParams): MorphWeights {
  return morphWeights(params)
}

/** 形象摘要，供试穿页显示「正在使用谁的形象」。 */
export function profileSummary(params: AvatarParams): {
  heightCm: number
  weightKg: number
  bodyTypeLabel: string
  skinLabel: string
  hairLabel: string
} {
  return {
    heightCm: params.heightCm,
    weightKg: params.weightKg,
    bodyTypeLabel: BODY_SHAPES.find((s) => s.id === params.bodyType)?.label ?? params.bodyType,
    skinLabel: SKIN_TONES.find((t) => t.hex === params.skin)?.label ?? params.skin,
    hairLabel: HAIR_LABEL[params.hair] ?? '默认发型',
  }
}

const HAIR_LABEL: Record<HairStyle, string> = {
  long: '长直发',
  ponytail: '马尾',
  short: '短发',
}

/** 形象是否仍是默认值（用于提示「还没设置个人形象」）。 */
export function isDefaultProfile(params: AvatarParams): boolean {
  return (
    params.heightCm === DEFAULT_PARAMS.heightCm &&
    params.weightKg === DEFAULT_PARAMS.weightKg &&
    params.bodyType === DEFAULT_PARAMS.bodyType &&
    params.skin === DEFAULT_PARAMS.skin
  )
}
