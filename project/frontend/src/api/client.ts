/**
 * 统一请求封装。
 *
 * 约定（后端契约见 project/docs/mvp-two-day-plan.md §5）：
 * - 所有请求带 Cookie（`credentials: "include"`），身份只来自服务端会话；
 * - 写请求必须带 `X-CSRF-Token`，值与 `csrf_token` Cookie 相同；
 * - 错误体统一为 `{error, message, details?}`，这里转成 `ApiError`；
 * - 401 交给调用方注册的处理函数（回到登录页），不在客户端猜原因。
 */

import type {
  AdvisorResult,
  AvatarConsentNotice,
  AvatarPhoto,
  AvatarPhotoKind,
  Batch,
  DetectResult,
  Garment,
  GarmentPhoto,
  GenerateResult,
  GarmentStat,
  Location,
  ManualWeather,
  Plan,
  User,
  WearEvent,
} from '../types'

const CSRF_COOKIE = 'csrf_token'
const CSRF_HEADER = 'X-CSRF-Token'

export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly details: Record<string, unknown> | undefined

  constructor(
    code: string,
    status: number,
    message: string,
    details?: Record<string, unknown>,
  ) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

let unauthorizedHandler: (() => void) | null = null

/** 注册「会话失效」处理（App 挂载时设置）。 */
export function onUnauthorized(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

function readCookie(name: string): string | null {
  for (const part of document.cookie.split(';')) {
    const [key, ...rest] = part.trim().split('=')
    if (key === name) return decodeURIComponent(rest.join('='))
  }
  return null
}

/** 读 Cookie 里的 CSRF 令牌；没有就先向服务端要一个。 */
export async function ensureCsrf(): Promise<string> {
  const existing = readCookie(CSRF_COOKIE)
  if (existing) return existing
  await fetch('/api/auth/csrf', { credentials: 'include' })
  const token = readCookie(CSRF_COOKIE)
  if (!token) {
    throw new ApiError('csrf_failed', 0, '无法获取 CSRF 令牌，请刷新页面重试')
  }
  return token
}

async function parse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T
  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  if (!response.ok) {
    const error = body as
      | { error?: string; message?: string; details?: Record<string, unknown> }
      | null
    if (response.status === 401 && unauthorizedHandler) unauthorizedHandler()
    throw new ApiError(
      error?.error ?? 'http_error',
      response.status,
      error?.message ?? `请求失败（HTTP ${response.status}）`,
      error?.details,
    )
  }
  return body as T
}

async function request<T>(
  method: string,
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(path, {
    ...init,
    method,
    credentials: 'include',
    headers: { Accept: 'application/json', ...(init.headers ?? {}) },
  })
  return parse<T>(response)
}

async function sendJson<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    [CSRF_HEADER]: await ensureCsrf(),
  }
  return request<T>(method, path, {
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

async function sendForm<T>(path: string, form: FormData): Promise<T> {
  // 不要手动设置 Content-Type：浏览器要自己带 multipart boundary。
  return request<T>('POST', path, {
    headers: { [CSRF_HEADER]: await ensureCsrf() },
    body: form,
  })
}

/** 统一把异常转成可展示文案。 */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const details = error.details
    if (details && Array.isArray(details.missing)) {
      return `${error.message}（缺少：${(details.missing as string[]).join('、')}）`
    }
    return error.message
  }
  // 网络层失败（后端未启动、断网、代理不可达）只有浏览器的英文原文，
  // 直接展示「Failed to fetch」对用户没有意义；转成可读说明。
  if (error instanceof TypeError) {
    return '网络异常，无法连接服务器。请确认后端已启动后重试。'
  }
  if (error instanceof Error) return error.message
  return '发生未知错误'
}

// ---- 认证 ----

export async function register(
  username: string,
  password: string,
): Promise<User> {
  await ensureCsrf()
  const data = await sendJson<{ user: User }>('POST', '/api/auth/register', {
    username,
    password,
  })
  return data.user
}

export async function login(
  username: string,
  password: string,
): Promise<User> {
  await ensureCsrf()
  const data = await sendJson<{ user: User }>('POST', '/api/auth/login', {
    username,
    password,
  })
  return data.user
}

