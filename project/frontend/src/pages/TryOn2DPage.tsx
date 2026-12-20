/**
 * 虚拟试穿（2D 预览版）。
 *
 * 展示离线渲染好的二维效果图：同一套 Anny 参数化身体 + Rocketbox 头部，
 * 按「版型 / 身材 / 连衣裙」切换不同渲染结果。
 *
 * 口径（与调研报告第九部分一致）：
 * - 第一阶段是针对每具人体分别拟合服装，**不是固定尺码试穿**，不声称精确尺码预测；
 * - 每个选项只展示真实存在的离线渲染图，没有对应视角时退回正面并如实提示；
 * - 旧的 3D 实时试穿仍处于下线状态，这里不加载 three.js。
 */

import { useMemo, useState } from 'react'

type Mode = 'fit' | 'body' | 'dress'
type FitId = 'tight' | 'regular' | 'loose'
type BodyId =
  | 'base'
  | 'bust_up'
  | 'waist_up'
  | 'hip_up'
  | 'apple'
  | 'pear'
  | 'hourglass'
  | 'rectangle'
  | 'inverted'
type ViewId = 'front' | 'side' | 'back'

const BASE = '/tryon-2d/img'

const MODES: { id: Mode; label: string; hint: string }[] = [
  {
    id: 'fit',
    label: 'T 恤版型',
    hint: '同一件白色棉质 T 恤的紧身 / 常规 / 宽松三种版型（默认身材）',
  },
  {
    id: 'body',
    label: '不同身材',
    hint: '固定脸、姿态、相机、灯光和服装，对比不同三围与五种身材类型',
  },
  {
    id: 'dress',
    label: '米色连衣裙',
    hint: '米色连衣裙在默认身材上的正面 / 侧面 / 背面效果',
  },
]

const FITS: { id: FitId; label: string; desc: string; file: string }[] = [
  { id: 'tight', label: '紧身', desc: '贴合胸腰曲线', file: 'fit_tight_front.webp' },
  { id: 'regular', label: '常规', desc: '肩部自然、有合理松量', file: 'fit_regular_front.webp' },
  { id: 'loose', label: '宽松', desc: '下摆自然垂落', file: 'fit_loose_front.webp' },
]

const BODIES: { id: BodyId; label: string; group: string; views: ViewId[] }[] = [
  { id: 'base', label: '默认身材', group: '单项变化', views: ['front', 'side', 'back'] },
  { id: 'bust_up', label: '胸围增加', group: '单项变化', views: ['front', 'side'] },
  { id: 'waist_up', label: '腰围增加', group: '单项变化', views: ['front', 'side'] },
  { id: 'hip_up', label: '臀围增加', group: '单项变化', views: ['front', 'side'] },
  { id: 'apple', label: '苹果型', group: '身材类型', views: ['front'] },
  { id: 'pear', label: '梨型', group: '身材类型', views: ['front'] },
  { id: 'hourglass', label: '沙漏型', group: '身材类型', views: ['front'] },
  { id: 'rectangle', label: '矩形', group: '身材类型', views: ['front'] },
  { id: 'inverted', label: '倒三角型', group: '身材类型', views: ['front'] },
]

const VIEWS: { id: ViewId; label: string }[] = [
  { id: 'front', label: '正面' },
  { id: 'side', label: '侧面' },
  { id: 'back', label: '背面' },
]

