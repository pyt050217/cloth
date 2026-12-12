import { useEffect, useState } from 'react'
import {
  deleteGarment,
  describeError,
  garmentSummary,
  listGarments,
  updateGarmentPrice,
  updateWashStatus,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import {
  CATEGORY_LABELS,
  WASH_LABELS,
  type Category,
  type Garment,
  type GarmentStat,
  type WashStatus,
} from '../types'

function GarmentCard({
  garment,
  stat,
  onDelete,
  onPriceSaved,
  onWashChanged,
  deleting,
}: {
  garment: Garment
  stat?: GarmentStat
  onDelete: (garment: Garment) => void
  onPriceSaved: () => void
  onWashChanged: () => void
  deleting: boolean
}) {
  const [washBusy, setWashBusy] = useState(false)
  const [washError, setWashError] = useState<string | null>(null)

  async function toggleWash() {
    setWashBusy(true)
    setWashError(null)
    const next = garment.wash_status === 'available' ? 'needs_wash' : 'available'
    try {
      await updateWashStatus(garment.id, next, garment.wash_state_version)
      onWashChanged()
    } catch (err) {
      setWashError(describeError(err))
    } finally {
      setWashBusy(false)
    }
  }
  const [editingPrice, setEditingPrice] = useState(false)
  const [priceInput, setPriceInput] = useState(
    garment.price_cents === null ? '' : (garment.price_cents / 100).toFixed(2),
  )
  const [priceError, setPriceError] = useState<string | null>(null)
  const [savingPrice, setSavingPrice] = useState(false)

  async function savePrice() {
    const text = priceInput.trim().replace(',', '.')
    if (text !== '' && !/^\d+(\.\d{1,2})?$/.test(text)) {
      setPriceError('价格必须是非负数字，最多两位小数')
      return
    }
    setSavingPrice(true)
    setPriceError(null)
    try {
      await updateGarmentPrice(
        garment.id,
        text === '' ? null : Math.round(Number(text) * 100),
      )
      setEditingPrice(false)
      onPriceSaved()
    } catch (err) {
      setPriceError(describeError(err))
    } finally {
      setSavingPrice(false)
    }
  }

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
        <div className="row-actions">
          <span
            className={
              garment.wash_status === 'needs_wash'
                ? 'badge badge-warn'
                : 'badge badge-ok'
            }
          >
            {WASH_LABELS[garment.wash_status as WashStatus] ?? garment.wash_status}
          </span>
          <button
            type="button"
            className="link-button"
            onClick={() => void toggleWash()}
            disabled={washBusy}
          >
            {washBusy ? '切换中…' : garment.wash_status === 'available' ? '标记待洗' : '标记干净'}
          </button>
        </div>
        {washError ? <span className="error-text">{washError}</span> : null}

        <div className="price-line">
          {editingPrice ? (
            <div className="row-actions">
              <input
                className="price-input"
                value={priceInput}
                onChange={(event) => setPriceInput(event.target.value)}
                placeholder="元"
                inputMode="decimal"
              />
              <button
                type="button"
                className="link-button"
                onClick={() => void savePrice()}
                disabled={savingPrice}
              >
                {savingPrice ? '保存中…' : '保存'}
              </button>
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setEditingPrice(false)
                  setPriceError(null)
                }}
                disabled={savingPrice}
              >
                取消
              </button>
            </div>
          ) : (
            <button
              type="button"
              className="link-button"
              onClick={() => setEditingPrice(true)}
            >
              {garment.price_cents === null
                ? '待填写价格'
                : `¥${(garment.price_cents / 100).toFixed(2)}`}
              <span className="muted"> · 修改</span>
            </button>
          )}
          {priceError ? <span className="error-text">{priceError}</span> : null}
        </div>

        {stat ? (
          <span className="muted wear-line">
            穿着 {stat.wear_days} 天
            {stat.cpw !== null
              ? ` · CPW ¥${stat.cpw}`
              : stat.cpw_reason === 'no_price'
                ? ' · CPW 待填价格'
                : ' · CPW 尚未穿着'}
            {stat.last_worn ? ` · 最近 ${stat.last_worn}` : ''}
          </span>
        ) : null}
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
  const [stats, setStats] = useState<Record<string, GarmentStat>>({})
  const [pending, setPending] = useState<Garment | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const [own, summary] = await Promise.all([listGarments(), garmentSummary()])
      setGarments(own)
      setStats(
        Object.fromEntries(summary.items.map((item) => [item.garment_id, item])),
      )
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
              stat={stats[garment.id]}
              onPriceSaved={() => void load()}
              onWashChanged={() => void load()}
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