export async function logout(): Promise<void> {
  await sendJson<void>('POST', '/api/auth/logout')
}

/** 当前会话用户；未登录返回 null（401 不算异常）。 */
export async function currentUser(): Promise<User | null> {
  try {
    const data = await request<{ user: User }>('GET', '/api/auth/me')
    return data.user
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

// ---- 地点 ----

export async function listLocations(): Promise<Location[]> {
  const data = await request<{ locations: Location[] }>('GET', '/api/locations')
  return data.locations
}

export async function createLocation(input: {
  name: string
  city?: string
  latitude?: number
  longitude?: number
}): Promise<Location> {
  const data = await sendJson<{ location: Location }>(
    'POST',
    '/api/locations',
    input,
  )
  return data.location
}

export async function setCurrentLocation(id: string): Promise<Location> {
  const data = await sendJson<{ location: Location }>(
    'PUT',
    `/api/locations/${id}/current`,
  )
  return data.location
}

// ---- 衣橱 ----

export async function listGarments(locationId?: string): Promise<Garment[]> {
  const query = locationId ? `?location_id=${encodeURIComponent(locationId)}` : ''
  const data = await request<{ garments: Garment[] }>(
    'GET',
    `/api/garments${query}`,
  )
  return data.garments
}

export async function deleteGarment(garmentId: string): Promise<void> {
  await sendJson<void>('DELETE', `/api/garments/${garmentId}`)
}

export async function listGarmentPhotos(
  garmentId: string,
): Promise<GarmentPhoto[]> {
  const data = await request<{ photos: GarmentPhoto[] }>(
    'GET',
    `/api/garments/${garmentId}/photos`,
  )
  return data.photos
}

// ---- 照片识别 ----

export type BatchKind = 'single_garment' | 'daily_photo'

export interface UploadedBatch {
  batch: Batch
}

/** 上传 1–3 张（单件）或 1–8 张（日常）照片。 */
export async function uploadBatch(
  files: File[],
  kind: BatchKind = 'single_garment',
): Promise<Batch> {
  const form = new FormData()
  form.append('kind', kind)
  for (const file of files) form.append('images', file)
  const data = await sendForm<UploadedBatch>('/api/photos/batches', form)
  return data.batch
}

/** 带进度回调的上传：用 XHR 上报上传百分比（fetch 无法拿到上传进度）。 */
export async function uploadBatchWithProgress(
  files: File[],
  kind: BatchKind,
  onProgress: (percent: number) => void,
): Promise<Batch> {
  const form = new FormData()
  form.append('kind', kind)
  for (const file of files) form.append('images', file)
  const token = await ensureCsrf()

  return new Promise<Batch>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/photos/batches')
    xhr.withCredentials = true
    xhr.setRequestHeader(CSRF_HEADER, token)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100))
      }
    }
    xhr.onload = () => {
      let body: unknown = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        body = null
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve((body as UploadedBatch).batch)
        return
      }
      const error = body as
        | { error?: string; message?: string; details?: Record<string, unknown> }
        | null
      if (xhr.status === 401 && unauthorizedHandler) unauthorizedHandler()
      reject(
        new ApiError(
          error?.error ?? 'http_error',
          xhr.status,
          error?.message ?? `上传失败（HTTP ${xhr.status}）`,
          error?.details,
        ),
      )
    }
    xhr.onerror = () =>
      reject(
        new ApiError('network_error', 0, '上传失败，请检查网络后重试'),
      )
    xhr.send(form)
  })
}

export async function detectBatch(batchId: string): Promise<DetectResult> {
  return sendJson<DetectResult>(
    'POST',
    `/api/photos/batches/${batchId}/detect`,
  )
}

/** 按服务端保存的可信坐标裁剪区域；返回每个区域的裁剪 URL。 */
export async function createCrops(
  batchId: string,
  regionIds: string[],
): Promise<Record<string, string>> {
  const data = await sendJson<{
    crops: { region_id: string; url: string }[]
    skipped: { region_id: string; reason: string }[]
  }>('POST', `/api/photos/batches/${batchId}/crops`, {
    region_ids: regionIds,
  })
  const urls: Record<string, string> = {}
  for (const crop of data.crops) urls[crop.region_id] = crop.url
  return urls
}

