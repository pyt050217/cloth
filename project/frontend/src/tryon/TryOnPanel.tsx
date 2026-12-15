/**
 * 试穿面板：从真实衣橱选衣物，在个人形象上生成二维近似预览。
 *
 * 与左侧 3D 人体明确区分：
 * - 3D 人体可旋转，展示体型；
 * - 本面板是**正面二维图像变形**，不是三维布料仿真。
 *
 * 数据：只读取当前用户自己的衣物与照片（复用既有鉴权接口），
 * 计算全部在浏览器本地完成，不上传照片或身体参数。
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { createPlan, describeError, listGarments, listLocations } from '../api/client'
import { ErrorBanner } from '../components/Feedback'
import { useGarmentVisuals } from '../hooks/useGarmentVisuals'
import { ACTIVITY_TAGS, CATEGORY_LABELS, type Category, type Garment } from '../types'
import type { AvatarParams } from '../avatar/parametrics'
import { browserProvider } from './browserProvider'
import { isCategorySupported, type ManualCrop } from './provider'

const SUPPORTED: Category[] = ['top', 'bottom', 'dress']

interface SavedPreview {
  garmentId: string
  imageUrl: string
  provider: string
  elapsedMs: number
  at: string
}

/** 每个账户在本机的试穿结果（只存缩略图，可随时清除）。 */
function storageKey(userId: string): string {
  return `ai-wardrobe:tryon-previews:${userId}`
}

function readPreviews(userId: string): SavedPreview[] {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    if (!raw) return []
    const parsed = JSON.parse(raw) as SavedPreview[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function writePreviews(userId: string, previews: SavedPreview[]): void {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(previews))
  } catch {
    // 配额满时放弃保存缩略图，不影响本次使用。
  }
}

