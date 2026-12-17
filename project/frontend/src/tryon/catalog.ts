/**
 * 服装模板目录与加载。
 *
 * ## 资产来源
 * 全部为 Blender + MPFB 离线生成，服装取自 MakeHuman 社区 **CC0** 资产包：
 * - 短袖 T：`toigo_basic_tucked_t-shirt`（shirts01）
 * - 长袖：`toigo_fisherman_sweater`（shirts01）
 * - 直筒长裤：`toigo_wool_pants`（pants01）
 * - 短裤：`cortu_jeans_shorts`（pants01）
 * - 短裙：`toigo_tiered_mini_skirt`（skirts01）
 * - 长裙：`toigo_long_full_skirt`（skirts01）
 * - 连衣裙：`toigo_shift_dress`（dress01）
 *
 * ## 每件 GLB 内含的 morph
 * | 名称 | 含义 |
 * |---|---|
 * | `fit_tight` / `fit_loose` | 版型：沿法线内收 / 外扩 |
 * | `body_slim` / `body_full` | 体型：MPFB 体重 0.15 / 0.9 下重新拟合的服装 |
 *
 * 人体与服装都在同一坐标系（Y 向上、米制、原点在脚底），
 * 且每件的顶点顺序固定，因此可以安全插值。
 */

import * as THREE from 'three'
import type { Category, Fit } from './spec'

export type TemplateId =
  | 'top_short'
  | 'top_long'
  | 'pants'
  | 'shorts'
  | 'skirt_short'
  | 'skirt_long'

export interface TemplateInfo {
  id: TemplateId
  label: string
  category: Category
  /** 支持的版型；空数组表示不区分（如短裙只做常规） */
  fits: Fit[]
  /** 是否支持体型 morph */
  bodyMorph: boolean
  url: string
}

const BASE = '/avatar/unified'

/**
 * 共用人体：携带与「我的形象」完全相同的 10 个 measure morph
 * （shoulder / bust / waist / hip / height 各 inc/dec）。
 * 由 `tools/make_unified_avatar.py` 生成。
 */
export const BODY_URL = `${BASE}/body.glb`

/** 全部已上线模板。缺失的类别一律「暂不支持」，绝不拿别的顶替。 */
export const TEMPLATES: Record<TemplateId, TemplateInfo> = {
  top_short: {
    id: 'top_short',
    label: '短袖 T 恤',
    category: 'top',
    fits: ['tight', 'regular', 'loose'],
    bodyMorph: true,
    url: `${BASE}/top_short.glb`,
  },
  top_long: {
    id: 'top_long',
    label: '长袖上衣',
    category: 'top',
    fits: ['tight', 'regular', 'loose'],
    bodyMorph: true,
    url: `${BASE}/top_long.glb`,
  },
  pants: {
    id: 'pants',
    label: '直筒长裤',
    category: 'bottom',
    fits: ['tight', 'regular', 'loose'],
    bodyMorph: true,
    url: `${BASE}/pants.glb`,
  },
  shorts: {
    id: 'shorts',
    label: '短裤',
    category: 'bottom',
    fits: ['tight', 'regular', 'loose'],
    bodyMorph: true,
    url: `${BASE}/shorts.glb`,
  },
  skirt_short: {
    id: 'skirt_short',
    label: '短裙 A',
    category: 'bottom',
    fits: ['regular'],
    bodyMorph: true,
    url: `${BASE}/skirt_short.glb`,
  },
  /**
   * 第二件裙装实测也是短裙（z 0.65–0.92 m，到膝上），不是长裙。
   *
   * 不能把短裙标成「长裙」——那是欺骗。因此按实际版型命名为「短裙 B」，
   * 而 `templateFor` 里对 length==='long' 的请求返回 null，界面提示暂不支持。
   */
  skirt_long: {
    id: 'skirt_long',
    label: '短裙 B',
    category: 'bottom',
    fits: ['regular'],
    bodyMorph: true,
    url: `${BASE}/skirt_long.glb`,
  },
}

/**
 * 从服装规格解析出模板。
 *
 * 规则完全按用户可见的属性判定，不做模糊推断：
 * - 连衣裙 → dress
 * - 上衣 + 长袖 → top_long，否则 top_short
 * - 下装：半身裙按长度分短裙/长裙；短裤 → shorts；其余 → pants
 * 返回 null 表示该类别暂无对应资产（界面应提示「暂不支持」）。
 */
