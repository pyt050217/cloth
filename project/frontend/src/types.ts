export type Category =
  | 'top'
  | 'bottom'
  | 'dress'
  | 'shoes'
  | 'outerwear'
  | 'bag'
  | 'accessories'
export type WashStatus = 'available' | 'needs_wash'

export interface User {
  id: string
  username: string
  created_at: string | null
}

export interface Location {
  id: string
  name: string
  city: string | null
  latitude: number | null
  longitude: number | null
  is_current: boolean
}

export interface Garment {
  id: string
  name: string
  category: Category
  location_id: string
  wash_status: WashStatus
  wash_state_version: number
  color: string | null
  style_tags: string[]
  warmth_level: number | null
  price_cents: number | null
  confirmation_status: string
  ownership_status: string
  deleted_at: string | null
}

export interface GarmentPhoto {
  id: string
  url: string
  position: number
  source_type: string
  created_at: string
}

export interface BatchImage {
  id: string
  width: number
  height: number
  url: string
}

export interface Batch {
  id: string
  kind: 'single_garment' | 'daily_photo'
  status: string
  created_at: string
  expires_at: string
  images: BatchImage[]
}

export interface RegionSuggestions {
  category: string | null
  color: string | null
  style_tags: string[]
  warmth_level: number | null
}

export interface Region {
  id: string
  image_id: string
  crop: { x: number; y: number; w: number; h: number }
  suggested: RegionSuggestions
  confidence: string | null
  crop_url: string | null
  warning: string | null
}

export interface DetectResult {
  batch_id: string
  kind: string
  status: string
  images: BatchImage[]
  regions: Region[]
  notes: string[]
}

export interface LookItem {
  garment_id: string
  category: string
}

export interface Look {
  items: LookItem[]
  reason: string
}

export interface Weather {
  temperature_c: number
  apparent_temperature_c: number
  precipitation_mm: number
  wind_speed_kmh: number
  weather_code: number
  temp_max_c: number
  temp_min_c: number
  precipitation_probability: number
  source: string
  fetched_at: string | null
}

export const WEATHER_CONDITIONS = [
  '晴',
  '多云',
  '阴',
  '小雨',
  '中雨',
  '大雨',
  '雷雨',
  '雪',
  '雾',
  '大风',
] as const

export interface ManualWeather {
  temperature_c: number
  condition: string
  apparent_temperature_c?: number
  wind_speed_kmh?: number
  precipitation_mm?: number
}

export interface GenerateResult {
  looks: Look[]
  insufficient_note: string
  weather: Weather | null
}

export const CATEGORY_LABELS: Record<Category, string> = {
  top: '上衣',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋',
  outerwear: '外套',
  bag: '包',
  accessories: '配饰',
}

export const WASH_LABELS: Record<WashStatus, string> = {
  available: '可穿',
  needs_wash: '待洗',
}

export const ACTIVITY_TAGS = ['上课', '通勤', '聚会', '运动', '正式'] as const

export interface PlanItem {
  garment_id: string
  category: string
}

export interface Plan {
  id: string
  date: string
  slot: number
  activity_tag: string
  reason: string | null
  location_id: string
  items: PlanItem[]
}

export interface WearEventItem {
  garment_id: string
}

export interface WearEvent {
  id: string
  date: string
  status: string
  idempotency_key: string
  items: WearEventItem[]
}

export interface GarmentStat {
  garment_id: string
  name: string
  category: string
  price_cents: number | null
  wear_days: number
  last_worn: string | null
  cpw_status: string
  cpw: string | null
  cpw_reason: string | null
}

export interface ShoppingSuggestion {
  name: string
  category: string
  category_label: string
  color: string
  warmth_level: number
  fit: string
  priority: string
  reason: string
  gap: string
}

export interface AdvisorProfile {
  total: number
  by_category: Record<string, number>
  by_color: Record<string, number>
  by_warmth: Record<string, number>
  by_fit: Record<string, number>
  missing_basic_colors: Record<string, string[]>
}

export interface AdvisorResult {
  profile: {
    total: number
    by_category: Record<string, number>
    by_color: Record<string, number>
    by_warmth: Record<string, number>
    by_fit: Record<string, number>
    missing_basic_colors: Record<string, string[]>
  }
  suggestions: ShoppingSuggestion[]
  note: string | null
}

// ---- 个人形象 · 私有照片（Stage 20C-2 Phase 2） ----

export type AvatarPhotoKind =
  | 'face'
  | 'front_full_body'
  | 'side_full_body'
  | 'back_full_body'

export interface AvatarQualityCheck {
  id: string
  status: 'ok' | 'warn'
  detail: string
}

export interface AvatarManualCheck {
  id: string
  label: string
}

export interface AvatarQualityReport {
  method: string
  photo_kind: string
  overall: 'ok' | 'warn' | 'poor'
  checks: AvatarQualityCheck[]
  warnings: string[]
  manual_checks_required: AvatarManualCheck[]
  note: string
}

export interface AvatarPhoto {
  id: string
  photo_kind: AvatarPhotoKind
  url: string
  mime_type: string
  width: number
  height: number
  byte_size: number
  sha256: string
  quality_report: AvatarQualityReport
  consent_third_party_ai: boolean
  consent_text_version: string | null
  consent_recorded_at: string | null
  created_at: string
}

export interface AvatarConsentNotice {
  version: string
  text: string
}