export function TryOn2DPage() {
  const [mode, setMode] = useState<Mode>('fit')
  const [fit, setFit] = useState<FitId>('regular')
  const [body, setBody] = useState<BodyId>('base')
  const [view, setView] = useState<ViewId>('front')

  const bodyMeta = useMemo(() => BODIES.find((b) => b.id === body)!, [body])
  const fitMeta = useMemo(() => FITS.find((f) => f.id === fit)!, [fit])

  const availableViews: ViewId[] = mode === 'body' ? bodyMeta.views : ['front', 'side', 'back']
  const effectiveView: ViewId = availableViews.includes(view) ? view : 'front'
  const fellBack = effectiveView !== view

  const imageSrc = useMemo(() => {
    if (mode === 'fit') return `${BASE}/${fitMeta.file}`
    if (mode === 'body') return `${BASE}/body_${body}_${effectiveView}.webp`
    return `${BASE}/dress_${effectiveView}.webp`
  }, [mode, fitMeta, body, effectiveView])

  const caption = useMemo(() => {
    if (mode === 'fit') return `白色棉质 T 恤 + 蓝色牛仔裤 · ${fitMeta.label}版（${fitMeta.desc}）`
    if (mode === 'body') return `常规版白 T 恤 + 蓝色牛仔裤 · ${bodyMeta.label} · ${VIEWS.find((v) => v.id === effectiveView)?.label}`
    return `米色连衣裙 · ${VIEWS.find((v) => v.id === effectiveView)?.label}`
  }, [mode, fitMeta, bodyMeta, effectiveView])

  return (
    <section className="tryon2d-page">
      <header className="tryon2d-head">
        <div>
          <p className="avatar-eyebrow">Try On · 2D Preview</p>
          <h2>虚拟试穿</h2>
          <p className="muted">
            离线渲染的二维上身效果：Anny 参数化人体 + Rocketbox 头部，白色棉质 T 恤、
            蓝色牛仔裤与米色连衣裙。
          </p>
        </div>
        <a className="tryon2d-report-link" href="/tryon-report/index.html" target="_blank" rel="noreferrer">
          查看完整调研报告（第九部分）↗
        </a>
      </header>

      <div className="tryon2d-modes" role="tablist" aria-label="试穿内容">
        {MODES.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={mode === item.id}
            className={mode === item.id ? 'tab active' : 'tab'}
            onClick={() => setMode(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>

      <p className="muted tryon2d-hint">{MODES.find((m) => m.id === mode)?.hint}</p>

      <div className="tryon2d-layout">
        <aside className="tryon2d-controls">
          {mode === 'fit' ? (
            <div className="tryon2d-group">
              <span className="tryon2d-label">版型</span>
              <div className="chip-row">
                {FITS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={fit === item.id ? 'chip active' : 'chip'}
                    onClick={() => setFit(item.id)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
              <p className="muted tryon2d-detail">{fitMeta.desc}</p>
            </div>
          ) : null}

          {mode === 'body' ? (
            <>
              <div className="tryon2d-group">
                <span className="tryon2d-label">三围单项变化</span>
                <div className="chip-row">
                  {BODIES.filter((b) => b.group === '单项变化').map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={body === item.id ? 'chip active' : 'chip'}
                      onClick={() => setBody(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="tryon2d-group">
                <span className="tryon2d-label">身材类型</span>
                <div className="chip-row">
                  {BODIES.filter((b) => b.group === '身材类型').map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={body === item.id ? 'chip active' : 'chip'}
                      onClick={() => setBody(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </>
          ) : null}

          {mode !== 'fit' ? (
            <div className="tryon2d-group">
              <span className="tryon2d-label">视角</span>
              <div className="chip-row">
                {VIEWS.map((item) => {
                  const has = availableViews.includes(item.id)
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className={effectiveView === item.id ? 'chip active' : 'chip'}
                      onClick={() => setView(item.id)}
                      disabled={!has}
                      title={has ? item.label : '该组合暂只有正面渲染图'}
                    >
                      {item.label}
                    </button>
                  )
                })}
              </div>
              {fellBack ? (
                <p className="notice">该身材组合目前只渲染了正面图，已显示正面。</p>
              ) : null}
            </div>
          ) : null}

          <p className="notice tryon2d-boundary">
            说明：当前为「针对每具人体分别拟合」的视觉验证阶段，<strong>不是固定尺码试穿</strong>，
            不代表精确尺码预测。
          </p>
        </aside>

        <figure className="tryon2d-stage">
          <img key={imageSrc} src={imageSrc} alt={caption} />
          <figcaption>{caption}</figcaption>
        </figure>
      </div>
    </section>
  )
}
