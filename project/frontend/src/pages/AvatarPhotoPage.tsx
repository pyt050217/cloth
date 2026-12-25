/**
 * 我的形象 · 创建我的个人形象（Stage 20C-2 Phase 2：私有照片上传）。
 *
 * 流程：选择照片 → 本地预览 → 上传 → 服务端质量检查 → 保存成功 → 照片卡片。
 * - 照片只通过会话鉴权的私有 API 读取，不使用公开图片 URL。
 * - 第三方 AI 处理授权是独立勾选、默认关闭；普通上传不代表同意第三方处理。
 * - 质量检查是本地图像统计（分辨率/构图/亮度/对比度/清晰度），不是 AI 人体识别。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import {
  deleteAvatarPhoto,
  describeError,
  getAvatarConsentNotice,
  listAvatarPhotos,
  uploadAvatarPhoto,
} from '../api/client'
import { ErrorBanner, Loading } from '../components/Feedback'
import type {
  AvatarConsentNotice,
  AvatarPhoto,
  AvatarPhotoKind,
  AvatarQualityReport,
} from '../types'

const MAX_SINGLE_BYTES = 5 * 1024 * 1024
const ACCEPTED_MIME = ['image/jpeg', 'image/png', 'image/webp']
const ACCEPTED_EXT = ['.jpg', '.jpeg', '.png', '.webp']

interface KindSpec {
  kind: AvatarPhotoKind
  title: string
  badge: string
  recommended: boolean
  hint: string
}

const KIND_SPECS: KindSpec[] = [
  {
    kind: 'face',
    title: '人脸照片',
    badge: '可选',
    recommended: false,
    hint: '清晰正面近照，用于保留脸型与发型参考',
  },
  {
    kind: 'front_full_body',
    title: '正面全身照片',
    badge: '推荐',
    recommended: true,
    hint: '自然站直、正面全身入镜；至少上传这一张即可开始',
  },
  {
    kind: 'side_full_body',
    title: '侧面全身照片',
    badge: '可选',
    recommended: false,
    hint: '缺少时，后续侧面视角会标注为模型推测',
  },
  {
    kind: 'back_full_body',
    title: '背面全身照片',
    badge: '可选',
    recommended: false,
    hint: '缺少时，后续背面视角会标注为模型推测',
  },
]

const CHECK_LABELS: Record<string, string> = {
  resolution: '分辨率',
  aspect_ratio: '构图比例',
  brightness: '亮度',
  contrast: '对比度',
  sharpness: '清晰度',
}

interface LocalDraft {
  file: File
  previewUrl: string
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function isAcceptedFile(file: File): boolean {
  if (ACCEPTED_MIME.includes(file.type)) return true
  const name = file.name.toLowerCase()
  return ACCEPTED_EXT.some((ext) => name.endsWith(ext))
}

function latestByKind(photos: AvatarPhoto[]): Partial<Record<AvatarPhotoKind, AvatarPhoto>> {
  const map: Partial<Record<AvatarPhotoKind, AvatarPhoto>> = {}
  for (const photo of photos) {
    const current = map[photo.photo_kind]
    if (!current || photo.created_at > current.created_at) {
      map[photo.photo_kind] = photo
    }
  }
  return map
}

function qualityLabel(overall: string): string {
  if (overall === 'ok') return '检查通过'
  if (overall === 'warn') return '有提醒'
  return '建议更换'
}

function QualityPanel({
  photo,
  onClose,
}: {
  photo: AvatarPhoto
  onClose?: () => void
}) {
  const report: AvatarQualityReport = photo.quality_report
  const spec = KIND_SPECS.find((item) => item.kind === photo.photo_kind)
  return (
    <section className="card avatar-quality-panel" aria-label="照片质量检查">
      <div className="avatar-quality-head">
        <div>
          <p className="avatar-eyebrow">Photo Check</p>
          <h3>质量检查 · {spec?.title ?? photo.photo_kind}</h3>
          <p className="muted">
            {photo.width} × {photo.height} px · {formatBytes(photo.byte_size)} ·{' '}
            {photo.consent_third_party_ai
              ? `已授权第三方 AI（${photo.consent_text_version ?? '未知版本'}）`
              : '未授权第三方 AI'}
          </p>
        </div>
        <div className="avatar-quality-head-actions">
          <span className={`avatar-quality-badge ${report.overall}`}>
            {qualityLabel(report.overall)}
          </span>
          {onClose ? (
            <button type="button" className="chip" onClick={onClose}>
              收起
            </button>
          ) : null}
        </div>
      </div>

      <ul className="avatar-quality-list">
        {report.checks.map((check) => (
          <li key={check.id} className={check.status === 'ok' ? 'ok' : 'warn'}>
            <span className="avatar-quality-dot" aria-hidden="true" />
            <span className="avatar-quality-name">{CHECK_LABELS[check.id] ?? check.id}</span>
            <span className="avatar-quality-detail">{check.detail}</span>
            <span className="avatar-quality-status">{check.status === 'ok' ? '正常' : '提醒'}</span>
          </li>
        ))}
      </ul>

      {report.warnings.length > 0 ? (
        <ul className="avatar-quality-warnings">
          {report.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}

      <div className="avatar-manual-checks">
        <strong>需要你人工确认</strong>
        <ul>
          {report.manual_checks_required.map((item) => (
            <li key={item.id}>{item.label}</li>
          ))}
        </ul>
      </div>
      <p className="avatar-disclaimer">
        以上为本地图像统计检查（分辨率 / 构图比例 / 亮度 / 对比度 / 清晰度），
        不是 AI 人体识别，也不会自动判断人物身份或身材。
      </p>
    </section>
  )
}

export function AvatarPhotoPage() {
  const [photos, setPhotos] = useState<AvatarPhoto[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Partial<Record<AvatarPhotoKind, LocalDraft>>>({})
  const [uploadingKind, setUploadingKind] = useState<AvatarPhotoKind | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [selectedPhotoId, setSelectedPhotoId] = useState<string | null>(null)
  const [consentNotice, setConsentNotice] = useState<AvatarConsentNotice | null>(null)
  const [consentChecked, setConsentChecked] = useState(false)
  const [replacingKind, setReplacingKind] = useState<AvatarPhotoKind | null>(null)

  const inputRefs = useRef<Partial<Record<AvatarPhotoKind, HTMLInputElement | null>>>({})
  const draftsRef = useRef(drafts)
  draftsRef.current = drafts

  const revokeDraft = useCallback((kind: AvatarPhotoKind) => {
    setDrafts((current) => {
      const target = current[kind]
      if (target) URL.revokeObjectURL(target.previewUrl)
      const next = { ...current }
      delete next[kind]
      return next
    })
  }, [])

  useEffect(() => {
    return () => {
      for (const draft of Object.values(draftsRef.current)) {
        if (draft) URL.revokeObjectURL(draft.previewUrl)
      }
    }
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await listAvatarPhotos()
      setPhotos(list)
      setSelectedPhotoId((current) => {
        if (current && list.some((p) => p.id === current)) return current
        return list.length > 0 ? list[0].id : null
      })
    } catch (err) {
      setError(describeError(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
    getAvatarConsentNotice()
      .then(setConsentNotice)
      .catch(() => {
        // 告知文本加载失败不阻塞上传；勾选框仍会显示本地必要说明。
      })
  }, [load])

  const byKind = useMemo(() => latestByKind(photos), [photos])
  const selectedPhoto = useMemo(
    () => photos.find((photo) => photo.id === selectedPhotoId) ?? null,
    [photos, selectedPhotoId],
  )

  function openPicker(kind: AvatarPhotoKind) {
    setError(null)
    setNotice(null)
    inputRefs.current[kind]?.click()
  }

  function onFileChosen(kind: AvatarPhotoKind, event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setError(null)
    setNotice(null)
    if (!isAcceptedFile(file)) {
      setError('只支持 JPG / JPEG / PNG / WebP 图片')
      return
    }
    if (file.size > MAX_SINGLE_BYTES) {
      setError('单张照片不能超过 5 MB，请压缩后重试')
      return
    }
    revokeDraft(kind)
    setDrafts((current) => ({
      ...current,
      [kind]: { file, previewUrl: URL.createObjectURL(file) },
    }))
  }

  async function uploadDraft(kind: AvatarPhotoKind) {
    const draft = drafts[kind]
    if (!draft) return
    setError(null)
    setNotice(null)
    setUploadingKind(kind)
    try {
      const saved = await uploadAvatarPhoto(draft.file, kind, {
        consentThirdPartyAi: consentChecked,
        consentVersion: consentNotice?.version,
      })
      // 替换：新照片保存成功后删除同类型的旧照片；删除失败不影响新照片。
      const previous = byKind[kind]
      if (previous && previous.id !== saved.id) {
        try {
          await deleteAvatarPhoto(previous.id)
        } catch {
          // 旧照片删除失败时保留，下一次刷新仍显示最新一张；不阻断上传结果。
        }
      }
      setPhotos((current) => [
        saved,
        ...current.filter(
          (item) => item.id !== saved.id && item.id !== previous?.id,
        ),
      ])
      setSelectedPhotoId(saved.id)
      revokeDraft(kind)
      setReplacingKind(null)
      // 第三方 AI 授权按次有效：上传完成后恢复默认关闭。
      setConsentChecked(false)
      setNotice(
        `已保存「${KIND_SPECS.find((item) => item.kind === kind)?.title ?? kind}」到你的私有相册。`,
      )
    } catch (err) {
      setError(describeError(err))
    } finally {
      setUploadingKind(null)
    }
  }

  async function removePhoto(photo: AvatarPhoto) {
    if (deletingId) return
    setError(null)
    setNotice(null)
    setDeletingId(photo.id)
    try {
      await deleteAvatarPhoto(photo.id)
      setPhotos((current) => {
        const next = current.filter((item) => item.id !== photo.id)
        setSelectedPhotoId((selected) =>
          selected === photo.id ? (next.length > 0 ? next[0].id : null) : selected,
        )
        return next
      })
      setNotice('照片已删除。')
    } catch (err) {
      setError(describeError(err))
    } finally {
      setDeletingId(null)
    }
  }

  function startReplace(kind: AvatarPhotoKind) {
    setReplacingKind(kind)
    setNotice(null)
    setError(null)
    openPicker(kind)
  }

  const hasFront = Boolean(byKind.front_full_body)
  const missingViews: string[] = []
  if (!byKind.side_full_body) missingViews.push('侧面')
  if (!byKind.back_full_body) missingViews.push('背面')

  return (
    <section className="avatar-upload-page">
      <header className="avatar-upload-header">
        <p className="avatar-eyebrow">My Avatar · Step 1</p>
        <h2 className="serif">创建我的个人形象</h2>
        <p className="muted">
          上传你的日常照片，下一步填写身高体重，就能生成属于你的三维数字人体。
          至少上传一张<strong>正面全身照片</strong>即可，无需先填写三围。
        </p>
        <ol className="avatar-upload-steps" aria-label="创建步骤">
          <li className="active">
            <span>1</span>上传照片
          </li>
          <li>
            <span>2</span>身体参数
          </li>
          <li>
            <span>3</span>生成数字人体
          </li>
        </ol>
      </header>

      <ErrorBanner message={error} />
      {notice ? <p className="notice">{notice}</p> : null}

      <section className="card avatar-privacy-card" aria-label="隐私说明与第三方授权">
        <div className="avatar-privacy-copy">
          <h3>照片如何使用</h3>
          <ul>
            <li>照片仅用于创建你的个人数字人体，不会用于其他用途。</li>
            <li>照片保存在你的私有存储中，只有登录后的你能查看，不会公开展示。</li>
            <li>你可以随时删除照片；删除后你的历史数字人体版本不受影响。</li>
            <li>普通上传不代表同意第三方 AI 处理；未授权时不会调用第三方 AI。</li>
          </ul>
        </div>
        <label className="avatar-consent">
          <input
            type="checkbox"
            checked={consentChecked}
            onChange={(event) => setConsentChecked(event.target.checked)}
          />
          <span>
            <strong>可选：同意将本次上传的照片发送给第三方 AI 处理</strong>
            <span className="muted">
              {consentNotice?.text ??
                '我同意上传的照片仅用于生成我的个人三维形象与试穿效果参考；如果未来需要把照片发送给第三方 AI 模型处理，将另行单独征求我的同意。'}
            </span>
            <span className="avatar-consent-hint">
              默认关闭，每次上传需单独勾选；未勾选的照片不会被发送给第三方 AI。
            </span>
          </span>
        </label>
      </section>

      {loading ? (
        <Loading label="正在读取你的私有照片…" />
      ) : (
        <>
          <div className="avatar-upload-grid">
            {KIND_SPECS.map((spec) => {
              const photo = byKind[spec.kind]
              const draft = drafts[spec.kind]
              const isUploading = uploadingKind === spec.kind
              return (
                <article
                  key={spec.kind}
                  className={`avatar-slot${photo ? ' has-photo' : ''}${draft ? ' has-draft' : ''}`}
                >
                  <header className="avatar-slot-head">
                    <div>
                      <h3>
                        {spec.title}{' '}
                        <span className={spec.recommended ? 'avatar-slot-badge recommended' : 'avatar-slot-badge'}>
                          {spec.badge}
                        </span>
                      </h3>
                      <p className="muted">{spec.hint}</p>
                    </div>
                  </header>

                  <input
                    ref={(element) => {
                      inputRefs.current[spec.kind] = element
                    }}
                    className="avatar-file-input"
                    type="file"
                    accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
                    aria-label={`选择${spec.title}`}
                    onChange={(event) => onFileChosen(spec.kind, event)}
                  />

                  {draft ? (
                    <div className="avatar-slot-preview">
                      <img src={draft.previewUrl} alt={`${spec.title}本地预览`} />
                      <p className="muted">
                        本地预览 · {draft.file.name} · {formatBytes(draft.file.size)}
                      </p>
                      <div className="avatar-slot-actions">
                        <button
                          type="button"
                          className="primary"
                          disabled={isUploading}
                          onClick={() => void uploadDraft(spec.kind)}
                        >
                          {isUploading ? '正在上传并检查…' : '上传照片'}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={isUploading}
                          onClick={() => {
                            revokeDraft(spec.kind)
                            if (replacingKind === spec.kind) setReplacingKind(null)
                          }}
                        >
                          取消
                        </button>
                      </div>
                    </div>
                  ) : photo ? (
                    <div className="avatar-slot-preview">
                      <img
                        src={photo.url}
                        alt={`${spec.title}（已保存）`}
                        loading="lazy"
                      />
                      <div className="avatar-slot-meta">
                        <span>
                          {photo.width} × {photo.height} px · {formatBytes(photo.byte_size)}
                        </span>
                        <span className={`avatar-quality-chip ${photo.quality_report.overall}`}>
                          {qualityLabel(photo.quality_report.overall)}
                        </span>
                      </div>
                      <p className="muted avatar-slot-consent">
                        {photo.consent_third_party_ai
                          ? `已授权第三方 AI 处理（${photo.consent_text_version ?? ''}）`
                          : '未授权第三方 AI 处理'}
                      </p>
                      <div className="avatar-slot-actions">
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => setSelectedPhotoId(photo.id)}
                        >
                          查看质量检查
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={isUploading}
                          onClick={() => startReplace(spec.kind)}
                        >
                          替换照片
                        </button>
                        <button
                          type="button"
                          className="secondary danger"
                          disabled={deletingId === photo.id}
                          onClick={() => void removePhoto(photo)}
                        >
                          {deletingId === photo.id ? '删除中…' : '删除'}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className="avatar-dropzone"
                      disabled={isUploading}
                      onClick={() => openPicker(spec.kind)}
                    >
                      <span className="avatar-dropzone-plus" aria-hidden="true">+</span>
                      <span>选择照片</span>
                      <span className="muted">JPG / PNG / WebP · 最大 5 MB</span>
                    </button>
                  )}

                  {isUploading && !draft ? (
                    <p className="muted avatar-slot-uploading">正在上传并检查…</p>
                  ) : null}
                </article>
              )
            })}
          </div>

          <section className="avatar-upload-status">
            <p className="muted">
              {hasFront
                ? '已上传正面全身照片，可以继续下一步（身体参数与三维生成将在下一阶段开放）。'
                : '建议至少上传一张正面全身照片；人脸、侧面、背面照片都是可选的。'}
            </p>
            {missingViews.length > 0 ? (
              <p className="muted">
                尚未上传{missingViews.join('、')}照片：之后生成的对应视角会明确标注为
                <strong>模型推测</strong>，不会当作真实观测。
              </p>
            ) : null}
          </section>

          {selectedPhoto ? (
            <QualityPanel photo={selectedPhoto} onClose={() => setSelectedPhotoId(null)} />
          ) : null}
        </>
      )}
    </section>
  )
}
