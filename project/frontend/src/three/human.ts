/**
 * 3D 人体与服装模型的程序化构建（three 几何体）。
 *
 * 为什么不用现成 GLB：本项目的 3D 模型全部为自建几何体，来源与许可是
 * “AI Wardrobe 项目自建、无第三方资产”，记录见 docs/3d-assets.md。
 * 人体按成年人的正常比例（约 7.5 头身、身高 1.75 m 基准）拼装，
 * 并预留身高与体型参数；服装是贴合对应身体部位的独立网格，
 * 通过 props 切换，**不是**把二维图片贴在人体上。
 */

import * as THREE from 'three'

export type BodyType = 'slim' | 'regular' | 'broad'
export type ClothingCategory = 'top' | 'bottom' | 'skirt' | 'dress' | 'shoes'

export interface BodyShape {
  /** 身高（米）。第一版允许 1.5–2.0。 */
  heightM: number
  /** 体型：影响肩宽、胸围与腰部宽度。 */
  bodyType: BodyType
}

export const DEFAULT_BODY: BodyShape = { heightM: 1.75, bodyType: 'regular' }

const BODY_TYPE_FACTOR: Record<BodyType, { shoulder: number; waist: number }> = {
  slim: { shoulder: 0.88, waist: 0.9 },
  regular: { shoulder: 1, waist: 1 },
  broad: { shoulder: 1.16, waist: 1.14 },
}

const SKIN = '#e8c4a2'
const HAIR = '#2b2118'

export interface BodyDimensions {
  /** 所有部件按此缩放（以 1.75 m 基准的人体为 1）。 */
  scale: number
  shoulderWidth: number
  waistWidth: number
  torsoHeight: number
  headRadius: number
}

export function bodyDimensions(shape: BodyShape): BodyDimensions {
  const factor = BODY_TYPE_FACTOR[shape.bodyType] ?? BODY_TYPE_FACTOR.regular
  const scale = shape.heightM / 1.75
  return {
    scale,
    shoulderWidth: 0.42 * factor.shoulder,
    waistWidth: 0.3 * factor.waist,
    torsoHeight: 0.56,
    headRadius: 0.108,
  }
}

/** 服装的主色（衣物有颜色字段时优先用颜色名映射，否则用中性色）。 */
export interface ClothingStyle {
  color: string
}

const NEUTRAL: Record<ClothingCategory, string> = {
  top: '#5b7cae',
  bottom: '#3b4252',
  skirt: '#a0526d',
  dress: '#6b4f8a',
  shoes: '#2f2f33',
}

export function neutralColor(category: ClothingCategory): string {
  return NEUTRAL[category]
}

/**
 * 把中文/英文颜色名映射成可渲染的十六进制颜色。
 *
 * 只用于**示意** 3D 模型，绝不冒充真实商品颜色；
 * 未识别的颜色回退到类别中性色。
 */
export function colorToHex(name: string | null | undefined, category: ClothingCategory): string {
  if (!name) return neutralColor(category)
  const value = name.trim().toLowerCase()
  const table: Record<string, string> = {
    黑: '#1f1f22', 黑色: '#1f1f22', black: '#1f1f22',
    白: '#f4f4f2', 白色: '#f4f4f2', white: '#f4f4f2',
    灰: '#8a8f98', 灰色: '#8a8f98', gray: '#8a8f98', grey: '#8a8f98',
    米: '#d9cdb8', 米色: '#d9cdb8', beige: '#d9cdb8',
    蓝: '#3d6fb4', 蓝色: '#3d6fb4', blue: '#3d6fb4',
    藏青: '#28324e', navy: '#28324e',
    棕: '#7a5230', 棕色: '#7a5230', brown: '#7a5230',
    红: '#b03a3a', 红色: '#b03a3a', red: '#b03a3a',
    绿: '#3f7a4f', 绿色: '#3f7a4f', green: '#3f7a4f',
    黄: '#d9b23c', 黄色: '#d9b23c', yellow: '#d9b23c',
    粉: '#d98fa8', 粉色: '#d98fa8', pink: '#d98fa8',
    紫: '#6b4f8a', 紫色: '#6b4f8a', purple: '#6b4f8a',
    橙: '#d97b3c', 橙色: '#d97b3c', orange: '#d97b3c',
  }
  for (const [key, hex] of Object.entries(table)) {
    if (value.includes(key)) return hex
  }
  return neutralColor(category)
}

/* ------------------------------------------------------------------ */
/* 人体                                                                */
/* ------------------------------------------------------------------ */

