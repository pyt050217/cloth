/**
 * 试穿：把服装规格翻译成几何参数。
 *
 * 这一层只做「拍板」，不碰 three.js：所有高度都取自实测的人体关键点
 * （BODY_LANDMARKS），所以领口、下摆、腰线、裤脚在每种身形上都落在
 * 真实的身体位置，而不是按某个固定比例硬写。
 *
 * ## 为什么用「高度图」而不是「筛人体三角形」
 * 第一版从人体网格里挑一部分三角形当布料，边界永远不会正好落在网格的
 * 某排顶点上，下摆两侧必然参差成缺口（2026-12-16 反复实测：
 * 吸附、缝合、双面、换绕序都治不干净）。
 * 现在改为按高度逐层采样身体截面并连成规则网格（garmentGeometry.buildHeightfield），
 * 开口高度由参数直接决定，因此下摆/腰头/裤脚都是精确的水平线。
 *
 * 代价：布料是「贴着身体轮廓的管状」，裤腿分叉处用两块独立的腿管表示，
 * 更接近真实裤装结构，也正好避开裆部。
 */

import {
  BODY_LANDMARKS,
  type VertexInfo,
  RIGHT_ARM_AXIS,
} from './garmentGeometry'
import type { BottomKind, Fit, GarmentSpec, Length, Sleeve } from './spec'

/** 管状布料的参数（对应 buildHeightfield）。 */
export interface TubeSpec {
  yStart: number
  yEnd: number
  layers: number
  sectors: number
  clearance: (y: number) => number
  /** 该高度以下不再采样体表，沿用该高度的环并外扩（裙摆用） */
  freeBelow?: number
  /** 只覆盖部分方位（用于裤腿、单侧部件） */
  include?: (angle: number) => boolean
  /** 采样环心横向偏移（裤腿需要） */
  centerX?: number
  /** 环心搜索范围（避免把另一条腿的顶点算进来） */
  xRange?: [number, number]
}

export interface RegionRule {
  /** 从肤面派生（鞋、领口这类贴合部件仍用它） */
  select: (info: VertexInfo) => boolean
  offset: (info: VertexInfo) => number
  adjust?: (point: { x: number; y: number; z: number }, info: VertexInfo) => void
  snap?: (point: { x: number; y: number; z: number }, info: VertexInfo) => void
  /** 裙摆：从腰线外扩到裙摆 */
  skirt?: { waistY: number; hipY: number; hemY: number; flare: number; clearance: number }
  /** 躯干管状布料（上衣 / 连衣裙上身） */
  torsoTube?: TubeSpec
  /** 裤腿管状布料（每条腿一个） */
  legTubes?: TubeSpec[]
}

const L = BODY_LANDMARKS

/**
 * 层叠顺序的额外放量（米）。
 *
 * 上衣下摆与裤腰在腰腹必然重叠，重叠处谁在外层不能靠「谁本来更宽松」决定：
 * 紧身上衣(7mm) 仍然小于常规裤子(13mm)，结果裤子盖在白色上衣外面，
 * 视觉上像裤腰高到胸口（2026-12-16 实测）。因此给每种单品一个固定的层加量。
 */
const LAYER_CLEARANCE: Record<GarmentSpec['category'], number> = {
  bottom: 0,
  top: 0.018,
  dress: 0.022,
  shoes: 0.004,
}

/** 版型的放量基数（米）。 */
const FIT_CLEARANCE: Record<Fit, number> = {
  tight: 0.008,
  regular: 0.014,
  loose: 0.032,
}


/** 袖长对应的手臂参数终点（0=肩，1=腕）。 */
const SLEEVE_END: Record<Sleeve, number> = {
  none: 0.2,
  short: 0.42,
  long: 0.98,
}

/** 上衣下摆高度（米）。 */
function topHemY(length: Length, fit: Fit): number {
  const base = length === 'short' ? L.waistY + 0.04 : length === 'long' ? L.hipY - 0.06 : L.hipY + 0.015
  return base - (fit === 'loose' ? 0.015 : 0)
}

/**
 * 袖子顶点：沿手臂轴线，且从**肩顶**开始（armT 允许为负）。
 *
 * 早期从 armT>0.04 开始，袖子上缘停在肩关节外侧，
 * 与躯干管之间留出腋下楔形缺口（2026-12-16 实测，正面两腋各露一块黑）。
 * 现在让袖子往肩内延伸一段，与躯干管重叠，缺口消失。
 */
function onArm(info: VertexInfo, tEnd: number): boolean {
  return info.armT > -0.16 && info.armT <= tEnd && info.armDist < 0.11
}

