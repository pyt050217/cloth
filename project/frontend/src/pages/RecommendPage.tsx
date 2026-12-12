import { useEffect, useState } from 'react'
import {
  describeError,
  generateOutfits,
  listGarmentPhotos,
  listGarments,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import {
  ACTIVITY_TAGS,
  CATEGORY_LABELS,
  type Category,
  type Garment,
  type GenerateResult,
  type Location,
} from '../types'

export function RecommendPage({ locations }: { locations: Location[] }) {
  const [locationId, setLocationId] = useState(
    locations.find((item) => item.is_current)?.id ?? locations[0]?.id ?? '',
  )
  const [activity, setActivity] = useState<string>(ACTIVITY_TAGS[0])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<GenerateResult | null>(null)
  const [garments, setGarments] = useState<Garment[]>([])
  const [photoUrls, setPhotoUrls] = useState<Record<string, string>>({})
  const [elapsed, setElapsed] = useState<number | null>(null)

  useEffect(() => {
    if (locationId) return
    const fallback = locations.find((item) => item.is_current) ?? locations[0]
    if (fallback) setLocationId(fallback.id)
  }, [locations, locationId])

  async function loadGarments() {
    try {
      const own = await listGarments()
      setGarments(own)
      // 每件衣物取第一张照片；失败只是不显示图，不影响推荐本身。
      const entries = await Promise.all(
        own.map(async (garment) => {
          try {
            const photos = await listGarmentPhotos(garment.id)
            return photos[0] ? [garment.id, photos[0].url] : null
          } catch {
            return null
          }
        }),
      )
      const next: Record<string, string> = {}
      for (const entry of entries) if (entry) next[entry[0]] = entry[1]
      setPhotoUrls(next)
    } catch {
      // 名称/图片只是展示增强；失败不影响推荐结果本身。
    }
  }

  useEffect(() => {
    void loadGarments()
  }, [])

  const byId = new Map(garments.map((garment) => [garment.id, garment]))

  async function generate() {
    if (!locationId) {
      setError('请先选择地点')
      return
    }
    setBusy(true)
    setError(null)
    setResult(null)
    setElapsed(null)
    const started = performance.now()
    try {
      const generated = await generateOutfits(locationId, activity)
      setResult(generated)
      setElapsed(Math.round(performance.now() - started) / 1000)
    } catch (err) {
      setError(describeError(err))
    } finally {
      setBusy(false)
    }
  }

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

          {result.weather ? (
            <p className="muted">
              天气：{result.weather.temperature_c}°C，体感{' '}
              {result.weather.apparent_temperature_c}°C，降水{' '}
              {result.weather.precipitation_mm} mm
              {result.weather.source ? `（${result.weather.source}）` : ''}
            </p>
          ) : (
            <p className="notice">
              天气暂不可用，本次推荐只依据活动与衣物，未使用任何天气数据。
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
                  <h3>方案 {index + 1}</h3>
                  <ul className="look-items">
                    {look.items.map((item) => {
                      const garment = byId.get(item.garment_id)
                      const photo = photoUrls[item.garment_id]
                      return (
                        <li key={item.garment_id} className="look-item">
                          {photo ? (
                            <img
                              className="look-thumb"
                              src={photo}
                              alt={garment?.name ?? '衣物照片'}
                              loading="lazy"
                            />
                          ) : (
                            <span className="look-thumb look-thumb-empty" />
                          )}
                          <span className="look-category">
                            {CATEGORY_LABELS[item.category as Category] ??
                              item.category}
                          </span>
                          <span>{garment?.name ?? '（衣橱中未找到）'}</span>
                          {garment?.color ? (
                            <span className="muted">{garment.color}</span>
                          ) : null}
                        </li>
                      )
                    })}
                  </ul>
                  <p className="reason">{look.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </section>
  )
}