export interface HumanParts {
  legs: THREE.Object3D[]
  torso: THREE.Object3D
  head: THREE.Object3D
}

function mat(color: string, roughness = 0.75): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({ color, roughness, metalness: 0.02 })
}

/**
 * 构建一个可旋转观察的全身人体（3D 网格）。
 *
 * 返回的 group 以脚底为原点、身高中轴在 y 轴：
 * 相机围绕它旋转即可得到正面 / 侧面 / 背面。
 */
export function buildHuman(shape: BodyShape): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'human'

  const skin = mat(SKIN)
  const hair = mat(HAIR)
  const shoe = mat('#22262b', 0.6)

  // ---- 头（球体 + 脖子圆柱）----
  const head = new THREE.Mesh(new THREE.SphereGeometry(dim.headRadius, 32, 24), skin)
  head.scale.set(0.92, 1.12, 1)
  head.position.y = 1.56
  group.add(head)

  const hairCap = new THREE.Mesh(
    new THREE.SphereGeometry(dim.headRadius * 1.02, 32, 16, 0, Math.PI * 2, 0, Math.PI * 0.55),
    hair,
  )
  hairCap.scale.set(0.94, 1.14, 1.02)
  hairCap.position.y = 1.565
  group.add(hairCap)

  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.062, 0.12, 16), skin)
  neck.position.y = 1.43
  group.add(neck)

  // ---- 躯干：用胶囊/圆柱组合出肩、胸、腰 ----
  const torso = new THREE.Group()
  torso.name = 'torso'

  const chest = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.shoulderWidth / 2, dim.waistWidth / 2, 0.34, 24),
    skin,
  )
  chest.position.y = 1.24
  torso.add(chest)

  const abdomen = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.waistWidth / 2, dim.waistWidth / 2 + 0.03, 0.2, 24),
    skin,
  )
  abdomen.position.y = 1.0
  torso.add(abdomen)

  const shoulders = new THREE.Mesh(
    new THREE.SphereGeometry(dim.shoulderWidth / 2, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2),
    skin,
  )
  shoulders.scale.set(1, 0.55, 0.7)
  shoulders.position.y = 1.4
  torso.add(shoulders)
  group.add(torso)

  // ---- 手臂（上臂 + 前臂）----
  const arm = (side: 1 | -1) => {
    const limb = new THREE.Group()
    const upper = new THREE.Mesh(new THREE.CapsuleGeometry(0.045, 0.24, 8, 12), skin)
    upper.position.set(side * (dim.shoulderWidth / 2 + 0.02), 1.2, 0)
    limb.add(upper)
    const fore = new THREE.Mesh(new THREE.CapsuleGeometry(0.038, 0.24, 8, 12), skin)
    fore.position.set(side * (dim.shoulderWidth / 2 + 0.035), 0.92, 0)
    limb.add(fore)
    return limb
  }
  group.add(arm(1), arm(-1))

  // ---- 腿（大腿 + 小腿 + 脚）----
  const legs: THREE.Object3D[] = []
  const leg = (side: 1 | -1) => {
    const limb = new THREE.Group()
    const thigh = new THREE.Mesh(new THREE.CapsuleGeometry(0.075, 0.38, 8, 14), skin)
    thigh.position.set(side * 0.095, 0.72, 0)
    limb.add(thigh)
    const shin = new THREE.Mesh(new THREE.CapsuleGeometry(0.055, 0.36, 8, 14), skin)
    shin.position.set(side * 0.095, 0.28, 0)
    limb.add(shin)
    const foot = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.06, 0.22), shoe)
    foot.position.set(side * 0.095, 0.03, 0.05)
    limb.add(foot)
    legs.push(limb)
    return limb
  }
  group.add(leg(1), leg(-1))

  // ---- 身高缩放：以脚底为原点，直接整体缩放 ----
  group.scale.setScalar(dim.scale)
  group.userData.dimensions = dim
  return group
}

/* ------------------------------------------------------------------ */
/* 服装                                                                */
/* ------------------------------------------------------------------ */

function addOutline(group: THREE.Group, color: string): void {
  group.traverse((child) => {
    if (child instanceof THREE.Mesh) {
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(child.geometry, 25),
        new THREE.LineBasicMaterial({ color: new THREE.Color(color).multiplyScalar(0.55) }),
      )
      child.add(edges)
    }
  })
}