/** 是否属于手臂（含肩部），用于把躯干顶点与手臂顶点分开。 */
function isArmAnywhere(info: VertexInfo): boolean {
  return info.armT > -0.16 && info.armDist < 0.11
}

/** 躯干侧向半宽的判定阈值（含肩部）。 */
const TORSO_X = 0.215

function topRegion(spec: GarmentSpec): RegionRule {
  const fit = spec.fit
  const clearance = FIT_CLEARANCE[fit] + LAYER_CLEARANCE.top
  const sleeve = spec.sleeve ?? 'short'
  const hemY = topHemY(spec.length ?? 'regular', fit)
  const sleeveEnd = SLEEVE_END[sleeve]
  const neckY = L.neckY

  return {
    /**
     * 袖子：只取「躯干管没盖住」的那部分手臂。
     *
     * 早期把肩顶也交给袖子，袖子在腋下/肩前留出一条参差的开放边界，
     * 渲染时露出皮肤，看起来像衣服上有几个洞（2026-12-16 实测：
     * 把布料染绿后，袖根与胸口处处能看到肤色）。
     *
     * 现在躯干管一路包到肩线（肩宽由截面自动给出），袖子从肩关节外侧开始，
     * 与管在肩上重叠一小段。两片都是白色、都朝外，重叠不露缝。
     */
    select: (info) => {
      if (info.y > neckY) return false
      /**
       * 从肩关节略外侧开始（0.06），与躯干管在肩上重叠。
       *
       * 这里试过推到 0.12 想消掉肩窝的碎面，结果袖子整体外移、与躯干管断开，
       * 腋下露出一大片皮肤（2026-12-16 实测）。宁可肩窝有轻微重叠，
       * 也不能断开：重叠只是几处小折面，断开是明显的洞。
       */
      if (info.armT < 0.06) return false
      return onArm(info, sleeveEnd)
    },
    offset: (info) => {
      const shoulder = info.y > L.shoulderY - 0.04 ? 0.005 : 0
      return clearance + shoulder
    },
    // 躯干：高度图管状布料，下摆是一条精确的线
    torsoTube: {
      yStart: neckY,
      yEnd: hemY,
      layers: 26,
      sectors: 44,
      clearance: (y) => {
        // 肩线附近略放大，避免布料切进三角肌
        const shoulder = y > L.shoulderY - 0.03 ? 0.004 : 0
        // 领口收口：越靠近颈根，外推量越小，避免在锁骨处形成一个外翻的硬边。
        // 早期在颈根仍按满放量外推，结果领口像一圈立起来的纸（2026-12-16 实测）。
        if (y > L.neckY - 0.05) {
          const t = Math.min(1, (L.neckY - y) / 0.05)
          return (clearance + shoulder) * (0.35 + 0.65 * t)
        }
        return clearance + shoulder
      },
    },
  }
}

function bottomRegion(spec: GarmentSpec): RegionRule {
  const kind: BottomKind = spec.bottomKind ?? 'trousers'
  const clearance = FIT_CLEARANCE[spec.fit] + LAYER_CLEARANCE.bottom
  if (kind === 'skirt') {
    const hemY = spec.length === 'long' ? L.ankleY + 0.1 : L.kneeY + 0.06
    return {
      select: () => false,
      offset: () => clearance,
      torsoTube: {
        yStart: L.waistY - 0.005,
        yEnd: hemY,
        layers: 20,
        sectors: 40,
        // 臀线以下改用自由环外扩，形成 A 字裙摆
        freeBelow: L.hipY,
        clearance: (y) => {
          if (y >= L.hipY) return clearance
          const t = (L.hipY - y) / Math.max(1e-6, L.hipY - hemY)
          const flare = spec.fit === 'loose' ? 1.5 : spec.fit === 'tight' ? 1.15 : 1.32
          return clearance + (flare - 1) * 0.14 * t
        },
      },
    }
  }
  const isShorts = kind === 'shorts'
  const hemY = isShorts ? L.kneeY + 0.1 : L.ankleY - 0.01
  /**
   * 裤腰落在自然腰线（别抬高）。
   *
   * 曾把腰头上移 3.5 cm 想「盖住上衣下摆」，但那是肋部高度：
   * 叠加 bust_inc / height_inc 形变后裤腰被推到胸口，从白上衣里穿出来，
   * 正面出现几个深色碎片（2026-12-16 由射线检测确认命中的是裤子）。
   * 上衣下摆本来就盖过裤腰，所以腰头回到腰线即可。
   */
  const waistTop = L.waistY + 0.005
  // 每条腿一个管：环心落在该腿中心，采样时只取该腿的顶点
  // 上端要略微盖住臀管的底边（重叠 3 cm），否则两个管之间会露出一圈皮肤
  const legTube = (sign: -1 | 1): TubeSpec => ({
    yStart: L.crotchY + 0.02,
    yEnd: hemY,
    layers: 26,
    sectors: 26,
    clearance: (y) => {
      if (spec.tapered && y < L.ankleY + 0.05) return clearance * 0.5
      return clearance
    },
    centerX: sign * 0.095,
    xRange: sign < 0 ? [-0.30, -0.02] : [0.02, 0.30],
  })
  return {
    // 裤裆以上只做一条覆盖臀部/腰腹的管，分叉以下用两条腿管
    select: () => false,
    offset: () => clearance,
    torsoTube: {
      yStart: waistTop,
      // 臀管一直包到裆部以下（盖住大腿根），腿管再从裆下接上。
      // 早期止于裆上，正面裆部会露出一个深色缺口（2026-12-16 实测）。
      yEnd: L.crotchY - 0.03,
      layers: 12,
      sectors: 36,
      clearance: () => clearance,
    },
    legTubes: [legTube(-1), legTube(1)],
  }
}

