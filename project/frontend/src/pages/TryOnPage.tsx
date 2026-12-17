/**
 * 虚拟试穿页。
 *
 * 流程：用户在左边写服装描述 → 解析成可编辑的服装卡片 → 右边 3D 形象实时换上。
 *
 * 几条硬约束（来自需求与实测）：
 * - 描述用**确定性词表**解析，认不出的片段如实提示，不猜类别（AGENTS.md：不得编造）。
 * - 每件衣服都可以单独改颜色、版型、袖长/裤长，解析结果因此天然「经用户确认」。
 * - 衣服由人体网格派生，跟随身高/三围的 morph，不同身形都会重新贴合。
 * - 人体参数沿用「我的形象」里保存的那份，不在这里另存一套。
 */

import { useMemo, useState } from 'react'
import {
  DEFAULT_PARAMS,
  SKIN_TONES,
  morphWeights,
  type AvatarParams,
} from '../avatar/parametrics'
import { TryOnStage } from '../avatar/TryOnStage'
import type { ViewAngle } from '../avatar/assets'
import {
  COLORS,
  activeGarments,
  normalizeHex,
  parseGarmentText,
  type BottomKind,
  type Fit,
  type GarmentSpec,
  type Length,
  type ShoeKind,
  type Sleeve,
} from '../tryon/spec'

const HAIR_STYLES: { id: 'long' | 'ponytail' | 'short'; label: string }[] = [
  { id: 'long', label: '长直发' },
  { id: 'ponytail', label: '马尾' },
  { id: 'short', label: '短发' },
]

const VIEWS: { key: ViewAngle; label: string }[] = [
  { key: 'front', label: '正面' },
  { key: 'side', label: '侧面' },
  { key: 'back', label: '背面' },
  { key: 'quarter', label: '四分之三' },
]

const FIT_OPTIONS: { id: Fit; label: string }[] = [
  { id: 'tight', label: '紧身' },
  { id: 'regular', label: '常规' },
  { id: 'loose', label: '宽松' },
]

const SLEEVE_OPTIONS: { id: Sleeve; label: string }[] = [
  { id: 'none', label: '无袖' },
  { id: 'short', label: '短袖' },
  { id: 'long', label: '长袖' },
]

const LENGTH_OPTIONS: { id: Length; label: string }[] = [
  { id: 'short', label: '短款' },
  { id: 'regular', label: '常规' },
  { id: 'long', label: '长款' },
]

const BOTTOM_OPTIONS: { id: BottomKind; label: string }[] = [
  { id: 'trousers', label: '长裤' },
  { id: 'shorts', label: '短裤' },
  { id: 'skirt', label: '半身裙' },
]

const SHOE_OPTIONS: { id: ShoeKind; label: string }[] = [
  { id: 'sneaker', label: '运动鞋' },
  { id: 'flat', label: '平底鞋' },
  { id: 'boot', label: '靴子' },
]

const CATEGORY_LABELS: Record<GarmentSpec['category'], string> = {
  top: '上衣',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋',
}

const EXAMPLES = [
  '黑色束脚长裤、白色紧身上衣、蓝色运动鞋',
  '米色宽松针织衫、卡其色直筒长裤',
  '黄色连衣裙',
  '藏蓝色A字半身裙、白色短袖上衣',
]

const STORAGE_PREFIX = 'ai-wardrobe:param-avatar:'

/** 读取「我的形象」保存的参数；没有就用默认值（不覆盖，不另存）。 */
function readAvatarParams(userId: string): { params: AvatarParams; fromProfile: boolean } {
  try {
    const raw = localStorage.getItem(`${STORAGE_PREFIX}${userId}`)
    if (!raw) return { params: DEFAULT_PARAMS, fromProfile: false }
    const parsed = JSON.parse(raw) as Partial<AvatarParams>
    return { params: { ...DEFAULT_PARAMS, ...parsed }, fromProfile: true }
  } catch {
    return { params: DEFAULT_PARAMS, fromProfile: false }
  }
}

