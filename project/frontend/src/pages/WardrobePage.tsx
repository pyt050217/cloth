import { useEffect, useState } from 'react'
import { deleteGarment, describeError, listGarments } from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import {
  CATEGORY_LABELS,
  WASH_LABELS,
  type Category,
  type Garment,
  type WashStatus,
} from '../types'

function GarmentCard({
  garment,
  onDelete,
  deleting,
}: {
  garment: Garment
  onDelete: (garment: Garment) => void
  deleting: boolean
}) {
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
        <button
          type="button"
          className="garment-delete"
          aria-label={`删除 ${garment.name}`}
          title="删除这件衣物"
          onClick={() => onDelete(garment)}
          disabled={deleting}
        >
          {deleting ? '删除中…' : '删除'}
        </button>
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
  const [pending, setPending] = useState<Garment | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      setGarments(await listGarments())
    } catch (err) {
      setError(describeError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // refreshKey 变化表示刚建过衣物，需要重新拉一次。
  }, [refreshKey])

  async function confirmDelete() {
    if (!pending || deletingId) return
    const target = pending
    setDeletingId(target.id)
    setDeleteError(null)
    try {
      await deleteGarment(target.id)
      // 成功后才从列表移除；失败时保留原数据与页面状态。
      setGarments((current) => current.filter((g) => g.id !== target.id))
      setPending(null)
    } catch (err) {
      setDeleteError(`删除「${target.name}」失败：${describeError(err)}`)
    } finally {
      setDeletingId(null)
    }
  }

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
      <ErrorBanner message={deleteError} />

      {garments.length === 0 ? (
        <Empty>衣橱还是空的。先去「添加衣物」上传一件吧。</Empty>
      ) : (
        <ul className="garment-grid">
          {garments.map((garment) => (
            <GarmentCard
              key={garment.id}
              garment={garment}
              onDelete={(target) => {
                setDeleteError(null)
                setPending(target)
              }}
              deleting={deletingId === garment.id}
            />
          ))}
        </ul>
      )}

      {pending ? (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>确认删除</h3>
            <p>
              确定要删除衣物「<strong>{pending.name}</strong>」吗？
              删除后它会从衣橱和推荐中消失，历史穿着记录仍会保留。
            </p>
            {deleteError ? <p className="error-text">{deleteError}</p> : null}
            <div className="row-actions">
              <button
                type="button"
                className="secondary"
                onClick={() => setPending(null)}
                disabled={deletingId !== null}
              >
                取消
              </button>
              <button
                type="button"
                className="danger"
                onClick={() => void confirmDelete()}
                disabled={deletingId !== null}
              >
                {deletingId ? '删除中…' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  )
}
