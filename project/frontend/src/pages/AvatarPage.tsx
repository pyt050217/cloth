/**
 * 个人虚拟形象（预设造型版）。
 *
 * 产品口径（已批准）：
 * - 展示三个**完整的预设造型**，点击切换整个角色模型。
 * - 不拆件、不混用骨骼、不宣传为单件服装自由换装。
 * - 用户衣橱仍以真实照片展示，仅作参考与类别映射，不施加到 3D 模型上。
 */

import { useEffect, useMemo, useState } from 'react'
import {
  createPlan,
  describeError,
  fetchLocationWeather,
  listGarments,
} from '../api/client'
import { AvatarStage, PRESET_FRAME_HINT } from '../avatar/AvatarStage'
import {
  PRESET_LOOKS,
  presetById,
  type PresetLook,
  type ViewAngle,
} from '../avatar/assets'
import { ErrorBanner, Loading } from '../components/Feedback'
import { useGarmentVisuals, categoryInitial } from '../hooks/useGarmentVisuals'
import { ACTIVITY_TAGS, CATEGORY_LABELS, type Garment, type Location } from '../types'

type ClosetFilter =
  | 'all'
  | 'top'
  | 'bottom'
  | 'dress'
  | 'shoes'
  | 'outerwear'
  | 'bag'
  | 'accessories'

const CLOSET_FILTERS: { key: ClosetFilter; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'top', label: '上衣' },
  { key: 'bottom', label: '下装' },
  { key: 'dress', label: '连衣裙' },
  { key: 'shoes', label: '鞋' },
  { key: 'outerwear', label: '外套' },
  { key: 'bag', label: '包' },
  { key: 'accessories', label: '配饰' },
]

const VIEWS: { key: ViewAngle; label: string }[] = [
  { key: 'front', label: '正面' },
  { key: 'side', label: '侧面' },
  { key: 'back', label: '背面' },
  { key: 'quarter', label: '四分之三' },
]

/** 本地配置按账户隔离，避免不同用户共享个人设置。 */
function storageKey(userId: string, name: string): string {
  return `ai-wardrobe:avatar:${userId}:${name}`
}