/** 上衣：覆盖躯干与上臂的短袖 / 长袖轮廓。 */
export function buildTop(shape: BodyShape, style: ClothingStyle): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'clothing-top'

  const cloth = new THREE.MeshStandardMaterial({
    color: style.color,
    roughness: 0.9,
    metalness: 0,
  })

  const body = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.shoulderWidth / 2 + 0.028, dim.waistWidth / 2 + 0.03, 0.42, 24),
    cloth,
  )
  body.position.y = 1.22
  group.add(body)

  for (const side of [1, -1] as const) {
    const sleeve = new THREE.Mesh(new THREE.CapsuleGeometry(0.055, 0.14, 8, 12), cloth)
    sleeve.position.set(side * (dim.shoulderWidth / 2 + 0.02), 1.36, 0)
    group.add(sleeve)
  }

  group.scale.setScalar(dim.scale)
  addOutline(group, style.color)
  return group
}

/** 下装：腰到脚踝的裤腿。 */
export function buildBottom(shape: BodyShape, style: ClothingStyle): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'clothing-bottom'

  const cloth = new THREE.MeshStandardMaterial({
    color: style.color,
    roughness: 0.92,
    metalness: 0,
  })

  const hip = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.waistWidth / 2 + 0.03, dim.waistWidth / 2 + 0.02, 0.18, 24),
    cloth,
  )
  hip.position.y = 0.82
  group.add(hip)

  for (const side of [1, -1] as const) {
    const trouser = new THREE.Mesh(new THREE.CapsuleGeometry(0.085, 0.62, 8, 14), cloth)
    trouser.position.set(side * 0.095, 0.45, 0)
    group.add(trouser)
  }

  group.scale.setScalar(dim.scale)
  addOutline(group, style.color)
  return group
}

/** 裙子：上窄下宽的锥台，独立于裤子。 */
export function buildSkirt(shape: BodyShape, style: ClothingStyle): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'clothing-skirt'

  const cloth = new THREE.MeshStandardMaterial({
    color: style.color,
    roughness: 0.9,
    metalness: 0,
  })

  const skirt = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.waistWidth / 2 + 0.02, 0.34, 0.62, 28, 1, true),
    cloth,
  )
  skirt.position.y = 0.55
  group.add(skirt)

  group.scale.setScalar(dim.scale)
  addOutline(group, style.color)
  return group
}

/** 连衣裙：上身 + 连接裙摆的一体轮廓（不叠加裤子）。 */
export function buildDress(shape: BodyShape, style: ClothingStyle): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'clothing-dress'

  const cloth = new THREE.MeshStandardMaterial({
    color: style.color,
    roughness: 0.9,
    metalness: 0,
  })

  const bodice = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.shoulderWidth / 2 + 0.026, dim.waistWidth / 2 + 0.02, 0.44, 24),
    cloth,
  )
  bodice.position.y = 1.2
  group.add(bodice)

  const flare = new THREE.Mesh(
    new THREE.CylinderGeometry(dim.waistWidth / 2 + 0.02, 0.36, 0.7, 28, 1, true),
    cloth,
  )
  flare.position.y = 0.6
  group.add(flare)

  group.scale.setScalar(dim.scale)
  addOutline(group, style.color)
  return group
}

/** 鞋：两只贴合脚位的鞋面。 */
export function buildShoes(shape: BodyShape, style: ClothingStyle): THREE.Group {
  const dim = bodyDimensions(shape)
  const group = new THREE.Group()
  group.name = 'clothing-shoes'

  const cloth = new THREE.MeshStandardMaterial({
    color: style.color,
    roughness: 0.6,
    metalness: 0.05,
  })

  for (const side of [1, -1] as const) {
    const shoe = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.075, 0.24), cloth)
    shoe.position.set(side * 0.095, 0.04, 0.05)
    group.add(shoe)
  }

  group.scale.setScalar(dim.scale)
  addOutline(group, style.color)
  return group
}

export function buildClothing(
  category: ClothingCategory,
  shape: BodyShape,
  style: ClothingStyle,
): THREE.Group {
  switch (category) {
    case 'top':
      return buildTop(shape, style)
    case 'bottom':
      return buildBottom(shape, style)
    case 'skirt':
      return buildSkirt(shape, style)
    case 'dress':
      return buildDress(shape, style)
    case 'shoes':
      return buildShoes(shape, style)
  }
}

export const CLOTHING_LABELS: Record<ClothingCategory, string> = {
  top: '上衣',
  bottom: '裤子',
  skirt: '裙子',
  dress: '连衣裙',
  shoes: '鞋子',
}
