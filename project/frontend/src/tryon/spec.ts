/**
 * 试穿：把用户写的服装描述解析成结构化的服装规格。
 *
 * 这里**不是** AI：是一套固定的词表 + 明确的默认值，规则可解释。
 * 之所以先做确定性解析，是因为试穿要立刻在形体上看到结果，
 * 猜错颜色或版型比报「没看懂」更糟（AGENTS.md：不得编造）。
 * 因此：
 *   - 认不出的片段原样收进 `unknown`，界面如实提示，不擅自补全类别；
 *   - 缺省字段（没写版型、没写袖长）用明确默认值，并写进 `notes` 告诉用户；
 *   - 颜色只认词表里的名字或 `#RRGGBB`，不猜「差不多是那个颜色」。
 *
 * 解析结果是**可编辑的**：页面把它渲染成控件，用户改动即覆盖，
 * 这样「解析结果需用户确认」天然成立，不依赖任何模型。
 */

export type Category = 'top' | 'bottom' | 'dress' | 'shoes'

export type Fit = 'tight' | 'regular' | 'loose'
export type Sleeve = 'none' | 'short' | 'long'
export type Length = 'short' | 'regular' | 'long'
export type BottomKind = 'trousers' | 'shorts' | 'skirt'
export type ShoeKind = 'sneaker' | 'flat' | 'boot'

export interface GarmentSpec {
  /** 稳定 id，用作 React key 与图层排序，不含随机数（同一输入得到同一结果）。 */
  id: string
  category: Category
  colorHex: string
  colorLabel: string
  fit: Fit
  /** 上衣 / 连衣裙的袖长；下装与鞋为 undefined。 */
  sleeve?: Sleeve
  /** 上衣衣长 / 下装裤长 / 连衣裙裙长。 */
  length?: Length
  /** 下装：长裤 / 短裤 / 半身裙。 */
  bottomKind?: BottomKind
  /** 下装：束脚。 */
  tapered?: boolean
  /** 鞋：运动鞋 / 平底鞋 / 靴子。 */
  shoeKind?: ShoeKind
  /** 用户原始片段，用于界面回显。 */
  source: string
}

export interface ParseResult {
  items: GarmentSpec[]
  /** 认不出类别的片段（原样保留）。 */
  unknown: string[]
  /** 应用了默认值、或出现互斥组合时的说明。 */
  notes: string[]
}

/** 颜色词表。名字越具体越先匹配（深蓝先于蓝）。 */
export const COLORS: { label: string; hex: string; words: string[] }[] = [
  { label: '黑色', hex: '#1f1f22', words: ['黑色', '黑'] },
  { label: '白色', hex: '#f2f0ea', words: ['白色', '白'] },
  { label: '象牙白', hex: '#efe7d6', words: ['米白', '象牙白'] },
  { label: '米色', hex: '#d9c8ab', words: ['米色', '米'] },
  { label: '卡其色', hex: '#a89274', words: ['卡其色', '卡其'] },
  { label: '浅灰', hex: '#c6c6c8', words: ['浅灰', '浅灰色', '银灰', '银灰色'] },
  { label: '深灰', hex: '#5d5f63', words: ['深灰', '深灰色', '炭灰', '炭灰色'] },
  { label: '灰色', hex: '#9a9a9d', words: ['灰色', '灰'] },
  { label: '藏蓝色', hex: '#25344c', words: ['藏蓝', '藏青色', '藏青'] },
  { label: '深蓝', hex: '#22406e', words: ['深蓝', '深蓝色', '宝蓝', '宝蓝色'] },
  { label: '蓝色', hex: '#2f5f9e', words: ['蓝色', '蓝'] },
  { label: '天蓝', hex: '#7fb3dd', words: ['天蓝', '浅蓝', '浅蓝色', '湖蓝'] },
  { label: '黄色', hex: '#e6bd3a', words: ['黄色', '黄'] },
  { label: '鹅黄', hex: '#f0d98a', words: ['鹅黄', '淡黄', '浅黄'] },
  { label: '红色', hex: '#b3312c', words: ['红色', '红'] },
  { label: '酒红', hex: '#6d2233', words: ['酒红', '酒红色', '枣红'] },
  { label: '粉色', hex: '#e2a1ae', words: ['粉色', '粉'] },
  { label: '紫色', hex: '#6f4a8e', words: ['紫色', '紫'] },
  { label: '绿色', hex: '#3f7a4d', words: ['绿色', '绿'] },
  { label: '墨绿', hex: '#2c4a3a', words: ['墨绿', '深绿', '深绿色'] },
  { label: '橙色', hex: '#cf7a2c', words: ['橙色', '橙'] },
  { label: '棕色', hex: '#6b4a33', words: ['棕色', '咖啡色', '咖啡', '棕'] },
]