export interface GarmentDraft {
  name: string
  category: string
  location_id: string
  wash_status: string
  color?: string
  style_tags?: string[]
  warmth_level?: number
  price_cents?: number
}

export interface BatchCreateItem {
  fields: GarmentDraft
  photo_ids: string[]
}

/** 一次确认多件正式衣物（一张日常照片可检出多件）。 */
export async function createGarmentsBatch(
  batchId: string,
  items: BatchCreateItem[],
): Promise<{ garment: Garment; photos: GarmentPhoto[] }[]> {
  const data = await sendJson<{
    garments: { garment: Garment; photos: GarmentPhoto[] }[]
  }>('POST', '/api/garments/batch', { batch_id: batchId, items })
  return data.garments
}

export interface CreateGarmentInput {
  batch_id: string
  photo_ids: string[]
  name: string
  category: string
  location_id: string
  wash_status: string
  color?: string
  style_tags?: string[]
  warmth_level?: number
  price_cents?: number
}

export async function createGarment(
  input: CreateGarmentInput,
): Promise<{ garment: Garment; photos: GarmentPhoto[] }> {
  const form = new FormData()
  form.append('batch_id', input.batch_id)
  for (const photoId of input.photo_ids) form.append('photo_ids', photoId)
  form.append('name', input.name)
  form.append('category', input.category)
  form.append('location_id', input.location_id)
  form.append('wash_status', input.wash_status)
  if (input.color) form.append('color', input.color)
  if (input.style_tags && input.style_tags.length > 0) {
    form.append('style_tags', input.style_tags.join(','))
  }
  if (input.warmth_level !== undefined) {
    form.append('warmth_level', String(input.warmth_level))
  }
  if (input.price_cents !== undefined) {
    form.append('price_cents', String(input.price_cents))
  }
  return sendForm<{ garment: Garment; photos: GarmentPhoto[] }>(
    '/api/garments',
    form,
  )
}

// ---- 穿搭生成 ----

export interface WeatherLookup {
  weather: {
    temperature_c: number
    apparent_temperature_c: number
    precipitation_mm: number
    wind_speed_kmh: number
    weather_code: number
    precipitation_probability: number
    source: string
    fetched_at: string | null
  }
  coordinates?: { latitude: number; longitude: number }
}

/** 按已有地点的 id 取天气；未关联坐标时抛出带 missing 的 ApiError。 */
export async function fetchLocationWeather(
  locationId: string,
): Promise<WeatherLookup> {
  return request<WeatherLookup>('GET', `/api/locations/${locationId}/weather`)
}

/** 按浏览器坐标临时取一次天气；不落库。 */
export async function fetchCoordinateWeather(
  latitude: number,
  longitude: number,
): Promise<WeatherLookup> {
  return sendJson<WeatherLookup>(
    'POST',
    '/api/locations/by-coordinates/weather',
    { latitude, longitude },
  )
}

export async function generateOutfits(
  locationId: string,
  activityTag: string,
  manualWeather?: ManualWeather,
): Promise<GenerateResult> {
  const body: Record<string, unknown> = {
    location_id: locationId,
    activity_tag: activityTag,
  }
  // 手动天气只作用于本次生成；不传则用自动天气。
  if (manualWeather) body.manual_weather = manualWeather
  return sendJson<GenerateResult>('POST', '/api/outfits/generate', body)
}

// ---- 每日穿搭计划 ----

export async function listPlans(day: string): Promise<Plan[]> {
  const data = await request<{ plans: Plan[] }>(
    'GET',
    `/api/plans?date=${encodeURIComponent(day)}`,
  )
  return data.plans
}

export async function createPlan(input: {
  date: string
  location_id: string
  activity_tag: string
  garment_ids: string[]
  reason?: string
}): Promise<Plan> {
  const data = await sendJson<{ plan: Plan }>('POST', '/api/plans', input)
  return data.plan
}

