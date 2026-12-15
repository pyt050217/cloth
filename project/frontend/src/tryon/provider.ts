/**
 * 虚拟试穿的服务提供者接口。
 *
 * 当前只有浏览器端预览（BrowserPreviewProvider）是真实可用的；本地 VTON
 * （算力不足）与云端 VTON（未开通）只提供接口与测试替身，避免出现「看起来
 * 生成了、其实没有」的假结果。
 *
 * 约定：
 * - `available()` 必须如实反映当前部署是否真的能跑。
 * - 不可用时调用方必须显示原因，不得回退到编造的结果。
 */

/** 用户手动圈出的衣物区域（归一化 0–1），用于自动抠图失败时的回退。 */
export interface ManualCrop {
  x: number
  y: number
  width: number
  height: number
}

export interface TryOnGarment {
  id: string
  name: string
  category: string
  photoUrl: string
  /** 可选：用户手动裁剪区域；提供时跳过自动包围盒。 */
  manualCrop?: ManualCrop | null
}

export interface TryOnRequest {
  /** 用户选中的真实衣物（来自衣橱），带照片 URL 与类别。 */
  garment: TryOnGarment
  /** 可选：同时试穿的下装（上衣 + 裤装组合）。 */
  plusBottom?: TryOnGarment | null
  /** 当前个人形象参数（与参数化人体一致）。 */
  avatar: {
    heightCm: number
    weightKg: number
    skin: string
    bodyType: string
    bustCm: number | null
    waistCm: number | null
    hipCm: number | null
  }
}

export interface TryOnResult {
  /** 结果图（PNG data URL 或 blob URL） */
  imageUrl: string
  /** 使用的提供者，用于界面标注。 */
  provider: string
  /** 是否为精确三维布料仿真；本项目的浏览器预览恒为 false。 */
  exactClothSimulation: boolean
  /** 处理耗时（毫秒） */
  elapsedMs: number
  /** 额外说明（例如某类衣物暂不支持）。 */
  note?: string
}

export interface VirtualTryOnProvider {
  /** 稳定标识，用于界面与日志。 */
  readonly id: string
  /** 界面显示名称。 */
  readonly label: string
  /** 是否在此部署中真正可用。 */
  available(): Promise<{ ok: true } | { ok: false; reason: string }>
  /** 生成试穿预览。不可用时应抛错而不是返回占位图。 */
  generate(request: TryOnRequest): Promise<TryOnResult>
}

const NOT_SUPPORTED_CATEGORIES = new Set(['shoes', 'bag', 'accessories', 'outerwear'])

/** 把衣橱类别映射到浏览器预览支持的类别。 */
export function browserKindFor(category: string): 'top' | 'bottom' | 'dress' | null {
  if (category === 'top') return 'top'
  if (category === 'bottom' || category === 'shoes') return category === 'bottom' ? 'bottom' : null
  if (category === 'dress') return 'dress'
  return null
}

export function isCategorySupported(category: string): boolean {
  return !NOT_SUPPORTED_CATEGORIES.has(category) && browserKindFor(category) !== null
}

/** 未开通的提供者：明确报「未配置」，绝不返回假结果。 */
export class UnavailableProvider implements VirtualTryOnProvider {
  readonly id: string
  readonly label: string
  private readonly reason: string

  constructor(id: string, label: string, reason: string) {
    this.id = id
    this.label = label
    this.reason = reason
  }

  async available(): Promise<{ ok: false; reason: string }> {
    return { ok: false, reason: this.reason }
  }

  async generate(): Promise<TryOnResult> {
    throw new Error(this.reason)
  }
}

/** 供实现者复用的结果类型别名。 */
export type TryOnProviderResultBase = TryOnResult

/** 测试替身：只在测试中使用，返回固定的 1×1 透明图并标记为 test。 */
export class FakeProvider implements VirtualTryOnProvider {
  readonly id = 'test'
  readonly label = '测试替身'
  async available(): Promise<{ ok: true }> {
    return { ok: true }
  }
  async generate(request: TryOnRequest): Promise<TryOnResult> {
    return {
      imageUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
      provider: 'test',
      exactClothSimulation: false,
      elapsedMs: 0,
      note: `测试替身，未真正处理 ${request.garment.name}`,
    }
  }
}
