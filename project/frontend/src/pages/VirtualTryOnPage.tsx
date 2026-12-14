import { useEffect, useMemo, useState } from 'react'
import {
  createPlan,
  describeError,
  listGarments,
  listLocations,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import { TryOnCanvas, useViewReset, type WornItem } from '../components/TryOnCanvas'
import { useGarmentVisuals, categoryInitial } from '../hooks/useGarmentVisuals'
import {
  CLOTHING_LABELS,
  DEFAULT_BODY,
  type BodyShape,
  type BodyType,
  type ClothingCategory,
} from '../three/human'
import {
  ACTIVITY_TAGS,
  type Category,
  type Garment,
} from '../types'

/** 衣橱类别 → 3D 服装类别（下装再按名称/风格细分裤子或裙子）。
 *
 * 外套/包/配饰目前没有对应的 3D 网格：与其把它们错误地渲染成上衣，
 * 不如返回 null，由调用方跳过——页面底部会说明这些单品暂不参与 3D 展示。
 */
function clothingCategoryOf(garment: Garment): ClothingCategory | null {
  if (garment.category === 'bottom') {
    const text = `${garment.name} ${garment.style_tags.join(' ')}`
    return /裙/.test(text) ? 'skirt' : 'bottom'
  }
  if (garment.category === 'dress') return 'dress'
  if (garment.category === 'shoes') return 'shoes'
  if (garment.category === 'top') return 'top'
  return null
}

/** 本地时区的今天（YYYY-MM-DD）。 */
function todayIso(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - offset).toISOString().slice(0, 10)
}

const BODY_LABELS: Record<BodyType, string> = {
  slim: '纤细',
  regular: '标准',
  broad: '健壮',
}

const BODY_PARTS: { key: ClothingCategory; label: string }[] = [
  { key: 'top', label: '上衣' },
  { key: 'bottom', label: '下装' },
  { key: 'skirt', label: '裙子' },
  { key: 'dress', label: '连衣裙' },
  { key: 'shoes', label: '鞋子' },
]