export function templateFor(spec: {
  category: Category
  sleeve?: string
  bottomKind?: string
  length?: string
}): TemplateInfo | null {
  /**
   * 连衣裙暂无可用的 CC0 资产。
   *
   * 实测 20 个候选（skirts01 全部 + dress01 全部）：只有 frankyaye 的两件短裙
   * 坐标正常，其余 toigo_* / dress01 全系列的 mhclo 绑定数据对不上当前 MPFB
   * 基础网格，拟合后包围盒是 ±3~7 米（正常应 ±0.3 米）。
   * 与其拿半身裙冒充连衣裙，不如如实返回 null，由界面提示暂不支持。
   */
  if (spec.category === 'dress') return null
  if (spec.category === 'top') {
    return spec.sleeve === 'long' ? TEMPLATES.top_long : TEMPLATES.top_short
  }
  if (spec.category === 'bottom') {
    if (spec.bottomKind === 'skirt') {
      // 非长款：两件短裙按版型区分（A 为直筒、B 为更短的一件）
      if (spec.length === 'long') return null
      return TEMPLATES.skirt_short
    }
    if (spec.bottomKind === 'shorts') return TEMPLATES.shorts
    return TEMPLATES.pants
  }
  return null
}

/** 体型档位：保留给「快速切换」用，实际计算仍走 morphWeights。 */
export type BodyShift = 'slim' | 'regular' | 'full'

/**
 * 设置服装的 morph 权重。
 *
 * 版型（fit_regular / fit_loose）与身材（10 个 measure 键）是两套独立维度：
 * 前者改布料松量，后者跟随用户形象。两者可以同时生效。
 *
 * @param fit 紧身 / 常规 / 宽松
 * @param body 10 个 measure morph 的权重（来自 avatar/profile 的 morphWeights）
 */
export function applyMorphs(
  mesh: THREE.Mesh,
  fit: Fit,
  body: Record<string, number>,
): void {
  const dict = mesh.morphTargetDictionary
  const infl = mesh.morphTargetInfluences
  if (!dict || !infl) return
  const set = (name: string, value: number) => {
    const index = dict[name]
    if (index !== undefined) infl[index] = value
  }
  // 先全部清零，避免上一件服装的残留
  for (let i = 0; i < infl.length; i += 1) infl[i] = 0
  /**
   * 版型映射。
   *
   * 「紧身」= 基准网格（CC0 服装本身已贴身），不设任何 fit morph；
   * 「常规」= fit_regular（略外推 1.2 cm）；
   * 「宽松」= fit_loose（外推 3 cm）。
   *
   * 早期把「紧身」做成沿法线内推 1 cm，结果整件衣服穿进皮肤、
   * 只剩零散碎片（2026-12-17 实测）。内推在这里没有任何意义：
   * 拟合阶段衣服已经贴着皮肤了。
   */
  if (fit === 'regular') set('fit_regular', 1)
  else if (fit === 'loose') set('fit_loose', 1)
  // 身材：与人体用同一份权重，因此服装必然跟随人体
  for (const [name, value] of Object.entries(body)) set(name, value)
}

/**
 * 判断网格角色。
 *
 * 导出时人体名为 `base.001`，服装用原始资产名（`t_shirt_basic_tucked` 等）。
 * 不能只看名字：改用自己的材质名更稳。
 */
export function roleOf(mesh: THREE.Mesh): 'body' | 'garment' | 'unknown' {
  const names = (Array.isArray(mesh.material) ? mesh.material : [mesh.material])
    .map((m) => (m?.name || '').toLowerCase())
    .join(' ')
  if (/bodyskin|body/.test(names)) return 'body'
  if (/shirt|sweater|pants|shorts|skirt|dress|_mat/.test(names)) return 'garment'
  const own = (mesh.name || '').toLowerCase()
  if (/base|body|human/.test(own)) return 'body'
  return 'unknown'
}

/** 统一材质表现：棉质哑光，不使用任何贴图。 */
export function tuneMesh(mesh: THREE.Mesh, role: 'body' | 'garment' | 'unknown'): void {
  mesh.castShadow = true
  mesh.receiveShadow = true
  mesh.frustumCulled = false
  const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
  for (const material of materials) {
    const std = material as THREE.MeshStandardMaterial
    if (!std) continue
    std.side = THREE.FrontSide
    std.metalness = 0
    std.roughness = role === 'garment' ? 0.9 : 0.62
    std.needsUpdate = true
  }
}