function readLocal<T>(userId: string, name: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(storageKey(userId, name))
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function writeLocal(userId: string, name: string, value: unknown): void {
  try {
    localStorage.setItem(storageKey(userId, name), JSON.stringify(value))
  } catch {
    // 隐私模式或配额满：配置不落盘不影响本次使用。
  }
}

export function AvatarPage({
  userId,
  locations,
}: {
  userId: string
  locations: Location[]
}) {
  const [lookId, setLookId] = useState<string>(() =>
    readLocal<string>(userId, 'look', PRESET_LOOKS[0].id),
  )
  const [view, setView] = useState<ViewAngle>('front')
  const [resetSignal, setResetSignal] = useState(0)
  const [fullscreen, setFullscreen] = useState(false)

  const [garments, setGarments] = useState<Garment[]>([])
  const [loadingCloset, setLoadingCloset] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<ClosetFilter>('all')

  const [weather, setWeather] = useState<{ temperature_c: number; source: string } | null>(null)
  const [weatherError, setWeatherError] = useState<string | null>(null)
  const [activity, setActivity] = useState<string>(ACTIVITY_TAGS[0])

  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [saveMessage, setSaveMessage] = useState<string | null>(null)

  const look = presetById(lookId) ?? PRESET_LOOKS[0]
  const { visuals } = useGarmentVisuals(garments)

  useEffect(() => writeLocal(userId, 'look', lookId), [userId, lookId])

  useEffect(() => {
    let cancelled = false
    setLoadingCloset(true)
    listGarments()
      .then((own) => {
        if (!cancelled) setGarments(own)
      })
      .catch((err) => {
        if (!cancelled) setError(describeError(err))
      })
      .finally(() => {
        if (!cancelled) setLoadingCloset(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  // 天气复用现有接口；失败只提示，不伪造数据。
  useEffect(() => {
    const location = locations.find((item) => item.is_current) ?? locations[0]
    if (!location) return
    let cancelled = false
    fetchLocationWeather(location.id)
      .then((data) => {
        if (!cancelled) {
          setWeather({ temperature_c: data.weather.temperature_c, source: data.weather.source })
          setWeatherError(null)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setWeather(null)
          setWeatherError('该地点未关联坐标，无法获取天气')
        }
      })
    return () => {
      cancelled = true
    }
  }, [locations])

  /** 造型与衣橱类别的近似对应：用于展示「这套造型覆盖哪些类别」。 */
  const coveredLabels = useMemo(
    () => look.covers.map((category) => CATEGORY_LABELS[category]),
    [look],
  )

  /** 衣橱里能对应到该造型类别的衣物数量（仅作展示参考）。 */
  const matchedCount = useMemo(
    () => garments.filter((garment) => (look.covers as readonly string[]).includes(garment.category)).length,
    [garments, look],
  )

  /** 保存计划时用的真实衣物：按造型覆盖的类别取每类第一件（仅在当前地点）。 */
  const planGarmentIds = useMemo(() => {
    const location = locations.find((item) => item.is_current) ?? locations[0]
    const usable = garments.filter(
      (garment) =>
        (look.covers as readonly string[]).includes(garment.category) &&
        // 与推荐页一致：只取当前地点的衣物，避免把别处衣物当成本地可穿。
        (!location || garment.location_id === location.id),
    )
    return usable.slice(0, 5).map((garment) => garment.id)
  }, [garments, look, locations])

  const visible = garments.filter((garment) =>
    filter === 'all' ? true : garment.category === filter,
  )
  const visibleVisuals = visible.map((garment) => ({
    garment,
    photoUrl: visuals.find((visual) => visual.garment.id === garment.id)?.photoUrl ?? null,
  }))

  async function saveAsPlan() {
    const location = locations.find((item) => item.is_current) ?? locations[0]
    if (!location) {
      setSaveState('error')
      setSaveMessage('还没有地点，无法保存穿搭计划。')
      return
    }
    // 只保存真实衣物：预设造型不写进计划，避免把展示模型当成用户衣物。
    // 只取当前地点的衣物：别处的衣物不能当作今天可穿的搭配。
    if (planGarmentIds.length === 0) {
      setSaveState('error')
      setSaveMessage('这个造型对应的类别里还没有当前地点的衣物，无法保存为计划。')
      return
    }
    setSaveState('saving')
    try {
      await createPlan({
        date: todayIso(),
        location_id: location.id,
        activity_tag: activity,
        garment_ids: planGarmentIds,
        reason: `参考预设造型「${look.name}」保存的搭配`,
      })
      setSaveState('saved')
      setSaveMessage('已保存为今日穿搭计划（未计为实际穿着），可在「每日穿搭」里继续编辑。')
    } catch (err) {
      setSaveState('error')
      setSaveMessage(describeError(err))
    }
  }

  if (loadingCloset) return <Loading label="正在读取衣橱…" />

  return (
    <section className={fullscreen ? 'avatar-page fullscreen' : 'avatar-page'}>
      <ErrorBanner message={error} />

      <div className="avatar-layout">
        {/* ---------- 左：形象与造型信息 ---------- */}
        <aside className="avatar-side">
          <p className="avatar-eyebrow">My Style</p>
          <div className="avatar-owner">
            <div className="avatar-monogram">{userId.slice(0, 1).toUpperCase()}</div>
            <div>
              <h2 className="serif">{look.name}</h2>
              <p className="muted">{look.label} · {activity}</p>
            </div>
          </div>

          <div className="avatar-info-grid">
            <div>
              <span className="avatar-label">预设造型</span>
              <div className="chip-row">
                {PRESET_LOOKS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className={preset.id === look.id ? 'chip active' : 'chip'}
                    onClick={() => {
                      setLookId(preset.id)
                      setSaveState('idle')
                      setSaveMessage(null)
                    }}
                  >
                    {preset.name}
                  </button>
                ))}
              </div>
              <p className="muted avatar-look-label">{look.includes.join(' · ')}</p>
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
              <span className="avatar-label">场合</span>
              <div className="chip-row">
                {ACTIVITY_TAGS.map((tag) => (
                  <button
                    key={tag}
                    type="button"
                    className={activity === tag ? 'chip active' : 'chip'}
                    onClick={() => setActivity(tag)}
                  >
                    {tag}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="avatar-label">温度适配</span>
              <p className="muted">
                {weather ? `${weather.temperature_c}°C（${weather.source}）` : weatherError ?? '暂无天气数据'}
              </p>
            </div>

            <div>
              <span className="avatar-label">与你衣橱的关系</span>
              <p className="muted">
                该造型对应 {coveredLabels.join(' / ')}，你的衣橱里有 {matchedCount} 件同类衣物。
                预设造型只用于视觉参考，不会自动替换成你的真实衣物。
              </p>
            </div>
          </div>

          <div className="row-actions">
            <button
              type="button"
              className="primary"
              onClick={() => void saveAsPlan()}
              disabled={saveState === 'saving'}
            >
              {saveState === 'saving' ? '保存中…' : '保存同类搭配为计划'}
            </button>
            <button type="button" className="secondary" onClick={() => setResetSignal((n) => n + 1)}>
              重置视角
            </button>
          </div>
          {saveMessage ? (
            <p className={saveState === 'error' ? 'error-text' : 'notice'}>{saveMessage}</p>
          ) : null}
        </aside>

        {/* ---------- 中：3D 形象 ---------- */}
        <div className="avatar-main">
          <div className="avatar-canvas-shell">
            <AvatarStage look={look} view={view} resetSignal={resetSignal} fullscreen={fullscreen} />
            <div className="avatar-view-controls">
              <button type="button" className="chip" onClick={() => setResetSignal((n) => n + 1)}>
                重置
              </button>
              <button type="button" className="chip" onClick={() => setFullscreen((v) => !v)}>
                {fullscreen ? '退出全屏' : '全屏'}
              </button>
            </div>
          </div>
          <p className="avatar-hint">{PRESET_FRAME_HINT}</p>
          <p className="avatar-disclaimer">
            当前展示的是<strong>预设造型</strong>：每个造型是一套完整角色模型，切换造型即整套替换，
            不是单件服装自由换装。3D 资产为 {look.source.license}（{look.source.author}）。
            你的真实衣物仍以照片形式展示，未被重建为 3D 模型。
          </p>
        </div>

        {/* ---------- 右：造型构成 ---------- */}
        <aside className="avatar-composition">
          <h3 className="serif">Look Composition</h3>
          <ul className="composition-list">
            {look.includes.map((item, index) => (
              <li key={item} className="composition-row">
                <div className="composition-thumb">
                  <span className="composition-index">{String(index + 1).padStart(2, '0')}</span>
                </div>
                <div className="composition-body">
                  <span className="avatar-label">{item}</span>
                  <strong>{look.name}</strong>
                  <span className="muted">预设造型的一部分</span>
                </div>
              </li>
            ))}
          </ul>

          <p className="avatar-label">造型来源</p>
          <p className="muted avatar-source">
            {look.source.author} · {look.source.license} ·{' '}
            <a href={look.source.url} target="_blank" rel="noreferrer">
              来源链接
            </a>
          </p>

          <p className="avatar-label">其他预设</p>
          <ul className="preset-list">
            {PRESET_LOOKS.filter((preset) => preset.id !== look.id).map((preset) => (
              <li key={preset.id}>
                <button
                  type="button"
                  className="preset-option"
                  onClick={() => {
                    setLookId(preset.id)
                    setSaveState('idle')
                    setSaveMessage(null)
                  }}
                >
                  <span>{preset.name}</span>
                  <span className="muted">{preset.includes.join(' · ')}</span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
      </div>

      {/* ---------- 底部：My Closet ---------- */}
      <div className="closet-section">
        <div className="row-between">
          <h3 className="serif">My Closet</h3>
          <div className="chip-row">
            {CLOSET_FILTERS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={filter === item.key ? 'chip active' : 'chip'}
                onClick={() => setFilter(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        {garments.length === 0 ? (
          <div className="empty">
            你的衣橱还是空的。先到「添加衣物」上传几件真实衣物，再回来对照造型。
          </div>
        ) : visibleVisuals.length === 0 ? (
          <div className="empty">这个类别下暂时没有衣物。</div>
        ) : (
          <ul className="closet-strip">
            {visibleVisuals.map(({ garment, photoUrl }) => {
              const covered = look.covers.includes(garment.category as PresetLook['covers'][number])
              return (
                <li key={garment.id}>
                  <div className={covered ? 'closet-item matched' : 'closet-item'}>
                    <span className="closet-photo">
                      {photoUrl ? (
                        <img src={photoUrl} alt={garment.name} loading="lazy" />
                      ) : (
                        <span className="photo-placeholder">{categoryInitial(garment.category)}</span>
                      )}
                      {covered ? <span className="closet-note">同类</span> : null}
                    </span>
                    <span className="closet-name">{garment.name}</span>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
        <p className="muted">
          标注「同类」的衣物属于当前造型覆盖的类别；点击 3D 舞台可自由旋转观察。
        </p>
      </div>
    </section>
  )
}

function todayIso(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - offset).toISOString().slice(0, 10)
}