export function VirtualTryOnPage() {
  const [garments, setGarments] = useState<Garment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [body, setBody] = useState<BodyShape>(DEFAULT_BODY)
  const [picked, setPicked] = useState<Partial<Record<ClothingCategory, Garment>>>({})
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>(
    'idle',
  )
  const [saveMessage, setSaveMessage] = useState<string | null>(null)

  const view = useViewReset()

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    listGarments()
      .then((own) => {
        if (cancelled) return
        setGarments(own)
      })
      .catch((err) => {
        if (!cancelled) setError(describeError(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const { visuals } = useGarmentVisuals(garments)

  const grouped = useMemo(() => {
    const map: Record<ClothingCategory, Garment[]> = {
      top: [], bottom: [], skirt: [], dress: [], shoes: [],
    }
    for (const garment of garments) {
      const category = clothingCategoryOf(garment)
      // 无 3D 网格的品类（外套/包/配饰）不进入任何分组，不误渲染成上衣。
      if (category) map[category].push(garment)
    }
    return map
  }, [garments])

  const worn: WornItem[] = useMemo(() => {
    const items: WornItem[] = []
    const dress = picked.dress
    if (dress) {
      // 连衣裙是独立搭配：不再叠加裤子与裙子。
      items.push({ category: 'dress', color: dress.color })
    } else {
      if (picked.top) items.push({ category: 'top', color: picked.top.color })
      if (picked.skirt) items.push({ category: 'skirt', color: picked.skirt.color })
      else if (picked.bottom) items.push({ category: 'bottom', color: picked.bottom.color })
    }
    if (picked.shoes) items.push({ category: 'shoes', color: picked.shoes.color })
    return items
  }, [picked])

  function choose(category: ClothingCategory, garment: Garment) {
    setSaveState('idle')
    setSaveMessage(null)
    setPicked((current) => {
      const next = { ...current }
      next[category] = current[category]?.id === garment.id ? undefined : garment
      if (next[category] === undefined) delete next[category]
      // 连衣裙与上下装互斥，避免出现“裙子里套裤子”的矛盾搭配。
      if (category === 'dress' && next.dress) {
        delete next.top
        delete next.bottom
        delete next.skirt
      }
      if ((category === 'top' || category === 'bottom' || category === 'skirt')) {
        delete next.dress
      }
      return next
    })
  }

  async function saveAsPlan() {
    const selected = Object.values(picked).filter(Boolean) as Garment[]
    if (selected.length === 0) {
      setSaveMessage('先选择至少一件衣物再保存。')
      setSaveState('error')
      return
    }
    setSaveState('saving')
    setSaveMessage(null)
    try {
      const locations = await listLocations()
      const location = locations.find((item) => item.is_current) ?? locations[0]
      if (!location) throw new Error('还没有地点，无法保存穿搭计划')
      await createPlan({
        date: todayIso(),
        location_id: location.id,
        activity_tag: ACTIVITY_TAGS[0],
        garment_ids: selected.map((garment) => garment.id),
        reason: '在虚拟试穿中保存的搭配',
      })
      setSaveState('saved')
      setSaveMessage(
        '已保存为今天的穿搭计划（未计为实际穿着）。可在「每日穿搭」里继续编辑或确认穿着。',
      )
    } catch (err) {
      setSaveState('error')
      setSaveMessage(describeError(err))
    }
  }

  if (loading) return <Loading label="正在读取衣橱…" />

  return (
    <section className="tryon-page">
      <div className="row-between">
        <h2>虚拟试穿</h2>
        <span className="badge badge-ok">3D 示意模型</span>
      </div>

      <ErrorBanner message={error} />

      <div className="tryon-layout">
        <aside className="tryon-side card stack">
          <div className="field">
            <span>身高（米）</span>
            <input
              type="range"
              min={1.5}
              max={2}
              step={0.01}
              value={body.heightM}
              onChange={(event) =>
                setBody({ ...body, heightM: Number(event.target.value) })
              }
            />
            <span className="muted">{body.heightM.toFixed(2)} m（预留调整接口）</span>
          </div>

          <div className="field">
            <span>体型</span>
            <div className="chip-row">
              {(Object.keys(BODY_LABELS) as BodyType[]).map((type) => (
                <button
                  key={type}
                  type="button"
                  className={body.bodyType === type ? 'chip active' : 'chip'}
                  onClick={() => setBody({ ...body, bodyType: type })}
                >
                  {BODY_LABELS[type]}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <span>已选</span>
            {worn.length === 0 ? (
              <span className="muted">还没有选择衣物</span>
            ) : (
              <div className="chip-row">
                {worn.map((item) => (
                  <span key={item.category} className="badge badge-ok">
                    {CLOTHING_LABELS[item.category]}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="row-actions">
            <button type="button" className="secondary" onClick={view.reset}>
              重置视角
            </button>
            <button
              type="button"
              className="primary"
              onClick={() => void saveAsPlan()}
              disabled={saveState === 'saving'}
            >
              {saveState === 'saving' ? '保存中…' : '保存为今日搭配'}
            </button>
          </div>
          {saveMessage ? (
            <p className={saveState === 'error' ? 'error-text' : 'notice'}>
              {saveMessage}
            </p>
          ) : null}
        </aside>

        <div className="tryon-stage card">
          <TryOnCanvas body={body} items={worn} resetSignal={view.signal} />
          <p className="muted tryon-hint">
            拖动旋转 · 滚轮缩放 · 支持正面 / 侧面 / 背面观察
          </p>
        </div>
      </div>

      {garments.length === 0 ? (
        <Empty>衣橱还是空的，先去「添加衣物」上传几件吧。</Empty>
      ) : (
        <div className="stack">
          {BODY_PARTS.filter((part) => part.key !== 'skirt' || grouped.skirt.length > 0).map(
            (part) => (
              <div key={part.key} className="tryon-picker">
                <div className="row-between">
                  <h3>
                    {part.label}
                    {part.key === 'dress' ? (
                      <span className="muted"> · 独立搭配，选中后不叠加裤子</span>
                    ) : null}
                  </h3>
                  {picked[part.key] ? (
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => choose(part.key, picked[part.key] as Garment)}
                    >
                      取消选择
                    </button>
                  ) : null}
                </div>
                {grouped[part.key].length === 0 ? (
                  <p className="muted">衣橱里还没有{part.label}。</p>
                ) : (
                  <ul className="tryon-strip">
                    {grouped[part.key].map((garment) => {
                      const visual = visuals.find((item) => item.garment.id === garment.id)
                      const active = picked[part.key]?.id === garment.id
                      return (
                        <li key={garment.id}>
                          <button
                            type="button"
                            className={active ? 'tryon-thumb active' : 'tryon-thumb'}
                            onClick={() => choose(part.key, garment)}
                            title={`${garment.name}${garment.color ? ` · ${garment.color}` : ''}`}
                          >
                            {visual?.photoUrl ? (
                              <img src={visual.photoUrl} alt={garment.name} loading="lazy" />
                            ) : (
                              <span className="tryon-thumb-fallback">
                                {categoryInitial(garment.category as Category)}
                              </span>
                            )}
                            <span className="tryon-thumb-label">{garment.name}</span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            ),
          )}
        </div>
      )}

      <p className="muted">
        说明：人体与服装均为项目自建的 3D 示意模型，用于展示搭配效果，不代表真实尺码或版型。
        衣橱照片仍是真实拍摄；3D 模型会按衣物的颜色与类别近似渲染。
        外套、包、配饰暂未提供 3D 网格，因此不参与本页的 3D 展示。
      </p>
    </section>
  )
}
