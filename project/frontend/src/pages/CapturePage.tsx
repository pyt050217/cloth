import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  createGarment,
  describeError,
  detectBatch,
  uploadBatch,
} from '../api/client'
import { ErrorBanner, Loading } from '../components/Feedback'
import type { Batch, Category, Location, Region } from '../types'
import { CATEGORY_LABELS } from '../types'

type Step = 'pick' | 'uploading' | 'detecting' | 'review' | 'saving' | 'done'

const EMPTY_FORM = {
  name: '',
  category: 'top' as Category,
  color: '',
  warmth: '',
  wash: 'available',
}

export function CapturePage({
  locations,
  onCreated,
}: {
  locations: Location[]
  onCreated: () => void
}) {
  const [step, setStep] = useState<Step>('pick')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [batch, setBatch] = useState<Batch | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [createdName, setCreatedName] = useState<string | null>(null)

  function reset() {
    setStep('pick')
    setError(null)
    setNotice(null)
    setBatch(null)
    setForm(EMPTY_FORM)
    setCreatedName(null)
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setPreviewUrl(null)
    setFile(null)
  }

  function pickFile(next: File | null) {
    setError(null)
    setNotice(null)
    setFile(next)
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setPreviewUrl(next ? URL.createObjectURL(next) : null)
  }

  async function recognize(event: FormEvent) {
    event.preventDefault()
    if (!file) {
      setError('请先选择一张衣物照片')
      return
    }
    setError(null)
    setStep('uploading')
    try {
      const uploaded = await uploadBatch([file])
      setBatch(uploaded)
      setStep('detecting')
      const result = await detectBatch(uploaded.id)
      applySuggestion(result.regions[0] ?? null)
      if (result.notes.length > 0) setNotice(result.notes.join('；'))
      if (result.regions.length === 0) {
        setNotice(
          [
            ...result.notes,
            '模型没有给出可用的衣物区域；你仍可以手动填写属性后上传。',
          ].join('；'),
        )
      }
      setStep('review')
    } catch (err) {
      setError(describeError(err))
      setStep('pick')
    }
  }

  function applySuggestion(region: Region | null) {
    const suggested = region?.suggested
    const category = suggested?.category
    setForm({
      name: '',
      category:
        category === 'top' ||
        category === 'bottom' ||
        category === 'dress' ||
        category === 'shoes'
          ? category
          : 'top',
      color: suggested?.color ?? '',
      warmth:
        suggested?.warmth_level != null ? String(suggested.warmth_level) : '',
      wash: 'available',
    })
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!batch) {
      setError('批次已丢失，请重新上传')
      return
    }
    const home = locations.find((item) => item.is_current) ?? locations[0]
    if (!home) {
      setError('还没有地点，无法保存衣物')
      return
    }
    if (!form.name.trim()) {
      setError('请填写衣物名称')
      return
    }
    const warmth = form.warmth.trim()
    if (warmth) {
      const value = Number(warmth)
      if (!Number.isInteger(value) || value < 1 || value > 5) {
        setError('保暖等级只能是 1–5 的整数，或留空')
        return
      }
    }

    setStep('saving')
    setError(null)
    try {
      // 单件流程：photo_ids 是批次原图 id，不是识别区域 id。
      const photoIds = batch.images.map((image) => image.id)
      await createGarment({
        batch_id: batch.id,
        photo_ids: photoIds,
        name: form.name.trim(),
        category: form.category,
        location_id: home.id,
        wash_status: form.wash,
        color: form.color.trim() || undefined,
        warmth_level: warmth ? Number(warmth) : undefined,
      })
      setCreatedName(form.name.trim())
      setStep('done')
      onCreated()
    } catch (err) {
      setError(describeError(err))
      setStep('review')
    }
  }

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
          <label className="field">
            <span>衣物照片（单件，JPEG/PNG/WebP，≤5 MB）</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
              disabled={step !== 'pick'}
            />
          </label>

          {previewUrl ? (
            <img className="preview" src={previewUrl} alt="待识别照片" />
          ) : null}

          {step === 'uploading' ? <Loading label="正在上传照片…" /> : null}
          {step === 'detecting' ? (
            <Loading label="正在识别衣物（真实 Qwen，通常 5–30 秒）…" />
          ) : null}

          <button
            type="submit"
            className="primary"
            disabled={step !== 'pick' || !file}
          >
            上传并识别
          </button>
        </form>
      ) : null}

      {step === 'review' || step === 'saving' ? (
        <form className="card stack" onSubmit={save}>
          {notice ? <p className="notice">{notice}</p> : null}

          <div className="review-grid">
            {previewUrl ? (
              <img className="preview" src={previewUrl} alt="衣物照片" />
            ) : null}
            <div className="stack">
              <p className="muted">
                以下属性是 AI 建议，请核对后修改；名称必须由你填写。
              </p>

              <label className="field">
                <span>名称</span>
                <input
                  value={form.name}
                  onChange={(event) =>
                    setForm({ ...form, name: event.target.value })
                  }
                  placeholder="例如：白色圆领短袖"
                  required
                />
              </label>

              <label className="field">
                <span>品类</span>
                <select
                  value={form.category}
                  onChange={(event) =>
                    setForm({
                      ...form,
                      category: event.target.value as Category,
                    })
                  }
                >
                  {(
                    ['top', 'bottom', 'dress', 'shoes'] as Category[]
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
                  onChange={(event) =>
                    setForm({ ...form, color: event.target.value })
                  }
                  placeholder="例如：白色"
                />
              </label>

              <label className="field">
                <span>保暖等级（1–5，可留空）</span>
                <input
                  value={form.warmth}
                  onChange={(event) =>
                    setForm({ ...form, warmth: event.target.value })
                  }
                  inputMode="numeric"
                  placeholder="例如：2"
                />
              </label>

              <label className="field">
                <span>洗涤状态</span>
                <select
                  value={form.wash}
                  onChange={(event) =>
                    setForm({ ...form, wash: event.target.value })
                  }
                >
                  <option value="available">可穿</option>
                  <option value="needs_wash">待洗</option>
                </select>
              </label>

              <p className="muted">
                地点：
                {(locations.find((item) => item.is_current) ?? locations[0])
                  ?.name ?? '未设置'}
              </p>

              {step === 'saving' ? (
                <Loading label="正在创建正式衣物…" />
              ) : null}

              <button
                type="submit"
                className="primary"
                disabled={step === 'saving'}
              >
                确认创建衣物
              </button>
            </div>
          </div>
        </form>
      ) : null}

      {step === 'done' ? (
        <div className="card stack">
          <h3>已创建：{createdName}</h3>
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
}