export function TryOnPage({ userId }: { userId: string }) {
  const initial = useMemo(() => readAvatarParams(userId), [userId])
  /**
   * 初次描述。默认给一个示例，方便用户一进来就看到效果；
   * `?preset=` 仅供本地验证不同品类时预置文本（产品里没有入口）。
   */
  const initialText = useMemo(() => {
    try {
      const preset = new URLSearchParams(window.location.search).get('preset')
      if (preset) return preset
    } catch {
      // 非浏览器环境：用默认示例
    }
    return EXAMPLES[0]
  }, [])
  const [params, setParams] = useState<AvatarParams>(initial.params)
  const [fromProfile] = useState(initial.fromProfile)
  const parsedInitial = useMemo(() => parseGarmentText(initialText), [initialText])
  const [text, setText] = useState(initialText)
  const [items, setItems] = useState<GarmentSpec[]>(parsedInitial.items)
  const [notes, setNotes] = useState<string[]>(parsedInitial.notes)
  const [unknown, setUnknown] = useState<string[]>(parsedInitial.unknown)
  const [view, setView] = useState<ViewAngle>('front')
  const [resetSignal, setResetSignal] = useState(0)
  const [built, setBuilt] = useState<{ pieces: number; triangles: number; simMs?: number; penetrating?: number } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const active = useMemo(() => {
    const list = activeGarments(items)
    // 仅供本地诊断：?only=bottom 只穿某一类
    try {
      const only = new URLSearchParams(window.location.search).get('only')
      if (only) return list.filter((item) => item.category === only)
    } catch {
      // 非浏览器环境
    }
    return list
  }, [items])
  /** 仅供本地验证：?nosim=1 关闭布料模拟，用来对比几何本身是否有洞。 */
  const simulateEnabled = useMemo(() => {
    try {
      return new URLSearchParams(window.location.search).get('nosim') !== '1'
    } catch {
      return true
    }
  }, [])
  const hiddenByExclusivity = items.length - active.length

  function parse(next: string) {
    setText(next)
    const result = parseGarmentText(next)
    setItems(result.items)
    setNotes(result.notes)
    setUnknown(result.unknown)
  }

  function patchItem(id: string, patch: Partial<GarmentSpec>) {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)))
  }

  function removeItem(id: string) {
    setItems((current) => current.filter((item) => item.id !== id))
  }

  return (
    <section className="avatar-page tryon-page">
      <div className="tryon-layout">
        {/* ---------- 左：描述与服装 ---------- */}
        <aside className="tryon-side">
          <p className="avatar-eyebrow">Try On</p>
          <h2 className="serif">虚拟试穿</h2>
          <p className="muted">
            用一句话描述想穿的衣服，右边会按你的身形换上去。
            {fromProfile
              ? ' 人体参数来自「我的形象」。'
              : ' 还没保存过个人形象，当前使用默认身形。'}
          </p>

          <label className="field">
            <span>服装描述</span>
            <textarea
              rows={3}
              value={text}
              placeholder="例如：黑色束脚长裤、白色紧身上衣、黄色连衣裙、蓝色鞋子"
              onChange={(event) => parse(event.target.value)}
            />
          </label>

          <div className="chip-row">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                className="chip"
                onClick={() => parse(example)}
                title={example}
              >
                {example.length > 12 ? `${example.slice(0, 12)}…` : example}
              </button>
            ))}
          </div>

          {unknown.length > 0 ? (
            <p className="notice warn">
              没认出这些片段：{unknown.join('、')}。请写明类别，例如「黑色长裤」「白色上衣」。
            </p>
          ) : null}
          {notes.length > 0 ? (
            <ul className="tryon-notes">
              {notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          ) : null}
          {hiddenByExclusivity > 0 ? (
            <p className="notice">
              连衣裙与上衣/下装不能同时穿，有 {hiddenByExclusivity} 件暂时没有显示。
            </p>
          ) : null}

          <div className="tryon-items">
            {items.length === 0 ? (
              <p className="muted">还没有识别出服装。写一件试试，例如「黑色束脚长裤」。</p>
            ) : null}
            {items.map((item) => {
              const isActive = active.some((entry) => entry.id === item.id)
              return (
                <article key={item.id} className={isActive ? 'tryon-item' : 'tryon-item inactive'}>
                  <header>
                    <span className="tryon-swatch" style={{ background: item.colorHex }} />
                    <strong>{CATEGORY_LABELS[item.category]}</strong>
                    <span className="muted">{item.source}</span>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => removeItem(item.id)}
                      aria-label={`删除 ${item.source}`}
                    >
                      删除
                    </button>
                  </header>
                  {!isActive ? <p className="muted">未穿上（被连衣裙互斥）</p> : null}

                  <label className="field">
                    <span>颜色</span>
                    <div className="chip-row color-row">
                      {COLORS.map((color) => (
                        <button
                          key={color.label}
                          type="button"
                          className={
                            normalizeHex(item.colorHex) === normalizeHex(color.hex)
                              ? 'chip active'
                              : 'chip'
                          }
                          onClick={() =>
                            patchItem(item.id, { colorHex: color.hex, colorLabel: color.label })
                          }
                          title={color.label}
                          aria-label={color.label}
                        >
                          <span className="swatch" style={{ background: color.hex }} />
                        </button>
                      ))}
                    </div>
                  </label>

                  <label className="field">
                    <span>版型</span>
                    <div className="chip-row">
                      {FIT_OPTIONS.map((fit) => (
                        <button
                          key={fit.id}
                          type="button"
                          className={item.fit === fit.id ? 'chip active' : 'chip'}
                          onClick={() => patchItem(item.id, { fit: fit.id })}
                        >
                          {fit.label}
                        </button>
                      ))}
                    </div>
                  </label>

                  {item.category === 'top' || item.category === 'dress' ? (
                    <label className="field">
                      <span>袖长</span>
                      <div className="chip-row">
                        {SLEEVE_OPTIONS.map((sleeve) => (
                          <button
                            key={sleeve.id}
                            type="button"
                            className={item.sleeve === sleeve.id ? 'chip active' : 'chip'}
                            onClick={() => patchItem(item.id, { sleeve: sleeve.id })}
                          >
                            {sleeve.label}
                          </button>
                        ))}
                      </div>
                    </label>
                  ) : null}

                  {item.category === 'top' || item.category === 'dress' || item.category === 'bottom' ? (
                    <label className="field">
                      <span>长度</span>
                      <div className="chip-row">
                        {LENGTH_OPTIONS.map((length) => (
                          <button
                            key={length.id}
                            type="button"
                            className={item.length === length.id ? 'chip active' : 'chip'}
                            onClick={() => patchItem(item.id, { length: length.id })}
                          >
                            {length.label}
                          </button>
                        ))}
                      </div>
                    </label>
                  ) : null}

                  {item.category === 'bottom' ? (
                    <>
                      <label className="field">
                        <span>款式</span>
                        <div className="chip-row">
                          {BOTTOM_OPTIONS.map((option) => (
                            <button
                              key={option.id}
                              type="button"
                              className={item.bottomKind === option.id ? 'chip active' : 'chip'}
                              onClick={() => patchItem(item.id, { bottomKind: option.id })}
                            >
                              {option.label}
                            </button>
                          ))}
                        </div>
                      </label>
                      {item.bottomKind === 'trousers' ? (
                        <label className="field checkbox">
                          <input
                            type="checkbox"
                            checked={Boolean(item.tapered)}
                            onChange={(event) => patchItem(item.id, { tapered: event.target.checked })}
                          />
                          <span>束脚</span>
                        </label>
                      ) : null}
                    </>
                  ) : null}

                  {item.category === 'shoes' ? (
                    <label className="field">
                      <span>鞋型</span>
                      <div className="chip-row">
                        {SHOE_OPTIONS.map((option) => (
                          <button
                            key={option.id}
                            type="button"
                            className={item.shoeKind === option.id ? 'chip active' : 'chip'}
                            onClick={() => patchItem(item.id, { shoeKind: option.id })}
                          >
                            {option.label}
                          </button>
                        ))}
                      </div>
                    </label>
                  ) : null}
                </article>
              )
            })}
          </div>
        </aside>

        {/* ---------- 中：3D 形象 ---------- */}
        <div className="avatar-main tryon-main">
          <div className="avatar-canvas-shell">
            <TryOnStage
              params={params}
              view={view}
              resetSignal={resetSignal}
              hair={params.hair}
              garments={active}
              simulate={simulateEnabled}
              onBuilt={setBuilt}
              onError={setError}
            />
            <div className="avatar-view-controls">
              {VIEWS.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={view === item.key ? 'chip active' : 'chip'}
                  onClick={() => setView(item.key)}
                >
                  {item.label}
                </button>
              ))}
              <button type="button" className="chip" onClick={() => setResetSignal((n) => n + 1)}>
                重置
              </button>
            </div>
          </div>
          {error ? <p className="notice warn">{error}</p> : null}
          <p className="avatar-hint">
            {built
              ? `已穿上 ${active.length} 件（${built.triangles.toLocaleString()} 个三角面${
                  built.simMs !== undefined ? ` · 布料模拟 ${Math.round(built.simMs)} ms` : ''
                }${built.penetrating ? ` · 穿模 ${built.penetrating} 处` : ''}）· 拖动旋转 · 滚轮缩放`
              : '正在为你的身形生成服装…'}
          </p>
          <p className="avatar-disclaimer">
            这是<strong>近似试穿</strong>：服装由你的身形几何向外派生，会随身高与三围变形，
            但它不是真实布料仿真，也不代表真实尺码合身度。着色与版型是示意，商品实际颜色以实物为准。
          </p>
        </div>

        {/* ---------- 右：身形与视角 ---------- */}
        <aside className="avatar-composition tryon-composition">
          <h3 className="serif">Body</h3>
          <ul className="composition-list">
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">身高</span>
                <strong>{params.heightCm} cm</strong>
              </div>
            </li>
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">体重</span>
                <strong>{params.weightKg} kg</strong>
              </div>
            </li>
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">肤色</span>
                <strong>
                  {SKIN_TONES.find((tone) => tone.hex === params.skin)?.label ?? params.skin}
                </strong>
              </div>
            </li>
          </ul>

          <label className="field">
            <span>身高（cm）</span>
            <input
              type="range"
              min={140}
              max={200}
              step={1}
              value={params.heightCm}
              onChange={(event) => setParams((p) => ({ ...p, heightCm: Number(event.target.value) }))}
            />
          </label>
          <label className="field">
            <span>体重（kg）</span>
            <input
              type="range"
              min={35}
              max={130}
              step={1}
              value={params.weightKg}
              onChange={(event) => setParams((p) => ({ ...p, weightKg: Number(event.target.value) }))}
            />
          </label>
          <label className="field">
            <span>发型</span>
            <div className="chip-row">
              {HAIR_STYLES.map((style) => (
                <button
                  key={style.id}
                  type="button"
                  className={params.hair === style.id ? 'chip active' : 'chip'}
                  onClick={() => setParams((p) => ({ ...p, hair: style.id }))}
                >
                  {style.label}
                </button>
              ))}
            </div>
          </label>
          <p className="muted">
            这里的身高体重只影响本次试穿的预览，不会改动「我的形象」里保存的资料。
          </p>
        </aside>
      </div>
    </section>
  )
}

/** 供调试：当前参数对应的 morph 权重。 */
export const tryOnDebug = { morphWeights }
