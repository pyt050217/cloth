import { useEffect, useState } from 'react'
import { listGarments } from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import {
  CATEGORY_LABELS,
  WASH_LABELS,
  type Category,
  type Garment,
  type WashStatus,
} from '../types'

function GarmentCard({ garment }: { garment: Garment }) {
  const [photoUrl, setPhotoUrl] = useState<string | null>(null)
  const [photoFailed, setPhotoFailed] = useState(false)

  useEffect(() => {
    let cancelled = false
    setPhotoUrl(null)
    setPhotoFailed(false)
    fetch(`/api/garments/${garment.id}/photos`, { credentials: 'include' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: { photos?: { url: string }[] } | null) => {
        if (cancelled) return
        const first = data?.photos?.[0]
        if (first) setPhotoUrl(first.url)
      })
      .catch(() => {
        if (!cancelled) setPhotoFailed(true)
      })
    return () => {
      cancelled = true
    }
  }, [garment.id])

  return (
    <li className="garment-card">
      <div className="garment-photo">
        {photoUrl && !photoFailed ? (
          <img
            src={photoUrl}
            alt={garment.name}
            loading="lazy"
            onError={() => setPhotoFailed(true)}
          />
        ) : (
          <span className="photo-placeholder">
            {photoUrl ? '图片读取失败' : '无照片'}
          </span>
        )}
      </div>
      <div className="garment-meta">
        <strong>{garment.name}</strong>
        <span className="muted">
          {CATEGORY_LABELS[garment.category as Category] ?? garment.category}
          {garment.color ? ` · ${garment.color}` : ''}
          {garment.warmth_level ? ` · 保暖 ${garment.warmth_level}` : ''}
        </span>
        <span
          className={
            garment.wash_status === 'needs_wash'
              ? 'badge badge-warn'
              : 'badge badge-ok'
          }
        >
          {WASH_LABELS[garment.wash_status as WashStatus] ?? garment.wash_status}
        </span>
      </div>
    </li>
  )
}

export function WardrobePage({
  refreshKey,
  onQuickAdd,
}: {
  refreshKey: number
  onQuickAdd?: () => void
}) {
  const [garments, setGarments] = useState<Garment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      setGarments(await listGarments())
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取衣橱失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // refreshKey 变化表示刚建过衣物，需要重新拉一次。
  }, [refreshKey])

  if (loading) return <Loading label="正在读取衣橱…" />

  return (
    <section className="stack">
      <div className="row-between">
        <h2>我的衣橱</h2>
        <div className="row-actions">
          {onQuickAdd ? (
            <button type="button" className="primary" onClick={onQuickAdd}>
              添加衣物
            </button>
          ) : null}
          <button type="button" className="secondary" onClick={() => void load()}>
            刷新
          </button>
        </div>
      </div>

      <ErrorBanner message={error} onRetry={() => void load()} />

      {garments.length === 0 ? (
        <Empty>衣橱还是空的。先去「添加衣物」上传一件吧。</Empty>
      ) : (
        <ul className="garment-grid">
          {garments.map((garment) => (
            <GarmentCard key={garment.id} garment={garment} />
          ))}
        </ul>
      )}
    </section>
  )
}
