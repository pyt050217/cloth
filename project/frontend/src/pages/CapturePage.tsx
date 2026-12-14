import { useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent, FormEvent } from 'react'
import {
  createCrops,
  createGarment,
  createGarmentsBatch,
  describeError,
  detectBatch,
  uploadBatchWithProgress,
} from '../api/client'
import { ErrorBanner, Loading } from '../components/Feedback'
import type { Batch, Category, DetectResult, Location, Region } from '../types'
import { CATEGORY_LABELS } from '../types'

type Mode = 'single_garment' | 'daily_photo'
type Step =
  | 'pick'
  | 'uploading'
  | 'detecting'
  | 'review'
  | 'saving'
  | 'done'

const MODE_LIMITS: Record<Mode, { min: number; max: number; label: string }> = {
  single_garment: { min: 1, max: 3, label: '同一件衣物（1–3 张）' },
  daily_photo: { min: 1, max: 8, label: '日常照片，可含多件衣物（1–8 张）' },
}

const MAX_SINGLE_BYTES = 5 * 1024 * 1024
const MAX_TOTAL_BYTES = 20 * 1024 * 1024
const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp']

interface DraftFile {
  id: string
  file: File
  url: string
}

interface RegionForm {
  name: string
  category: Category
  color: string
  warmth: string
  wash: string
  selected: boolean
  price: string
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** 元字符串 → 分；空返回 null，非法返回 'invalid'。最多两位小数、非负。 */
function parsePriceCents(raw: string): number | null | 'invalid' {
  const text = raw.trim().replace(',', '.')
  if (text === '') return null
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return 'invalid'
  return Math.round(Number(text) * 100)
}

function categoryOf(value: string | null | undefined): Category {
  // 视觉模型目前只返回四类；其余值一律回退到上衣。
  // 用户可以在下方下拉里改成外套/包/配饰等新增品类。
  return value === 'top' ||
    value === 'bottom' ||
    value === 'dress' ||
    value === 'shoes'
    ? value
    : 'top'
}

function draftFromRegion(region: Region | null): RegionForm {
  const s = region?.suggested
  return {
    name: '',
    category: categoryOf(s?.category),
    color: s?.color ?? '',
    warmth: s?.warmth_level != null ? String(s.warmth_level) : '',
    wash: 'available',
    selected: true,
    price: '',
  }
}

export function CapturePage({
  locations,
  onCreated,
}: {
  locations: Location[]
  onCreated: () => void
}) {
  const [mode, setMode] = useState<Mode>('single_garment')
  const [step, setStep] = useState<Step>('pick')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [files, setFiles] = useState<DraftFile[]>([])
  const [dragActive, setDragActive] = useState(false)
  const [progress, setProgress] = useState(0)
  const [batch, setBatch] = useState<Batch | null>(null)
  const [result, setResult] = useState<DetectResult | null>(null)
  const [cropUrls, setCropUrls] = useState<Record<string, string>>({})
  const [forms, setForms] = useState<Record<string, RegionForm>>({})
  const [singleForm, setSingleForm] = useState<RegionForm>({
    name: '',
    category: 'top',
    color: '',
    warmth: '',
    wash: 'available',
    selected: true,
    price: '',
  })
  const [createdNames, setCreatedNames] = useState<string[]>([])
  const inputRef = useRef<HTMLInputElement | null>(null)
  const filesRef = useRef<DraftFile[]>([])

  useEffect(() => {
    filesRef.current = files
  }, [files])

  const revokeAll = useCallback(() => {
    for (const item of filesRef.current) URL.revokeObjectURL(item.url)
  }, [])

  useEffect(() => revokeAll, [revokeAll])

  const limits = MODE_LIMITS[mode]

  function reset() {
    revokeAll()
    setMode('single_garment')
    setStep('pick')
    setError(null)
    setNotice(null)
    setFiles([])
    setProgress(0)
    setBatch(null)
    setResult(null)
    setCropUrls({})
    setForms({})
    setSingleForm({
      name: '',
      category: 'top',
      color: '',
      warmth: '',
      wash: 'available',
      selected: true,
      price: '',
    })
    setCreatedNames([])
    if (inputRef.current) inputRef.current.value = ''
  }

  function switchMode(next: Mode) {
    if (next === mode) return
    if (files.length > 0) {
      // 切换业务类型会改变张数上限与语义，清空已选图片避免误用。
      setFiles([])
      if (inputRef.current) inputRef.current.value = ''
    }
    setMode(next)
    setError(null)
  }

  function addFiles(incoming: FileList | File[]) {
    setError(null)
    setNotice(null)
    const next = [...files]
    const rejected: string[] = []
    let total = next.reduce((sum, item) => sum + item.file.size, 0)

    for (const file of Array.from(incoming)) {
      if (!ACCEPTED.includes(file.type)) {
        rejected.push(`${file.name}：格式不支持（仅 JPEG/PNG/WebP）`)
        continue
      }
      if (file.size > MAX_SINGLE_BYTES) {
        rejected.push(`${file.name}：超过单张 5 MB`)
        continue
      }
      if (next.length >= limits.max) {
        rejected.push(`最多 ${limits.max} 张，已忽略多余图片`)
        break
      }
      if (total + file.size > MAX_TOTAL_BYTES) {
        rejected.push('合计超过 20 MB，已停止添加')
        break
      }
      total += file.size
      next.push({
        id: `${file.name}-${file.size}-${file.lastModified}-${Math.random()
          .toString(36)
          .slice(2)}`,
        file,
        url: URL.createObjectURL(file),
      })
    }

    setFiles(next)
    if (rejected.length > 0) setError(rejected.join('；'))
  }

  function removeFile(id: string) {
    setFiles((current) => {
      const target = current.find((item) => item.id === id)
      if (target) URL.revokeObjectURL(target.url)
      return current.filter((item) => item.id !== id)
    })
    if (inputRef.current) inputRef.current.value = ''
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragActive(false)
    if (step !== 'pick') return
    if (event.dataTransfer.files.length > 0) addFiles(event.dataTransfer.files)
  }

  async function recognize(event: FormEvent) {
    event.preventDefault()
    if (files.length < limits.min) {
      setError(`请至少选择 ${limits.min} 张照片`)
      return
    }
    setError(null)
    setNotice(null)
    setStep('uploading')
    setProgress(0)
    try {
      const uploaded = await uploadBatchWithProgress(
        files.map((item) => item.file),
        mode,
        setProgress,
      )
      setBatch(uploaded)
      setStep('detecting')
      const detected = await detectBatch(uploaded.id)
      setResult(detected)

      if (mode === 'single_garment') {
        setSingleForm(draftFromRegion(detected.regions[0] ?? null))
      } else {
        // 日常照片：每个区域一张卡片；先按服务端可信坐标裁剪出缩略图。
        const nextForms: Record<string, RegionForm> = {}
        for (const region of detected.regions) nextForms[region.id] = draftFromRegion(region)
        setForms(nextForms)
        if (detected.regions.length > 0) {
          try {
            setCropUrls(await createCrops(uploaded.id, detected.regions.map((r) => r.id)))
          } catch {
            // 裁剪失败只影响缩略图，不影响后续确认（服务端会再裁剪一次）。
          }
        }
      }

      if (detected.notes.length > 0) setNotice(detected.notes.join('；'))
      if (detected.regions.length === 0) {
        setNotice(
          [
            ...detected.notes,
            mode === 'single_garment'
              ? '模型没有给出可用的衣物区域；你仍可以手动填写属性后上传。'
              : '模型没有识别到衣物区域，请换一张更清晰的照片。',
          ].join('；'),
        )
      }
      setStep('review')
    } catch (err) {
      setError(describeError(err))
      setStep('pick')
    }
  }

  function homeLocation(): Location | undefined {
    return locations.find((item) => item.is_current) ?? locations[0]
  }

  function validateForm(form: RegionForm): string | null {
    if (!form.name.trim()) return '请填写衣物名称'
    const warmth = form.warmth.trim()
    if (warmth) {
      const value = Number(warmth)
      if (!Number.isInteger(value) || value < 1 || value > 5) {
        return '保暖等级只能是 1–5 的整数，或留空'
      }
    }
    const priceProblem = parsePriceCents(form.price)
    if (priceProblem === 'invalid') {
      return '购买价格必须是非负数字，最多两位小数，或留空'
    }
    return null
  }

  async function saveSingle(event: FormEvent) {
    event.preventDefault()
    if (!batch) {
      setError('批次已丢失，请重新上传')
      return
    }
    const home = homeLocation()
    if (!home) {
      setError('还没有地点，无法保存衣物')
      return
    }
    const problem = validateForm(singleForm)
    if (problem) {
      setError(problem)
      return
    }
    setStep('saving')
    setError(null)
    try {
      // 单件流程：photo_ids 是批次原图 id，不是识别区域 id。
      await createGarment({
        batch_id: batch.id,
        photo_ids: batch.images.map((image) => image.id),
        name: singleForm.name.trim(),
        category: singleForm.category,
        location_id: home.id,
        wash_status: singleForm.wash,
        color: singleForm.color.trim() || undefined,
        warmth_level: singleForm.warmth ? Number(singleForm.warmth) : undefined,
        price_cents:
          parsePriceCents(singleForm.price) === 'invalid' ||
          parsePriceCents(singleForm.price) === null
            ? undefined
            : (parsePriceCents(singleForm.price) as number),
      })
      setCreatedNames([singleForm.name.trim()])
      setStep('done')
      onCreated()
    } catch (err) {
      setError(describeError(err))
      setStep('review')
    }
  }

  async function saveBatch() {
    if (!batch || !result) {
      setError('批次已丢失，请重新上传')
      return
    }
    const home = homeLocation()
    if (!home) {
      setError('还没有地点，无法保存衣物')
      return
    }
    const selected = result.regions.filter((region) => forms[region.id]?.selected)
    if (selected.length === 0) {
      setError('请至少勾选一件要创建的衣服')
      return
    }
    for (const region of selected) {
      const form = forms[region.id]
      if (!form) continue
      const problem = validateForm(form)
      if (problem) {
        setError(`第 ${form.name || '（未命名）'}：${problem}`)
        return
      }
    }
    setStep('saving')
    setError(null)
    try {
      const created = await createGarmentsBatch(
        batch.id,
        selected.map((region) => {
          const form = forms[region.id]
          return {
            fields: {
              name: form.name.trim(),
              category: form.category,
              location_id: home.id,
              wash_status: form.wash,
              color: form.color.trim() || undefined,
              warmth_level: form.warmth ? Number(form.warmth) : undefined,
              price_cents:
                parsePriceCents(form.price) === 'invalid' ||
                parsePriceCents(form.price) === null
                  ? undefined
                  : (parsePriceCents(form.price) as number),
            },
            photo_ids: [region.id],
          }
        }),
      )
      setCreatedNames(created.map((item) => item.garment.name))
      setStep('done')
      onCreated()
    } catch (err) {
      setError(describeError(err))
      setStep('review')
    }
  }

  function updateForm(regionId: string, patch: Partial<RegionForm>) {
    setForms((current) => ({
      ...current,
      [regionId]: { ...current[regionId], ...patch },
    }))
  }

  const selectedCount = result
    ? result.regions.filter((region) => forms[region.id]?.selected).length
    : 0
  const totalBytes = files.reduce((sum, item) => sum + item.file.size, 0)
  // 进入 saving 后 step 会离开 review；这里显式判断，避免在 review 分支里
  // 比较已被 TypeScript 收窄掉的枚举值。
  const saving = step === 'saving'

  return (
    <section className="stack">
      <div className="row-between">
        <h2>添加衣物</h2>
        <button type="button" className="secondary" onClick={reset}>
          重新开始
        </button>
      </div>

      <ErrorBanner message={error} />

      {step === 'pick' || step === 'uploading' || step === 'detecting' ? (
        <form className="card stack" onSubmit={recognize}>
          <div className="mode-tabs" role="tablist">
            {(['single_garment', 'daily_photo'] as Mode[]).map((item) => (
              <button
                key={item}
                type="button"
                role="tab"
                aria-selected={mode === item}
                className={mode === item ? 'chip active' : 'chip'}
                onClick={() => switchMode(item)}
                disabled={step !== 'pick'}
              >
                {item === 'single_garment' ? '单件衣物' : '日常照片（多件）'}
              </button>
            ))}
          </div>
          <p className="muted">
            {mode === 'single_garment'
              ? '同一件衣物的 1–3 张照片，最终生成 1 件衣物。'
              : '日常穿搭照片，最多 8 张；每张照片里的多件衣物会分别识别。'}
          </p>

          <div
            className={dragActive ? 'dropzone active' : 'dropzone'}
            onDragOver={(event) => {
              event.preventDefault()
              if (step === 'pick') setDragActive(true)
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={onDrop}
            onClick={() => step === 'pick' && inputRef.current?.click()}
            role="button"
            tabIndex={0}
          >
            <p>拖拽图片到这里，或点击选择</p>
            <p className="muted">
              {limits.label} · JPEG/PNG/WebP · 单张 ≤ 5 MB · 合计 ≤ 20 MB
            </p>
            <input
              ref={inputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              className="hidden-input"
              onChange={(event) => {
                if (event.target.files) addFiles(event.target.files)
              }}
              disabled={step !== 'pick'}
            />
          </div>

          {files.length > 0 ? (
            <>
              <div className="row-between">
                <span className="muted">
                  已选 {files.length}/{limits.max} 张，合计 {formatBytes(totalBytes)}
                </span>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    addFilesRef()
                  }}
                  disabled={step !== 'pick'}
                >
                  继续添加
                </button>
              </div>
              <ul className="thumb-grid">
                {files.map((item) => (
                  <li key={item.id} className="thumb">
                    <img src={item.url} alt={item.file.name} />
                    <button
                      type="button"
                      className="thumb-remove"
                      aria-label="删除这张图片"
                      onClick={() => removeFile(item.id)}
                      disabled={step !== 'pick'}
                    >
                      ×
                    </button>
                    <span className="thumb-size">
                      {formatBytes(item.file.size)}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}

          {step === 'uploading' ? (
            <div className="stack">
              <Loading label={`正在上传照片…（${progress}%）`} />
              <progress value={progress} max={100} />
            </div>
          ) : null}
          {step === 'detecting' ? (
            <Loading label="正在识别衣物（真实 Qwen，通常 5–30 秒）…" />
          ) : null}

          <button
            type="submit"
            className="primary"
            disabled={step !== 'pick' || files.length < limits.min}
          >
            上传并识别
          </button>
        </form>
      ) : null}

      {step === 'review' && mode === 'single_garment' ? (
        <form className="card stack" onSubmit={saveSingle}>
          {notice ? <p className="notice">{notice}</p> : null}
          <div className="review-grid">
            {files[0] ? (
              <img className="preview" src={files[0].url} alt="衣物照片" />
            ) : null}
            <div className="stack">
              <p className="muted">
                以下属性是 AI 建议，请核对后修改；名称必须由你填写。
              </p>
              <GarmentFields
                form={singleForm}
                onChange={(patch) => setSingleForm({ ...singleForm, ...patch })}
              />
              <p className="muted">地点：{homeLocation()?.name ?? '未设置'}</p>
              {saving ? <Loading label="正在创建正式衣物…" /> : null}
              <button
                type="submit"
                className="primary"
                disabled={saving}
              >
                确认创建衣物
              </button>
            </div>
          </div>
        </form>
      ) : null}

      {step === 'review' && mode === 'daily_photo' ? (
        <div className="stack">
          {notice ? <p className="notice">{notice}</p> : null}
          <p className="muted">
            每件检出的衣物是一张卡片；取消勾选可跳过，修改属性后批量创建。
            已选 {selectedCount} 件。
          </p>
          {result && result.regions.length > 0 && batch ? (
            <div className="annotate-layout">
              {/*
              每张上传的照片各画一块画布；多张照片的区域跨图累计，编号连续。
              坐标一律换算成百分比（服务端可信像素 / 图片自然宽高），
              因此图片缩放、object-fit 如何裁剪，框都贴合原图。
              */}
              {batch.images.map((image, imageIndex) => {
                const regions = result.regions
                  .map((region, index) => ({ region, number: index + 1 }))
                  .filter(({ region }) => region.image_id === image.id)
                if (regions.length === 0) return null
                return (
                  <div className="annotate-figure" key={image.id}>
                    <div className="annotate-canvas">
                      <img
                        className="annotate-image"
                        src={`/api/photos/${image.id}`}
                        alt={`日常照片 ${imageIndex + 1}`}
                      />
                      {regions.map(({ region, number }) => {
                        const left = (region.crop.x / image.width) * 100
                        const top = (region.crop.y / image.height) * 100
                        const w = (region.crop.w / image.width) * 100
                        const h = (region.crop.h / image.height) * 100
                        const selected = forms[region.id]?.selected
                        return (
                          <div
                            key={region.id}
                            className={selected ? 'annot-box' : 'annot-box dimmed'}
                            style={{
                              left: `${left}%`,
                              top: `${top}%`,
                              width: `${w}%`,
                              height: `${h}%`,
                            }}
                            onClick={() =>
                              updateForm(region.id, { selected: !selected })
                            }
                            role="button"
                            tabIndex={0}
                            onKeyDown={(event) => {
                              if (event.key === 'Enter' || event.key === ' ') {
                                updateForm(region.id, { selected: !selected })
                              }
                            }}
                          >
                            <span className="annot-badge">{number}</span>
                            {/*
                            虚线从编号指向检测框中心；路径完全由前端按
                            百分比计算，不来自模型。
                            */}
                            <svg className="annot-arrow" aria-hidden="true">
                              <line x1="0" y1="0" x2="50%" y2="50%" />
                            </svg>
                          </div>
                        )
                      })}
                    </div>
                    <p className="muted annotate-caption">
                      照片 {imageIndex + 1}：{regions.length} 件
                    </p>
                  </div>
                )
              })}
            </div>
          ) : null}

          <div className="region-list">
            {result?.regions.map((region, index) => {
              const form = forms[region.id] ?? draftFromRegion(region)
              const crop = cropUrls[region.id]
              return (
                <div
                  key={region.id}
                  className={form.selected ? 'region-card' : 'region-card muted-card'}
                >
                  <div className="region-head">
                    <label className="region-check">
                      <input
                        type="checkbox"
                        checked={form.selected}
                        onChange={(event) =>
                          updateForm(region.id, { selected: event.target.checked })
                        }
                      />
                      <span>{index + 1}</span>
                    </label>
                    {crop ? (
                      <img className="region-crop" src={crop} alt="衣物区域" />
                    ) : (
                      <div className="region-crop region-crop-empty" />
                    )}
                    <span className="muted">
                      可信度：{region.confidence ?? '未知'}
                    </span>
                  </div>
                  <GarmentFields
                    form={form}
                    onChange={(patch) => updateForm(region.id, patch)}
                  />
                </div>
              )
            })}
          </div>

          {saving ? <Loading label="正在批量创建正式衣物…" /> : null}
          <div className="row-actions">
            <button
              type="button"
              className="primary"
              onClick={() => void saveBatch()}
              disabled={saving || selectedCount === 0}
            >
              确认创建 {selectedCount} 件衣物
            </button>
          </div>
        </div>
      ) : null}

      {step === 'done' ? (
        <div className="card stack">
          <h3>
            已创建 {createdNames.length} 件：
            {createdNames.join('、')}
          </h3>
          <p className="muted">照片已保存为正式衣物照片。</p>
          <div className="row-actions">
            <button type="button" className="primary" onClick={reset}>
              再录一件
            </button>
          </div>
        </div>
      ) : null}
    </section>
  )

  function addFilesRef() {
    inputRef.current?.click()
  }
}

function GarmentFields({
  form,
  onChange,
}: {
  form: RegionForm
  onChange: (patch: Partial<RegionForm>) => void
}) {
  return (
    <div className="stack">
      <label className="field">
        <span>名称</span>
        <input
          value={form.name}
          onChange={(event) => onChange({ name: event.target.value })}
          placeholder="例如：白色圆领短袖"
        />
      </label>
      <label className="field">
        <span>品类</span>
        <select
          value={form.category}
          onChange={(event) => onChange({ category: event.target.value as Category })}
        >
          {(
            [
              'top',
              'bottom',
              'dress',
              'shoes',
              'outerwear',
              'bag',
              'accessories',
            ] as Category[]
          ).map((category) => (
            <option key={category} value={category}>
              {CATEGORY_LABELS[category]}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>颜色</span>
        <input
          value={form.color}
          onChange={(event) => onChange({ color: event.target.value })}
          placeholder="例如：白色"
        />
      </label>
      <label className="field">
        <span>保暖等级（1–5，可留空）</span>
        <input
          value={form.warmth}
          onChange={(event) => onChange({ warmth: event.target.value })}
          inputMode="numeric"
          placeholder="例如：2"
        />
      </label>
      <label className="field">
        <span>购买价格（元，可留空）</span>
        <input
          value={form.price}
          onChange={(event) => onChange({ price: event.target.value })}
          inputMode="decimal"
          placeholder="例如：199.00"
        />
      </label>
      <label className="field">
        <span>洗涤状态</span>
        <select
          value={form.wash}
          onChange={(event) => onChange({ wash: event.target.value })}
        >
          <option value="available">可穿</option>
          <option value="needs_wash">待洗</option>
        </select>
      </label>
    </div>
  )
}