export async function updatePlan(
  planId: string,
  input: { garment_ids: string[]; reason?: string; activity_tag?: string },
): Promise<Plan> {
  const data = await sendJson<{ plan: Plan }>(
    'PUT',
    `/api/plans/${planId}`,
    input,
  )
  return data.plan
}

export async function deletePlan(planId: string): Promise<void> {
  await sendJson<void>('DELETE', `/api/plans/${planId}`)
}

// ---- 实际穿着 ----

export async function confirmWear(input: {
  date: string
  garment_ids: string[]
  idempotency_key: string
  activity_tag?: string
}): Promise<WearEvent> {
  const data = await sendJson<{ wear_event: WearEvent }>(
    'POST',
    '/api/wears',
    input,
  )
  return data.wear_event
}

export async function revokeWear(eventId: string): Promise<WearEvent> {
  const data = await sendJson<{ wear_event: WearEvent }>(
    'DELETE',
    `/api/wears/${eventId}`,
  )
  return data.wear_event
}

export async function listWearEvents(day?: string): Promise<WearEvent[]> {
  const query = day ? `?date=${encodeURIComponent(day)}` : ''
  const data = await request<{ wear_events: WearEvent[] }>(
    'GET',
    `/api/wears${query}`,
  )
  return data.wear_events
}

export async function garmentSummary(
  sort?: 'cpw' | 'wear',
): Promise<{ items: GarmentStat[]; total_price_cents: number }> {
  const query = sort ? `?sort=${sort}` : ''
  return request<{ items: GarmentStat[]; total_price_cents: number }>(
    'GET',
    `/api/wears/summary${query}`,
  )
}

/** 基于本人衣橱生成购衣建议（无副作用）。 */
export async function fetchShoppingSuggestions(): Promise<AdvisorResult> {
  return sendJson<AdvisorResult>('POST', '/api/advisor/suggestions')
}

/** 修改洗涤状态；带版本号做乐观并发（409/400 时不覆盖他人最新选择）。 */
export async function updateWashStatus(
  garmentId: string,
  washStatus: string,
  expectedVersion: number,
): Promise<Garment> {
  const data = await sendJson<{ garment: Garment }>(
    'PATCH',
    `/api/garments/${garmentId}`,
    { wash_status: washStatus, expected_wash_version: expectedVersion },
  )
  return data.garment
}

/** 更新衣物价格（元 → 分在调用方转换，这里接收分）。 */
export async function updateGarmentPrice(
  garmentId: string,
  priceCents: number | null,
): Promise<Garment> {
  const data = await sendJson<{ garment: Garment }>(
    'PATCH',
    `/api/garments/${garmentId}`,
    { price_cents: priceCents },
  )
  return data.garment
}

// ---- 个人形象 · 私有照片（Stage 20C-2 Phase 2） ----

export async function getAvatarConsentNotice(): Promise<AvatarConsentNotice> {
  return request<AvatarConsentNotice>('GET', '/api/avatars/consent-notice')
}

export async function listAvatarPhotos(): Promise<AvatarPhoto[]> {
  const data = await request<{ photos: AvatarPhoto[] }>('GET', '/api/avatars/photos')
  return data.photos
}

export interface UploadAvatarPhotoOptions {
  /** 独立勾选的第三方 AI 处理授权（默认 false）。 */
  consentThirdPartyAi?: boolean
  consentVersion?: string
}

/** 上传一张私有个人照片；服务端做规范化、去 EXIF、质量检查与私有保存。 */
export async function uploadAvatarPhoto(
  file: File,
  photoKind: AvatarPhotoKind,
  options: UploadAvatarPhotoOptions = {},
): Promise<AvatarPhoto> {
  const form = new FormData()
  form.append('photo_kind', photoKind)
  form.append('image', file)
  if (options.consentThirdPartyAi) {
    form.append('consent_third_party_ai', 'true')
    if (options.consentVersion) form.append('consent_version', options.consentVersion)
  }
  const data = await sendForm<{ photo: AvatarPhoto }>('/api/avatars/photos', form)
  return data.photo
}

export async function deleteAvatarPhoto(photoId: string): Promise<void> {
  await sendJson<void>('DELETE', `/api/avatars/photos/${photoId}`)
}
