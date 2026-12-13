import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ApiError,
  describeError,
  fetchCoordinateWeather,
  fetchLocationWeather,
  generateOutfits,
  listGarments,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import { useGarmentVisuals, categoryInitial } from '../hooks/useGarmentVisuals'
import {
  ACTIVITY_TAGS,
  CATEGORY_LABELS,
  WEATHER_CONDITIONS,
  type Category,
  type Garment,
  type GenerateResult,
  type Location,
  type ManualWeather,
} from '../types'

interface AutoWeather {
  temperature_c: number
  apparent_temperature_c: number
  precipitation_mm: number
  wind_speed_kmh: number
  weather_code: number
  precipitation_probability: number
  source: string
  fetched_at: string | null
}

type WeatherMode = 'auto' | 'manual'

const EMPTY_MANUAL = {
  temperature: '',
  condition: '晴',
  apparent: '',
  wind: '',
  precipitation: '',
}

export function RecommendPage({ locations }: { locations: Location[] }) {
  const [locationId, setLocationId] = useState(
    locations.find((item) => item.is_current)?.id ?? locations[0]?.id ?? '',
  )
  const [activity, setActivity] = useState<string>(ACTIVITY_TAGS[0])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<GenerateResult | null>(null)
  const [garments, setGarments] = useState<Garment[]>([])
  const [elapsed, setElapsed] = useState<number | null>(null)

  const [weatherMode, setWeatherMode] = useState<WeatherMode>('auto')
  const [autoWeather, setAutoWeather] = useState<AutoWeather | null>(null)
  const [autoStatus, setAutoStatus] = useState<'idle' | 'loading' | 'ok' | 'failed'>(
    'idle',
  )
  const [autoError, setAutoError] = useState<string | null>(null)
  const [manual, setManual] = useState(EMPTY_MANUAL)

  useEffect(() => {
    if (locationId) return
    const fallback = locations.find((item) => item.is_current) ?? locations[0]
    if (fallback) setLocationId(fallback.id)
  }, [locations, locationId])

  async function loadGarments() {
    try {
      setGarments(await listGarments())
    } catch {
      // 名称/图片只是展示增强；失败不影响推荐结果本身。
    }
  }

  // 选中地点变化时**立即清空**上一地点的天气，再取新地点的天气；
  // 用请求序号防止旧请求的迟到响应覆盖新结果（切换地点必须重新获取）。
  const weatherRequest = useRef(0)

  const loadWeatherForLocation = useCallback(async (id: string) => {
    const ticket = ++weatherRequest.current
    setAutoStatus('loading')
    setAutoError(null)
    setAutoWeather(null)
    try {
      const data = await fetchLocationWeather(id)
      if (ticket !== weatherRequest.current) return
      setAutoWeather(data.weather)
      setAutoStatus('ok')
    } catch (err) {
      if (ticket !== weatherRequest.current) return
      setAutoStatus('failed')
      if (err instanceof ApiError && err.status === 404) {
        setAutoError('地点不存在')
      } else if (
        err instanceof ApiError &&
        Array.isArray((err.details as { missing?: unknown })?.missing)
      ) {
        setAutoError('该地点未设置经纬度，无法自动获取天气。请补充地点坐标，或切换到「手动输入」。')
      } else if (err instanceof ApiError && err.status === 503) {
        setAutoError('天气服务暂时不可用，请稍后重试')
      } else {
        setAutoError(describeError(err))
      }
    }
  }, [])

  useEffect(() => {
    if (!locationId) return
    void loadWeatherForLocation(locationId)
  }, [locationId, loadWeatherForLocation])

  // 当前位置：授权后按浏览器坐标**临时**取天气，不写入数据库。
  const [geoStatus, setGeoStatus] = useState<'idle' | 'loading' | 'denied' | 'error'>(
    'idle',
  )

  const useCurrentLocation = useCallback(() => {
    if (!('geolocation' in navigator)) {
      setGeoStatus('error')
      return
    }
    setGeoStatus('loading')
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        try {
          const ticket = ++weatherRequest.current
          const data = await fetchCoordinateWeather(
            position.coords.latitude,
            position.coords.longitude,
          )
          if (ticket !== weatherRequest.current) return
          setAutoWeather(data.weather)
          setAutoStatus('ok')
          setAutoError(null)
          setGeoStatus('idle')
        } catch (err) {
          setGeoStatus('error')
          setAutoStatus('failed')
          setAutoError(describeError(err))
        }
      },
      (geoError) => {
        // 用户拒绝或定位失败都不卡页面；手动天气仍然可用。
        setGeoStatus(geoError.code === geoError.PERMISSION_DENIED ? 'denied' : 'error')
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 5 * 60 * 1000 },
    )
  }, [])

  useEffect(() => {
    void loadGarments()
  }, [])

  const { visuals } = useGarmentVisuals(garments)
  const byId = new Map(garments.map((garment) => [garment.id, garment]))
  const photoById = new Map(
    visuals.map((visual) => [visual.garment.id, visual.photoUrl]),
  )

  function buildManualWeather(): ManualWeather | null | 'invalid' {
    const temp = Number(manual.temperature.replace(',', '.'))
    if (manual.temperature.trim() === '' || Number.isNaN(temp)) return 'invalid'
    const payload: ManualWeather = {
      temperature_c: temp,
      condition: manual.condition,
    }
    const apparent = Number(manual.apparent.replace(',', '.'))
    if (manual.apparent.trim() !== '' && !Number.isNaN(apparent)) {
      payload.apparent_temperature_c = apparent
    }
    const wind = Number(manual.wind.replace(',', '.'))
    if (manual.wind.trim() !== '' && !Number.isNaN(wind)) {
      payload.wind_speed_kmh = wind
    }
    const precipitation = Number(manual.precipitation.replace(',', '.'))
    if (manual.precipitation.trim() !== '' && !Number.isNaN(precipitation)) {
      payload.precipitation_mm = precipitation
    }
    return payload
  }

  async function generate() {
    if (!locationId) {
      setError('请先选择地点')
      return
    }
    let manualWeather: ManualWeather | undefined
    if (weatherMode === 'manual') {
      const built = buildManualWeather()
      if (built === 'invalid') {
        setError('手动天气需要填写有效的温度')
        return
      }
      if (built) manualWeather = built
    }
    setBusy(true)
    setError(null)
    setResult(null)
    setElapsed(null)
    const started = performance.now()
    try {
      const generated = await generateOutfits(locationId, activity, manualWeather)
      setResult(generated)
      setElapsed(Math.round(performance.now() - started) / 1000)
    } catch (err) {
      setError(describeError(err))
    } finally {
      setBusy(false)
    }
  }

  const displayedWeather = result?.weather ?? null

  return (
    <section className="stack">
      <h2>今日推荐</h2>

      <div className="card stack">
        <label className="field">
          <span>地点</span>
          <select
            value={locationId}
            onChange={(event) => setLocationId(event.target.value)}
            disabled={busy}
          >
            {locations.map((location) => (
              <option key={location.id} value={location.id}>
                {location.name}
                {location.city ? `（${location.city}）` : ''}
              </option>
            ))}
          </select>
        </label>

        <div className="field">
          <span>活动场景</span>
          <div className="chip-row">
            {ACTIVITY_TAGS.map((tag) => (
              <button
                key={tag}
                type="button"
                className={activity === tag ? 'chip active' : 'chip'}
                onClick={() => setActivity(tag)}
                disabled={busy}
              >
                {tag}
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <span>天气</span>
          <div className="mode-tabs">
            <button
              type="button"
              className={weatherMode === 'auto' ? 'chip active' : 'chip'}
              onClick={() => setWeatherMode('auto')}
              disabled={busy}
            >
              自动天气
            </button>
            <button
              type="button"
              className={weatherMode === 'manual' ? 'chip active' : 'chip'}
              onClick={() => setWeatherMode('manual')}
              disabled={busy}
            >
              手动输入
            </button>
          </div>

          {weatherMode === 'auto' ? (
            <div className="weather-box stack">
              {autoStatus === 'loading' ? <p className="muted">正在获取天气…</p> : null}
              {autoStatus === 'ok' && autoWeather ? (
                <>
                  <p>
                    {autoWeather.temperature_c}°C · 体感{' '}
                    {autoWeather.apparent_temperature_c}°C ·{' '}
                    {describeCode(autoWeather.weather_code)}
                    {autoWeather.precipitation_mm > 0
                      ? ` · 降水 ${autoWeather.precipitation_mm} mm`
                      : ''}
                    {autoWeather.wind_speed_kmh > 0
                      ? ` · 风速 ${autoWeather.wind_speed_kmh} km/h`
                      : ''}
                  </p>
                  <p className="muted">
                    来源：{autoWeather.source}
                    {autoWeather.fetched_at
                      ? ` · 获取时间：${formatTime(autoWeather.fetched_at)}`
                      : ''}
                  </p>
                </>
              ) : null}
              {autoStatus === 'failed' ? (
                <p className="notice">
                  自动天气获取失败（{autoError ?? '未知原因'}）。可切换到「手动输入」，
                  或使用当前位置重试；本次推荐不会使用任何伪造的天气。
                </p>
              ) : null}
              <div className="row-actions">
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    if (locationId) void loadWeatherForLocation(locationId)
                  }}
                  disabled={busy || autoStatus === 'loading' || !locationId}
                >
                  重新获取天气
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={useCurrentLocation}
                  disabled={busy || geoStatus === 'loading'}
                >
                  {geoStatus === 'loading' ? '正在定位…' : '使用当前位置'}
                </button>
              </div>
              {geoStatus === 'denied' ? (
                <p className="muted">已取消定位授权，可继续使用地点天气或手动输入。</p>
              ) : null}
              {geoStatus === 'error' ? (
                <p className="muted">
                  无法获取当前位置（可能未授权、非 HTTPS，或设备不支持）。可继续使用地点天气或手动输入。
                </p>
              ) : null}
            </div>
          ) : (
            <div className="stack">
              <p className="muted">
                手动天气只作用于本次生成，不会保存；温度与天气情况必填。
              </p>
              <div className="manual-grid">
                <label className="field">
                  <span>温度（°C）*</span>
                  <input
                    value={manual.temperature}
                    onChange={(event) =>
                      setManual({ ...manual, temperature: event.target.value })
                    }
                    inputMode="decimal"
                    placeholder="例如：12"
                  />
                </label>
                <label className="field">
                  <span>天气情况 *</span>
                  <select
                    value={manual.condition}
                    onChange={(event) =>
                      setManual({ ...manual, condition: event.target.value })
                    }
                  >
                    {WEATHER_CONDITIONS.map((condition) => (
                      <option key={condition} value={condition}>
                        {condition}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>体感温度（可选）</span>
                  <input
                    value={manual.apparent}
                    onChange={(event) =>
                      setManual({ ...manual, apparent: event.target.value })
                    }
                    inputMode="decimal"
                  />
                </label>
                <label className="field">
                  <span>风速 km/h（可选）</span>
                  <input
                    value={manual.wind}
                    onChange={(event) =>
                      setManual({ ...manual, wind: event.target.value })
                    }
                    inputMode="decimal"
                  />
                </label>
                <label className="field">
                  <span>降水 mm（可选）</span>
                  <input
                    value={manual.precipitation}
                    onChange={(event) =>
                      setManual({ ...manual, precipitation: event.target.value })
                    }
                    inputMode="decimal"
                  />
                </label>
              </div>
            </div>
          )}
        </div>

        <button
          type="button"
          className="primary"
          onClick={() => void generate()}
          disabled={busy || locations.length === 0}
        >
          {busy ? '正在生成…' : '生成穿搭'}
        </button>

        {busy ? (
          <Loading label="真实 DeepSeek 正在生成，通常 5–30 秒，请勿关闭页面…" />
        ) : null}
      </div>

      <ErrorBanner message={error} onRetry={() => void generate()} />

      {result ? (
        <div className="stack">
          {elapsed !== null ? (
            <p className="muted">本次生成耗时约 {elapsed.toFixed(1)} 秒。</p>
          ) : null}

          {displayedWeather ? (
            <p className="muted">
              本次推荐使用天气：{displayedWeather.temperature_c}°C
              {displayedWeather.source === 'manual' ? '（手动输入）' : ''}
              {displayedWeather.source && displayedWeather.source !== 'manual'
                ? `（${displayedWeather.source}）`
                : ''}
            </p>
          ) : (
            <p className="notice">
              本次推荐未使用天气数据（天气不可用），只依据活动与衣物。
            </p>
          )}

          {result.insufficient_note ? (
            <p className="notice">{result.insufficient_note}</p>
          ) : null}

          {result.looks.length === 0 ? (
            <Empty>这次没有生成可用的穿搭，请稍后重试。</Empty>
          ) : (
            <ul className="look-list">
              {result.looks.map((look, index) => (
                <li key={index} className="card look-card">
                  <div className="look-card-head">
                    <h3>方案 {index + 1}</h3>
                    <p className="look-reason">{look.reason}</p>
                  </div>
                  <ul className="look-photo-grid">
                    {look.items.map((item) => {
                      const garment = byId.get(item.garment_id)
                      const photo = photoById.get(item.garment_id) ?? null
                      return (
                        <li key={item.garment_id} className="look-photo-item">
                          <div className="look-photo-frame">
                            {photo ? (
                              <img
                                src={photo}
                                alt={garment?.name ?? '衣物照片'}
                                loading="lazy"
                              />
                            ) : (
                              <span className="photo-placeholder">
                                {categoryInitial(item.category)}
                              </span>
                            )}
                          </div>
                          <div className="look-photo-meta">
                            <span className="badge badge-soft">
                              {CATEGORY_LABELS[item.category as Category] ??
                                item.category}
                            </span>
                            {garment?.color ? (
                              <span className="badge badge-soft">{garment.color}</span>
                            ) : null}
                            {garment?.warmth_level ? (
                              <span className="badge badge-soft">
                                保暖 {garment.warmth_level}
                              </span>
                            ) : null}
                          </div>
                          <span className="look-photo-name">
                            {garment?.name ?? '（衣橱中未找到）'}
                          </span>
                        </li>
                      )
                    })}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </section>
  )
}

const CODE_LABELS: Record<number, string> = {
  0: '晴',
  1: '大部晴朗',
  2: '多云',
  3: '阴',
  45: '雾',
  48: '雾凇',
  51: '小毛毛雨',
  53: '毛毛雨',
  55: '强毛毛雨',
  61: '小雨',
  63: '中雨',
  65: '大雨',
  71: '小雪',
  73: '中雪',
  75: '大雪',
  80: '小阵雨',
  81: '阵雨',
  82: '强阵雨',
  95: '雷雨',
  96: '雷雨伴冰雹',
  99: '强雷雨伴冰雹',
}

function describeCode(code: number): string {
  return CODE_LABELS[code] ?? `天气代码 ${code}`
}

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString()
}