export function TryOnPanel({ userId, params }: { userId: string; params: AvatarParams }) {
  const [garments, setGarments] = useState<Garment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [category, setCategory] = useState<Category>('top')
  const [selected, setSelected] = useState<Garment | null>(null)
  const [busy, setBusy] = useState(false)
  const [preview, setPreview] = useState<SavedPreview | null>(null)
  const [previews, setPreviews] = useState<SavedPreview[]>(() => readPreviews(userId))
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [saveMessage, setSaveMessage] = useState<string | null>(null)
  /** 组合试穿：选中的下装（仅在选择上衣时可用）。 */
  const [bottom, setBottom] = useState<Garment | null>(null)
  /** 手动裁剪（归一化 0–1）；null 表示自动抠图。 */
  const [manualCrop, setManualCrop] = useState<ManualCrop | null>(null)
  const [cropDraft, setCropDraft] = useState<ManualCrop>({ x: 0.08, y: 0.08, width: 0.84, height: 0.84 })

  const { visuals } = useGarmentVisuals(garments)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    listGarments()
      .then((own) => {
        if (!cancelled) setGarments(own)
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

  const photoFor = (garment: Garment): string | null =>
    visuals.find((v) => v.garment.id === garment.id)?.photoUrl ?? null

  const visible = useMemo(
    () => garments.filter((g) => g.category === category),
    [garments, category],
  )

  const run = useCallback(async () => {
    if (!selected) return
    const photoUrl = photoFor(selected)
    if (!photoUrl) {
      setError('这件衣物还没有照片，无法试穿')
      return
    }
    if (!isCategorySupported(selected.category)) {
      setError(`「${CATEGORY_LABELS[selected.category as Category]}」暂不支持浏览器预览`)
      return
    }
    setBusy(true)
    setError(null)
    setPreview(null)
    setSaveState('idle')
    try {
      const result = await browserProvider.generate({
        garment: {
          id: selected.id,
          name: selected.name,
          category: selected.category,
          photoUrl,
          manualCrop,
        },
        plusBottom:
          bottom && selected.category === 'top'
            ? {
                id: bottom.id,
                name: bottom.name,
                category: bottom.category,
                photoUrl: photoFor(bottom) ?? '',
              }
            : null,
        avatar: {
          heightCm: params.heightCm,
          weightKg: params.weightKg,
          skin: params.skin,
          bodyType: params.bodyType,
          bustCm: params.bustCm,
          waistCm: params.waistCm,
          hipCm: params.hipCm,
        },
      })
      const next: SavedPreview = {
        garmentId: selected.id,
        imageUrl: result.imageUrl,
        provider: result.provider,
        elapsedMs: result.elapsedMs,
        at: new Date().toISOString(),
      }
      setPreview(next)
      setPreviews((current) => {
        const merged = [next, ...current.filter((p) => p.garmentId !== next.garmentId)].slice(0, 6)
        writePreviews(userId, merged)
        return merged
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }, [selected, params, visuals, userId, manualCrop, bottom])

  async function saveAsPlan() {
    if (!selected) return
    setSaveState('saving')
    setSaveMessage(null)
    try {
      const locations = await listLocations()
      const home = locations.find((l) => l.is_current) ?? locations[0]
      if (!home) throw new Error('还没有地点，无法保存搭配')
      const now = new Date()
      const offset = now.getTimezoneOffset() * 60000
      const day = new Date(now.getTime() - offset).toISOString().slice(0, 10)
      await createPlan({
        date: day,
        location_id: home.id,
        activity_tag: ACTIVITY_TAGS[0],
        garment_ids: [selected.id],
        reason: `在个人形象上试穿「${selected.name}」后保存`,
      })
      setSaveState('saved')
      setSaveMessage('已保存为今日穿搭计划（未计为实际穿着，不影响 CPW）。')
    } catch (err) {
      setSaveState('error')
      setSaveMessage(describeError(err))
    }
  }

  if (loading) return <p className="muted">正在读取衣橱…</p>

  return (
    <section className="tryon-panel">
      <div className="row-between">
        <h3 className="serif">在我的形象上试穿</h3>
        <span className="badge badge-soft">正面二维预览</span>
      </div>
      <p className="muted tryon-panel-note">
        用你衣橱里的真实衣物照片，在浏览器本地做图像变形。它不是三维布料仿真，
        也不能旋转；可旋转的 3D 人体在左上方。
      </p>

      <ErrorBanner message={error} />

      <div className="chip-row">
        {SUPPORTED.map((item) => (
          <button
            key={item}
            type="button"
            className={category === item ? 'chip active' : 'chip'}
            onClick={() => {
              setCategory(item)
              setSelected(null)
              setPreview(null)
              setError(null)
            }}
          >
            {CATEGORY_LABELS[item]}
          </button>
        ))}
        <span className="muted tryon-panel-hint">外套 / 包 / 配饰 / 鞋暂不支持</span>
      </div>

      {visible.length === 0 ? (
        <div className="empty">这个类别下还没有衣物。</div>
      ) : (
        <ul className="tryon-strip">
          {visible.map((garment) => {
            const photoUrl = photoFor(garment)
            const active = selected?.id === garment.id
            return (
              <li key={garment.id}>
                <button
                  type="button"
                  className={active ? 'tryon-thumb active' : 'tryon-thumb'}
                  onClick={() => {
                    setSelected(garment)
                    setPreview(null)
                    setError(null)
                    setSaveState('idle')
                    setManualCrop(null)
                  }}
                  title={garment.name}
                >
                  {photoUrl ? (
                    <img src={photoUrl} alt={garment.name} loading="lazy" />
                  ) : (
                    <span className="tryon-thumb-fallback">无照片</span>
                  )}
                  <span className="tryon-thumb-label">{garment.name}</span>
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {/* 组合试穿：选上衣时可再选一件下装 */}
      {selected?.category === 'top' ? (
        <div className="tryon-combo">
          <span className="avatar-label">搭配下装（可选）</span>
          <div className="chip-row">
            <button
              type="button"
              className={bottom ? 'chip' : 'chip active'}
              onClick={() => setBottom(null)}
            >
              不搭配
            </button>
            {garments
              .filter((g) => g.category === 'bottom')
              .map((g) => (
                <button
                  key={g.id}
                  type="button"
                  className={bottom?.id === g.id ? 'chip active' : 'chip'}
                  onClick={() => setBottom(bottom?.id === g.id ? null : g)}
                >
                  {g.name}
                </button>
              ))}
          </div>
        </div>
      ) : null}

      {/* 手动裁剪：自动抠图失败时的回退 */}
      {selected ? (
        <details className="tryon-crop">
          <summary>手动裁剪（自动抠图不干净时使用）</summary>
          <p className="muted">
            按比例圈出衣物区域（0–1）。白色衣物配白背景时，自动抠图通常无法区分，
            用手动裁剪能显著改善。
          </p>
          <div className="tryon-crop-fields">
            {(
              [
                ['x', '左'],
                ['y', '上'],
                ['width', '宽'],
                ['height', '高'],
              ] as const
            ).map(([key, label]) => (
              <label className="field" key={key}>
                <span>{label}</span>
                <input
                  type="number"
                  min={0}
                  max={1}
                  step={0.01}
                  value={cropDraft[key]}
                  onChange={(event) =>
                    setCropDraft((current) => ({ ...current, [key]: Number(event.target.value) }))
                  }
                />
              </label>
            ))}
          </div>
          <div className="row-actions">
            <button type="button" className="secondary" onClick={() => setManualCrop(cropDraft)}>
              应用裁剪
            </button>
            <button type="button" className="link-button" onClick={() => setManualCrop(null)}>
              恢复自动抠图
            </button>
            <span className="muted">
              {manualCrop ? '已使用手动裁剪' : '当前为自动抠图'}
            </span>
          </div>
        </details>
      ) : null}

      <div className="row-actions">
        <button type="button" className="primary" onClick={() => void run()} disabled={!selected || busy}>
          {busy ? '生成中…' : '快速试穿'}
        </button>
        <button type="button" className="secondary" onClick={() => void saveAsPlan()} disabled={!selected || saveState === 'saving'}>
          {saveState === 'saving' ? '保存中…' : '保存搭配'}
        </button>
        <button
          type="button"
          className="secondary"
          onClick={() => {
            setPreview(null)
            setSelected(null)
            setPreviews([])
            writePreviews(userId, [])
          }}
        >
          清除试穿结果
        </button>
      </div>
      {saveMessage ? (
        <p className={saveState === 'error' ? 'error-text' : 'notice'}>{saveMessage}</p>
      ) : null}

      {preview ? (
        <div className="tryon-preview">
          <img src={preview.imageUrl} alt="试穿预览" />
          <p className="muted">
            {preview.provider} · 耗时 {preview.elapsedMs} ms · 结果只保存在本机
          </p>
        </div>
      ) : null}

      {previews.length > 1 ? (
        <div className="tryon-history">
          <span className="avatar-label">最近试穿</span>
          <ul className="tryon-strip">
            {previews.map((p) => (
              <li key={p.garmentId}>
                <button type="button" className="tryon-thumb" onClick={() => setPreview(p)}>
                  <img src={p.imageUrl} alt="历史试穿" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  )
}
