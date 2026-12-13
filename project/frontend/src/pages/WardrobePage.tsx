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
import { useGarmentVisuals, categoryInitial } from '../hooks/useGarmentVisuals'
import {
  CATEGORY_LABELS,
  WASH_LABELS,
  type Category,
  type Garment,
  type GarmentStat,
  type WashStatus,
} from '../types'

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
  const [detailId, setDetailId] = useState<string | null>(null)

  const { visuals, loadingPhotos } = useGarmentVisuals(garments)
  const detail = visuals.find((visual) => visual.garment.id === detailId) ?? null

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
      setGarments((current) => current.filter((g) => g.id !== target.id))
      setPending(null)
      setDetailId(null)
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
          {visuals.map(({ garment, photoUrl }) => {
            const stat = stats[garment.id]
            return (
              <li key={garment.id} className="garment-card">
                <button
                  type="button"
                  className="garment-photo"
                  onClick={() => setDetailId(garment.id)}
                  aria-label={`查看 ${garment.name} 的详情`}
                >
                  {photoUrl ? (
                    <img src={photoUrl} alt={garment.name} loading="lazy" />
                  ) : (
                    <span className="photo-placeholder">
                      {loadingPhotos ? '加载中…' : categoryInitial(garment.category)}
                    </span>
                  )}
                  {garment.wash_status === 'needs_wash' ? (
                    <span className="garment-badge">待洗</span>
                  ) : null}
                </button>
                <div className="garment-meta">
                  <strong>{garment.name}</strong>
                  <span className="garment-subline">
                    <span className="badge badge-soft">
                      {CATEGORY_LABELS[garment.category as Category] ?? garment.category}
                    </span>
                    {garment.color ? (
                      <span className="badge badge-soft">{garment.color}</span>
                    ) : null}
                  </span>
                  {stat ? (
                    <span className="muted wear-line">
                      穿着 {stat.wear_days} 天
                      {stat.cpw !== null ? ` · CPW ¥${stat.cpw}` : ''}
                    </span>
                  ) : null}
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {detail ? (
        <GarmentDetail
          visual={detail}
          stat={stats[detail.garment.id]}
          onClose={() => setDetailId(null)}
          onDelete={() => setPending(detail.garment)}
          onWashChanged={() => void load()}
          onPriceSaved={() => void load()}
          deleting={deletingId === detail.garment.id}
        />
      ) : null}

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

function GarmentDetail({
  visual,
  stat,
  onClose,
  onDelete,
  onWashChanged,
  onPriceSaved,
  deleting,
}: {
  visual: ReturnType<typeof useGarmentVisuals>['visuals'][number]
  stat?: GarmentStat
  onClose: () => void
  onDelete: () => void
  onWashChanged: () => void
  onPriceSaved: () => void
  deleting: boolean
}) {
  const { garment, photos } = visual
  const [active, setActive] = useState(0)
  const [washBusy, setWashBusy] = useState(false)
  const [washError, setWashError] = useState<string | null>(null)
  const [editingPrice, setEditingPrice] = useState(false)
  const [priceInput, setPriceInput] = useState(
    garment.price_cents === null ? '' : (garment.price_cents / 100).toFixed(2),
  )
  const [priceError, setPriceError] = useState<string | null>(null)
  const [savingPrice, setSavingPrice] = useState(false)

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

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card detail-card">
        <div className="row-between">
          <h3>{garment.name}</h3>
          <button type="button" className="link-button" onClick={onClose}>
            关闭
          </button>
        </div>

        <div className="detail-photos">
          {photos.length === 0 ? (
            <div className="detail-photo-main photo-placeholder">无照片</div>
          ) : (
            <img
              className="detail-photo-main"
              src={photos[Math.min(active, photos.length - 1)].url}
              alt={garment.name}
            />
          )}
          {photos.length > 1 ? (
            <div className="detail-thumbs">
              {photos.map((photo, index) => (
                <button
                  key={photo.id}
                  type="button"
                  className={index === active ? 'detail-thumb active' : 'detail-thumb'}
                  onClick={() => setActive(index)}
                >
                  <img src={photo.url} alt={`${garment.name} ${index + 1}`} />
                </button>
              ))}
            </div>
          ) : null}
        </div>

        <div className="chip-row">
          <span className="badge badge-soft">
            {CATEGORY_LABELS[garment.category as Category] ?? garment.category}
          </span>
          {garment.color ? <span className="badge badge-soft">{garment.color}</span> : null}
          {garment.warmth_level ? (
            <span className="badge badge-soft">保暖 {garment.warmth_level}</span>
          ) : null}
          {garment.style_tags.map((tag) => (
            <span key={tag} className="badge badge-soft">
              {tag}
            </span>
          ))}
          <span
            className={
              garment.wash_status === 'needs_wash' ? 'badge badge-warn' : 'badge badge-ok'
            }
          >
            {WASH_LABELS[garment.wash_status as WashStatus] ?? garment.wash_status}
          </span>
        </div>

        <div className="row-actions">
          <button
            type="button"
            className="secondary"
            onClick={() => void toggleWash()}
            disabled={washBusy}
          >
            {washBusy
              ? '切换中…'
              : garment.wash_status === 'available'
                ? '标记待洗'
                : '标记干净'}
          </button>
          {editingPrice ? (
            <>
              <input
                className="price-input"
                value={priceInput}
                onChange={(event) => setPriceInput(event.target.value)}
                placeholder="元"
                inputMode="decimal"
              />
              <button
                type="button"
                className="primary"
                onClick={() => void savePrice()}
                disabled={savingPrice}
              >
                {savingPrice ? '保存中…' : '保存价格'}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setEditingPrice(false)
                  setPriceError(null)
                }}
                disabled={savingPrice}
              >
                取消
              </button>
            </>
          ) : (
            <button
              type="button"
              className="secondary"
              onClick={() => setEditingPrice(true)}
            >
              {garment.price_cents === null
                ? '填写价格'
                : `价格 ¥${(garment.price_cents / 100).toFixed(2)}`}
            </button>
          )}
          <button
            type="button"
            className="danger"
            onClick={onDelete}
            disabled={deleting}
          >
            {deleting ? '删除中…' : '删除'}
          </button>
        </div>
        {washError ? <span className="error-text">{washError}</span> : null}
        {priceError ? <span className="error-text">{priceError}</span> : null}

        {stat ? (
          <p className="muted">
            穿着 {stat.wear_days} 天
            {stat.cpw !== null
              ? ` · 单次穿着成本 ¥${stat.cpw}`
              : stat.cpw_reason === 'no_price'
                ? ' · 填写价格后可计算单次成本'
                : ' · 尚未穿着'}
            {stat.last_worn ? ` · 最近 ${stat.last_worn}` : ''}
          </p>
        ) : null}
      </div>
    </div>
  )
}