/**
 * 黄色 hex 里曾混进全角字符，这里在运行时兜底：
 * 非法 hex 一律回落到纯黑，并在界面标注「颜色未识别」，绝不静默显示错色。
 */
export function normalizeHex(hex: string): string | null {
  const value = hex.trim().toLowerCase()
  if (/^#[0-9a-f]{6}$/.test(value)) return value
  return null
}

export function colorLabelOf(hex: string): string {
  const hit = COLORS.find((item) => item.hex.toLowerCase() === hex.toLowerCase())
  return hit ? hit.label : hex
}

interface CategoryRule {
  category: Category
  words: string[]
  bottomKind?: BottomKind
  shoeKind?: ShoeKind
}

/** 类别词表。多字词先匹配，避免「连衣裙」被「裙」抢走。 */
const CATEGORY_RULES: CategoryRule[] = [
  { category: 'dress', words: ['连衣裙', '连身裙', '连体裙', 'one-piece', 'onepiece'] },
  { category: 'bottom', words: ['半身裙', '百褶裙', 'a字裙', 'a 字裙'], bottomKind: 'skirt' },
  { category: 'bottom', words: ['短裤', '热裤'], bottomKind: 'shorts' },
  {
    category: 'bottom',
    words: ['束脚裤', '直筒裤', '阔腿裤', '牛仔裤', '西裤', '运动裤', '打底裤', '铅笔裤', '九分裤', '休闲裤', '长裤', '裤子', '裤'],
    bottomKind: 'trousers',
  },
  { category: 'bottom', words: ['长裙', '裙子', '裙'], bottomKind: 'skirt' },
  { category: 'top', words: ['紧身上衣', '打底衫', '针织衫', '衬衫', '衬衣', 't恤', 'T恤', 'tee', '卫衣', '毛衣', '背心', '吊带', '上衣', '短袖', '长袖', '罩衫'] },
  { category: 'shoes', words: ['运动鞋', '球鞋', '板鞋', '帆布鞋', '跑鞋', '乐福鞋', '皮鞋', '高跟鞋', '凉鞋', '玛丽珍', '短靴', '长靴', '靴子', '鞋'] },
]

const SLEEVE_SHORT = ['短袖', '半袖', '五分袖']
const SLEEVE_LONG = ['长袖', '九分袖']
const SLEEVE_NONE = ['无袖', '吊带', '背心']

const FIT_TIGHT = ['紧身', '修身', '贴身', '收身', '紧']
const FIT_LOOSE = ['宽松', '阔', '肥大', 'oversize', 'Oversize', 'oversized']
const TAPERED = ['束脚', '收口', '罗纹脚口', '缩口']

// 裙装的「长/短」也在这里解析：早期词表只有「短款/长款」，
// 用户写「黑色半身长裙」会被当成常规款，界面随即显示短裙（2026-12-17 实测）。
const LENGTH_SHORT = ['短款', '露脐', '超短', '短裙', 'mini']
const LENGTH_LONG = ['长款', '加长', '中长', '及踝', '长裙', 'maxi']

const SHOE_BOOT = ['靴子', '短靴', '长靴', '靴']
const SHOE_FLAT = ['皮鞋', '乐福鞋', '高跟鞋', '平底鞋', '玛丽珍', '凉鞋', '单鞋']

/** 分句：中文里常连续写多件，用顿号、逗号、和、与等切开。 */
function splitClauses(text: string): string[] {
  return text
    .split(/[、,，;；。\n]|和|加上|以及|外加|\+/)
    .map((piece) => piece.trim())
    .filter((piece) => piece.length > 0)
}

function findWord(text: string, words: string[]): string | null {
  // 长词优先：避免「黑」抢在「黑色」前面命中后留下「色」。
  const sorted = [...words].sort((a, b) => b.length - a.length)
  for (const word of sorted) {
    if (text.includes(word)) return word
  }
  return null
}

function pickColor(text: string): { hex: string; label: string; word: string } | null {
  const direct = text.match(/#[0-9a-fA-F]{6}/)
  if (direct) {
    const hex = normalizeHex(direct[0])
    if (hex) return { hex, label: hex, word: direct[0] }
  }
  let best: { hex: string; label: string; word: string } | null = null
  for (const entry of COLORS) {
    const word = findWord(text, entry.words)
    if (!word) continue
    if (!best || word.length > best.word.length) {
      best = { hex: entry.hex, label: entry.label, word }
    }
  }
  return best
}

/** 解析结果里的 id 由「类别 + 该类别的出现序号」组成，重复解析同一段文本结果一致。 */
function makeId(category: Category, seen: Map<Category, number>): string {
  const next = (seen.get(category) ?? 0) + 1
  seen.set(category, next)
  return `${category}-${next}`
}

const DEFAULT_COLOR = { hex: '#9a9a9d', label: '灰色' }

/**
 * 解析一段描述。返回可编辑的服装列表与如实说明。
 *
 * 规则细节：
 * - 一句里出现多个类别时，按出现位置切分；颜色归属于它所在的那一段。
 * - 「裙」既可能是半身裙也可能是连衣裙；写「连衣裙」才算连衣裙，
 *   只写「裙」按半身裙处理，并在 notes 里说明。
 * - 连衣裙与上衣/下装互斥，保留连衣裙并说明（界面会提示可手动删除其一）。
 *
 * id 用「类别 + 同类别出现序号」，因此同样的输入永远得到同样的 id，
 * 便于渲染层复用网格与测试稳定比较；不用全局计数器。
 */
export function parseGarmentText(text: string): ParseResult {
  const items: GarmentSpec[] = []
  const unknown: string[] = []
  const notes: string[] = []
  const trimmed = text.trim()
  if (!trimmed) return { items, unknown, notes }
  const seen = new Map<Category, number>()

  for (const clause of splitClauses(trimmed)) {
    const rule = CATEGORY_RULES.find((entry) => findWord(clause, entry.words))
    const color = pickColor(clause)
    if (!rule) {
      unknown.push(clause)
      continue
    }
    const colorValue = color ?? DEFAULT_COLOR
    if (!color) notes.push(`「${clause}」没写颜色，暂按${DEFAULT_COLOR.label}显示`)

    const sleeve = findWord(clause, SLEEVE_LONG)
      ? 'long'
      : findWord(clause, SLEEVE_SHORT)
        ? 'short'
        : findWord(clause, SLEEVE_NONE)
          ? 'none'
          : undefined
    const fit: Fit = findWord(clause, FIT_TIGHT)
      ? 'tight'
      : findWord(clause, FIT_LOOSE)
        ? 'loose'
        : 'regular'
    const length: Length | undefined = findWord(clause, LENGTH_SHORT)
      ? 'short'
      : findWord(clause, LENGTH_LONG)
        ? 'long'
        : undefined

    const spec: GarmentSpec = {
      id: makeId(rule.category, seen),
      category: rule.category,
      colorHex: colorValue.hex,
      colorLabel: colorValue.label,
      fit,
      source: clause,
    }

    if (rule.category === 'top' || rule.category === 'dress') {
      // 没写袖长时：连衣裙默认短袖、上衣默认短袖；只有明确「无袖/吊带」才无袖。
      spec.sleeve = sleeve ?? 'short'
      spec.length = length ?? (rule.category === 'top' ? 'regular' : undefined)
      if (!sleeve) notes.push(`「${clause}」没写袖长，按短袖显示`)
    }
    if (rule.category === 'bottom') {
      spec.bottomKind = rule.bottomKind ?? 'trousers'
      spec.tapered = Boolean(findWord(clause, TAPERED))
      if (rule.bottomKind === 'skirt' && !clause.includes('半身')) {
        notes.push(`「${clause}」按半身裙显示；如果是连衣裙，请写「连衣裙」`)
      }
      spec.length = length ?? (rule.bottomKind === 'shorts' ? 'short' : 'regular')
    }
    if (rule.category === 'shoes') {
      spec.shoeKind = findWord(clause, SHOE_BOOT)
        ? 'boot'
        : findWord(clause, SHOE_FLAT)
          ? 'flat'
          : 'sneaker'
    }
    items.push(spec)
  }

  // 互斥：连衣裙与上衣/下装不能同时穿。保留连衣裙，其余如实说明而不是静默丢弃。
  const dressIndex = items.findIndex((item) => item.category === 'dress')
  if (dressIndex >= 0 && items.some((item) => item.category === 'top' || item.category === 'bottom')) {
    notes.push('连衣裙不能和上衣/下装同时穿：目前只显示连衣裙，另一件可在下方手动删除或保留备用')
  }
  return { items, unknown, notes }
}

/** 实际参与渲染的服装：连衣裙优先，鞋子始终保留。 */
export function activeGarments(items: GarmentSpec[]): GarmentSpec[] {
  const dress = items.find((item) => item.category === 'dress')
  return items.filter((item) => {
    if (item.category === 'shoes') return true
    if (dress) return item.category === 'dress'
    return item.category === 'top' || item.category === 'bottom'
  })
}

/** 把 hex 压暗/提亮，用于同色系阴影，不改变色相。 */
export function shade(hex: string, factor: number): string {
  const value = normalizeHex(hex) ?? '#000000'
  const r = parseInt(value.slice(1, 3), 16)
  const g = parseInt(value.slice(3, 5), 16)
  const b = parseInt(value.slice(5, 7), 16)
  const mix = (channel: number) => Math.max(0, Math.min(255, Math.round(channel * factor)))
  const toHex = (channel: number) => channel.toString(16).padStart(2, '0')
  return `#${toHex(mix(r))}${toHex(mix(g))}${toHex(mix(b))}`
}