function dressRegion(spec: GarmentSpec): RegionRule {
  const clearance = FIT_CLEARANCE[spec.fit] + LAYER_CLEARANCE.dress
  const sleeveEnd = SLEEVE_END[spec.sleeve ?? 'short']
  const hemY = spec.length === 'long' ? L.ankleY + 0.08 : L.kneeY + 0.02
  const flare = spec.fit === 'loose' ? 1.55 : spec.fit === 'tight' ? 1.18 : 1.36
  return {
    select: (info) => {
      if (info.y > L.neckY) return false
      return onArm(info, sleeveEnd)
    },
    offset: (info) => {
      const shoulder = info.y > L.shoulderY - 0.04 ? 0.005 : 0
      return clearance + shoulder
    },
    /**
     * 连衣裙是**一整条**管：从领口一直到裙摆，中间不断开。
     *
     * 早期把上身（颈根→腰）与裙摆（腰→下摆）当成两块独立几何，
     * 结果腰腹处露出皮肤，裙摆还是个空心环（2026-12-16 实测）。
     * 高度图本来就能一层层往下连，直接做成一条最省事也最不容易出错。
     *
     * 腰线以下的放量按 `flare` 逐渐加大，形成 A 字轮廓（不再依体表，而是外扩）。
     */
    torsoTube: {
      yStart: L.neckY,
      yEnd: hemY,
      layers: 30,
      sectors: 44,
      // 臀线以下改自由环：否则会采到大腿截面，裙摆缩成贴腿的窄筒
      freeBelow: L.hipY,
      clearance: (y) => {
        const shoulder = y > L.shoulderY - 0.03 ? 0.004 : 0
        if (y > L.neckY - 0.05) {
          const t = Math.min(1, (L.neckY - y) / 0.05)
          return (clearance + shoulder) * (0.35 + 0.65 * t)
        }
        if (y < L.waistY) {
          // 从腰线到下摆逐渐外扩成 A 字
          const t = Math.min(1, (L.waistY - y) / Math.max(1e-6, L.waistY - hemY))
          return clearance + (flare - 1) * 0.12 * t
        }
        return clearance + shoulder
      },
    },
  }
}

function shoeRegion(spec: GarmentSpec): RegionRule {
  const boot = spec.shoeKind === 'boot'
  const topY = boot ? L.ankleY + 0.22 : L.ankleY + 0.01
  return {
    select: (info) => info.y <= topY && info.y > -0.02,
    offset: () => (boot ? 0.012 : 0.008),
    adjust: (point) => {
      // 鞋底压平：低于 3 mm 的顶点抬到地面上方 3 mm，避免陷进地板
      if (point.y < 0.003) point.y = 0.003
    },
  }
}

/** 规格 → 几何参数。 */
export function regionFor(spec: GarmentSpec): RegionRule {
  switch (spec.category) {
    case 'top':
      return topRegion(spec)
    case 'bottom':
      return bottomRegion(spec)
    case 'dress':
      return dressRegion(spec)
    case 'shoes':
      return shoeRegion(spec)
  }
}

/** 袖子到手臂的哪一段（供调试与文档显示）。 */
export function sleeveEndOf(spec: GarmentSpec): number {
  return SLEEVE_END[spec.sleeve ?? 'short']
}

export { RIGHT_ARM_AXIS, TORSO_X, isArmAnywhere, onArm }
