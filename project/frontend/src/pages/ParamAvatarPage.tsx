/**
 * 个人形象 · 参数化人体（第一版）。
 *
 * 左侧：身高 / 体重 / 肤色 / 身材类型 / 可选三围 / 高级设置
 * 右侧：3D 人体（正面 / 侧面 / 背面 / 旋转 / 缩放 / 重置）
 * 底部：保存个人形象 / 开始试穿
 *
 * 口径：
 * - 人体是 MakeHuman/MPFB 基础网格 + 命名 morph，不是整体缩放。
 * - 衣物与人体同网格，始终穿着基础上衣与长裤。
 * - 三围填了就用实际值，没填按身高体重与身材类型估算，页面写明这是近似。
 * - 参数只保存在本机（按账户隔离），不上传第三方。
 */

import { useEffect, useMemo, useState } from 'react'
import {
  BODY_SHAPES,
  DEFAULT_PARAMS,
  SKIN_TONES,
  fitReport,
  reachableRange,
  resolvedMeasurements,
  type AvatarParams,
} from '../avatar/parametrics'
import { PARAM_FRAME_HINT, ParamAvatarStage } from '../avatar/ParamAvatarStage'
import { TryOnPanel } from '../tryon/TryOnPanel'
import type { ViewAngle } from '../avatar/assets'

/** 每个账户在本机的形象配置。 */
function storageKey(userId: string): string {
  return `ai-wardrobe:param-avatar:${userId}`
}

function readStored(userId: string): AvatarParams | null {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<AvatarParams>
    return { ...DEFAULT_PARAMS, ...parsed }
  } catch {
    return null
  }
}

function writeStored(userId: string, params: AvatarParams): void {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(params))
  } catch {
    // 隐私模式或配额满：本次仍可用，只是不落盘。
  }
}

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

