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
import { morphWeights } from '../avatar/parametrics'
import { TryOnStage } from '../avatar/TryOnStage'
import { templateFor } from '../tryon/catalog'
import {
  profileMorphWeights,
  profileSummary,
  readAvatarProfile,
} from '../avatar/profile'
import { DEFAULT_PARAMS } from '../avatar/parametrics'
import type { ViewAngle } from '../avatar/assets'
import {
  COLORS,
  activeGarments,
  normalizeHex,
  parseGarmentText,
  type Fit,
  type GarmentSpec,
} from '../tryon/spec'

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

export function TryOnPage({ userId, onOpenAvatar }: { userId: string; onOpenAvatar: () => void }) {

  // 初次描述：给一个示例，让用户一进来就能看到效果
  const initialText = EXAMPLES[0]
  const parsedInitial = useMemo(() => parseGarmentText(initialText), [initialText])
  const [text, setText] = useState(initialText)
  const [items, setItems] = useState<GarmentSpec[]>(parsedInitial.items)
  const [notes, setNotes] = useState<string[]>(parsedInitial.notes)
  const [unknown, setUnknown] = useState<string[]>(parsedInitial.unknown)
  const [view, setView] = useState<ViewAngle>(() => {
    // 仅供本地视觉验收：?v=side / back / quarter 直接打开对应视角
    try {
      const v = new URLSearchParams(window.location.search).get('v')
      if (v === 'side' || v === 'back' || v === 'quarter') return v
    } catch {
      // 非浏览器环境
    }
    return 'front'
  })
  const [resetSignal, setResetSignal] = useState(0)
  const [built, setBuilt] = useState<{ template: string; label: string; ms: number; triangles: number } | null>(null)
  /**
   * 个人形象：与「我的形象」页共用同一份数据（`avatar/profile.ts`）。
   *
   * 试穿不再有自己的一套体型档位——人体比例、肤色、发型全部来自用户形象，
   * 服装用同一份 morph 权重跟随人体变化。
   */
  const profile = useMemo(() => (userId ? readAvatarProfile(userId) : null), [userId])
  const avatarParams = profile?.params ?? DEFAULT_PARAMS
  const morphs = useMemo(
    () => profileMorphWeights(avatarParams) as unknown as Record<string, number>,
    [avatarParams],
  )
  const summary = useMemo(() => profileSummary(avatarParams), [avatarParams])
  const [error, setError] = useState<string | null>(null)

  const active = useMemo(() => activeGarments(items), [items])
  /** 仅供本地验证：?nosim=1 关闭布料模拟，用来对比几何本身是否有洞。 */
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

                  {(() => {
                    const info = templateFor(item)
                    if (!info) {
                      return (
                        <p className="notice warn" style={{ marginTop: 8, fontSize: 12 }}>
                          {CATEGORY_LABELS[item.category]}暂无对应服装资产，暂不支持。
                        </p>
                      )
                    }
                    const supportsFit = info.fits.length > 1
                    return (
                      <>
                        <p className="muted" style={{ marginTop: 8, fontSize: 12 }}>
                          显示为「{info.label}」
                          {!supportsFit ? '（此款式不区分版型）' : ''}
                        </p>
                        {supportsFit ? (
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
                        ) : null}
                      </>
                    )
                  })()}
                </article>
              )
            })}
          </div>
        </aside>

        {/* ---------- 中：3D 形象 ---------- */}
        <div className="avatar-main tryon-main">
          <div className="avatar-canvas-shell">
            <TryOnStage
              view={view}
              resetSignal={resetSignal}
              garments={active}
              morphs={morphs}
              skin={avatarParams.skin}
              hair={avatarParams.hair}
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
              ? `${built.label} · ${built.triangles.toLocaleString()} 个三角面 · 载入 ${Math.round(built.ms)} ms · 拖动旋转 · 滚轮缩放`
              : '正在载入服装…'}
          </p>
          <p className="avatar-disclaimer">
            这是<strong>近似试穿</strong>：服装是 CC0 成品网格，按基础人体绑定，
            不随身高体重变化，也不代表真实尺码合身度。着色与版型是示意，商品实际颜色以实物为准。
          </p>
        </div>

        {/* ---------- 右：说明与视角 ---------- */}
        <aside className="avatar-composition tryon-composition">
          <h3 className="serif">说明</h3>
          <ul className="composition-list">
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">服装来源</span>
                <strong>CC0 成品网格</strong>
                <span className="muted">离线绑定，非实时生成</span>
              </div>
            </li>
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">已穿上</span>
                <strong>{active.length} 件</strong>
              </div>
            </li>
          </ul>
          <div className="field">
            <span>当前使用的形象</span>
            <ul className="composition-list">
              <li className="composition-row">
                <div className="composition-body">
                  <span className="avatar-label">身高 / 体重</span>
                  <strong>
                    {summary.heightCm} cm / {summary.weightKg} kg
                  </strong>
                </div>
              </li>
              <li className="composition-row">
                <div className="composition-body">
                  <span className="avatar-label">身材 / 肤色 / 发型</span>
                  <strong>
                    {summary.bodyTypeLabel} · {summary.skinLabel} · {summary.hairLabel}
                  </strong>
                </div>
              </li>
            </ul>
            {profile?.saved ? (
              <p className="muted">与「我的形象」保持一致。改动请到「我的形象」页。</p>
            ) : (
              <p className="notice warn">
                还没有设置个人形象，当前使用默认参数。
                <button type="button" className="link-button" onClick={onOpenAvatar}>
                  去设置个人形象
                </button>
              </p>
            )}
          </div>

        </aside>
      </div>
    </section>
  )
}

/** 供调试：当前参数对应的 morph 权重。 */
export const tryOnDebug = { morphWeights }