export function ParamAvatarPage({ userId, onStartTryOn }: { userId: string; onStartTryOn: () => void }) {
  const [params, setParams] = useState<AvatarParams>(() => readStored(userId) ?? DEFAULT_PARAMS)
  const [view, setView] = useState<ViewAngle>('front')
  const [resetSignal, setResetSignal] = useState(0)
  const [fullscreen, setFullscreen] = useState(false)
  const [advanced, setAdvanced] = useState(false)
  const [savedAt, setSavedAt] = useState<string | null>(null)
  const [measuredHeight, setMeasuredHeight] = useState<number | null>(null)

  const measurements = useMemo(() => resolvedMeasurements(params), [params])
  const fit = useMemo(() => fitReport(params), [params])

  // 任何参数变化都自动落盘，避免用户切页后丢失。
  useEffect(() => {
    writeStored(userId, params)
  }, [userId, params])

  function patch(next: Partial<AvatarParams>) {
    setParams((current) => ({ ...current, ...next }))
    setSavedAt(null)
  }

  function save() {
    writeStored(userId, params)
    setSavedAt(new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))
  }

  return (
    <section className={fullscreen ? 'avatar-page fullscreen' : 'avatar-page'}>
      <div className="avatar-layout">
        {/* ---------- 左：参数 ---------- */}
        <aside className="avatar-side">
          <p className="avatar-eyebrow">My Body</p>
          <div className="avatar-owner">
            <div className="avatar-monogram">{userId.slice(0, 1).toUpperCase()}</div>
            <div>
              <h2 className="serif">个人形象</h2>
              <p className="muted">按身体参数生成 · 仅保存在本机</p>
            </div>
          </div>

          <div className="avatar-info-grid">
            <div>
              <span className="avatar-label">身高</span>
              <div className="param-slider-row">
                <input
                  aria-label="身高"
                  type="range"
                  min={140}
                  max={200}
                  step={1}
                  value={params.heightCm}
                  onChange={(event) => patch({ heightCm: Number(event.target.value) })}
                />
                <span className="param-value">{params.heightCm} cm</span>
              </div>
            </div>

            <div>
              <span className="avatar-label">体重</span>
              <div className="param-slider-row">
                <input
                  aria-label="体重"
                  type="range"
                  min={35}
                  max={130}
                  step={1}
                  value={params.weightKg}
                  onChange={(event) => patch({ weightKg: Number(event.target.value) })}
                />
                <span className="param-value">{params.weightKg} kg</span>
              </div>
            </div>

            <div>
              <span className="avatar-label">肤色</span>
              <div className="chip-row">
                {SKIN_TONES.map((tone) => (
                  <button
                    key={tone.id}
                    type="button"
                    className={params.skin === tone.hex ? 'chip active' : 'chip'}
                    onClick={() => patch({ skin: tone.hex })}
                    aria-label={tone.label}
                    title={tone.label}
                  >
                    <span className="swatch" style={{ background: tone.hex }} />
                    {tone.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="avatar-label">身材类型</span>
              <div className="chip-row">
                {BODY_SHAPES.map((shape) => (
                  <button
                    key={shape.id}
                    type="button"
                    className={params.bodyType === shape.id ? 'chip active' : 'chip'}
                    onClick={() => patch({ bodyType: shape.id })}
                    title={shape.hint}
                  >
                    {shape.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="avatar-label">发型</span>
              <div className="chip-row">
                {HAIR_STYLES.map((h) => (
                  <button
                    key={h.id}
                    type="button"
                    className={params.hair === h.id ? 'chip active' : 'chip'}
                    onClick={() => patch({ hair: h.id })}
                  >
                    {h.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="avatar-label">观察方位</span>
              <div className="chip-row">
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
              </div>
            </div>

            <div>
              <button
                type="button"
                className="link-button"
                onClick={() => setAdvanced((value) => !value)}
                aria-expanded={advanced}
              >
                {advanced ? '收起高级设置' : '高级设置（三围）'}
              </button>
              {advanced ? (
                <div className="stack" style={{ marginTop: 10 }}>
                  {(
                    [
                      ['bustCm', '胸围'],
                      ['waistCm', '腰围'],
                      ['hipCm', '臀围'],
                    ] as const
                  ).map(([key, label]) => (
                    <label className="field" key={key}>
                      <span>{label}（cm，可留空）</span>
                      <input
                        inputMode="numeric"
                        placeholder={
                          key === 'bustCm'
                            ? String(Math.round(measurements.bust))
                            : key === 'waistCm'
                              ? String(Math.round(measurements.waist))
                              : String(Math.round(measurements.hip))
                        }
                        value={params[key] ?? ''}
                        onChange={(event) => {
                          const raw = event.target.value.trim()
                          patch({ [key]: raw === '' ? null : Number(raw) } as Partial<AvatarParams>)
                        }}
                      />
                    </label>
                  ))}
                  <p className="muted">
                    填写后优先使用实际尺寸；留空则按身高、体重与身材类型估算。
                  </p>
                </div>
              ) : null}
            </div>

            <div>
              <span className="avatar-label">拟合结果</span>
              <ul className="fit-list">
                {(
                  [
                    ['bust', '胸围'],
                    ['waist', '腰围'],
                    ['hip', '臀围'],
                  ] as const
                ).map(([key, label]) => {
                  const err = fit.error[key]
                  const ok = Math.abs(err) <= 1.0
                  return (
                    <li key={key} className={ok ? 'fit-row ok' : 'fit-row warn'}>
                      <span className="fit-label">{label}</span>
                      <span className="fit-values">
                        目标 {Math.round(fit.target[key])} → 实际 {Math.round(fit.actual[key])} cm
                      </span>
                      <span className="fit-error">
                        {ok ? '拟合' : `误差 ${err > 0 ? '+' : ''}${err.toFixed(1)} cm`}
                      </span>
                    </li>
                  )
                })}
              </ul>
              <p className="muted">
                {measurements.estimated ? '三围为估算值；' : '三围按填写值；'}
                可达范围 胸 {Math.round(reachableRange('bust')[0] * 100)}–
                {Math.round(reachableRange('bust')[1] * 100)} / 腰{' '}
                {Math.round(reachableRange('waist')[0] * 100)}–
                {Math.round(reachableRange('waist')[1] * 100)} / 臀{' '}
                {Math.round(reachableRange('hip')[0] * 100)}–
                {Math.round(reachableRange('hip')[1] * 100)} cm。
                {fit.clamped ? '目标超出可达范围，模型只能近似到最近的边界。' : ''}
                {measuredHeight ? ` 模型实际身高 ${measuredHeight.toFixed(2)} m。` : ''}
              </p>
            </div>
          </div>

          <div className="row-actions">
            <button type="button" className="primary" onClick={save}>
              保存个人形象
            </button>
            <button type="button" className="secondary" onClick={onStartTryOn}>
              开始试穿
            </button>
            <button type="button" className="secondary" onClick={() => setResetSignal((n) => n + 1)}>
              重置视角
            </button>
          </div>
          {savedAt ? <p className="notice">已保存（{savedAt}），仅保存在本机。</p> : null}
        </aside>

        {/* ---------- 中：3D 人体 ---------- */}
        <div className="avatar-main">
          <div className="avatar-canvas-shell">
            <ParamAvatarStage
              params={params}
              view={view}
              resetSignal={resetSignal}
              fullscreen={fullscreen}
              hair={params.hair}
              onMeasured={({ height }) => setMeasuredHeight(height)}
            />
            <div className="avatar-view-controls">
              <button type="button" className="chip" onClick={() => setResetSignal((n) => n + 1)}>
                重置
              </button>
              <button type="button" className="chip" onClick={() => setFullscreen((v) => !v)}>
                {fullscreen ? '退出全屏' : '全屏'}
              </button>
            </div>
          </div>
          <p className="avatar-hint">{PARAM_FRAME_HINT}</p>
          <p className="avatar-disclaimer">
            这是<strong>近似虚拟形象</strong>：身高、体重与三围只能决定大致比例和围度，
            无法唯一重建真实身体。人体来自 MakeHuman / MPFB（CC0）基础网格，按参数变形；
            衣物为项目自建的基础上衣与长裤，不是你的真实衣物三维重建。
          </p>
        </div>

        {/* ---------- 右：参数摘要 ---------- */}
        <aside className="avatar-composition">
          <h3 className="serif">Body Profile</h3>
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
                <span className="avatar-label">身材类型</span>
                <strong>{BODY_SHAPES.find((s) => s.id === params.bodyType)?.label}</strong>
              </div>
            </li>
            <li className="composition-row">
              <div className="composition-body">
                <span className="avatar-label">三围（实际）</span>
                <strong>
                  {Math.round(fit.actual.bust)} / {Math.round(fit.actual.waist)} /{' '}
                  {Math.round(fit.actual.hip)}
                </strong>
                <span className="muted">
                  {fit.clamped ? '有拟合误差' : '与目标一致'}
                </span>
              </div>
            </li>
          </ul>
          <p className="muted">
            参数与模型只在这台设备上保存，不会发送给任何第三方服务。换设备或清除浏览器数据后需要重新填写。
          </p>
        </aside>
      </div>

      {/* ---------- 底部：真实衣物试穿（二维预览） ---------- */}
      <TryOnPanel userId={userId} params={params} />
    </section>
  )
}
