/**
 * 成品服装渲染：直接加载 Blender 离线做好的「人体 + 服装」GLB。
 *
 * ## 为什么改成这条路
 * 之前是「人体表面实时生成服装」（torsoTube / buildTop / buildTrousers）。
 * 产品负责人实际查看后判定不合格：衣服破碎、接缝异常、裤装高度错误、
 * 异常花斑。这些都是**运行时用数学生成服装**的固有缺陷——按高度采样身体截面，
 * 边界永远参差，多块管之间必然共面。
 *
 * 现在改成：Blender + MPFB 离线把 CC0 成品服装穿到基础人体上并导出 GLB，
 * 浏览器只负责加载与渲染。服装是成品网格，拓扑、UV、法线、版型都由
 * Blender 保证，不再有运行时生成的破洞。
 *
 * ## 资产来源
 * - 人体：MPFB 2.0.18 生成的 hm08 基础网格（CC0），已应用 MASK 修改器
 * - 白 T 恤：`toigo_basic_tucked_t-shirt`（CC0，shirts01 资产包）
 * - 黑长裤：`toigo_wool_pants`（CC0，pants01 资产包）
 * - 生成脚本：`/home/pyt/workspace/ai-wardrobe/tools/make_outfit.py`
 *
 * ## 关键数据（landmarks.json，单位米）
 * 身高 1.659 / 腰线 1.066 / 髋 1.025 / 裆 0.975 / 膝 0.465 / 踝 0.075
 * 裤腰最高点 1.003（低于腰线，正确）· T 恤下摆最低 0.969（盖住裤腰，正确）
 */

import * as THREE from 'three'

/** 成品穿搭资产。 */
export const OUTFIT_URL = '/avatar/outfit/outfit_base.glb'

/** 与 Blender 导出时一致的解剖关键点（米，Y 向上）。 */
export const OUTFIT_LANDMARKS = {
  height: 1.6594,
  waistY: 1.0662,
  hipY: 1.0249,
  crotchY: 0.9749,
  thighY: 0.7198,
  kneeY: 0.4646,
  ankleY: 0.0747,
} as const

/** 服装的实测包围盒，用于界面校验与调试。 */
export const OUTFIT_BOUNDS = {
  tshirt: { yMin: 0.9692, yMax: 1.4196, halfWidth: 0.3097 },
  trousers: { yMin: 0.0654, yMax: 1.0033, halfWidth: 0.23 },
} as const

export type OutfitRole = 'body' | 'tshirt' | 'trousers' | 'unknown'

/**
 * 判断一个 mesh 在穿搭里扮演什么角色。
 *
 * 按网格名判断（Blender 导出时保留了原始命名）：
 * - `t_shirt_basic_tucked` → 上衣
 * - `pants_wool` → 裤子
 * - `base.001` → 人体
 */
export function outfitRoleOf(mesh: THREE.Mesh): OutfitRole {
  const name = (mesh.name || '').toLowerCase()
  const materialNames = (Array.isArray(mesh.material) ? mesh.material : [mesh.material])
    .map((m) => (m?.name || '').toLowerCase())
    .join(' ')
  const haystack = `${name} ${materialNames}`
  if (/tshirt|t-shirt|shirt/.test(haystack)) return 'tshirt'
  if (/pants|trousers|wool/.test(haystack)) return 'trousers'
  if (/base|body|human/.test(haystack)) return 'body'
  return 'unknown'
}

/**
 * 按角色设置材质与渲染参数。
 *
 * 棉质上衣：粗糙、无金属、轻微哑光；长裤：略高的粗糙度 + 微弱光泽。
 * 这些参数是为了「半写实」的观感，不追求照片级。
 */
export function tuneOutfitMesh(mesh: THREE.Mesh): OutfitRole {
  const role = outfitRoleOf(mesh)
  mesh.castShadow = true
  mesh.receiveShadow = true
  mesh.frustumCulled = false
  const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
  for (const material of materials) {
    const std = material as THREE.MeshStandardMaterial
    if (!std) continue
    std.side = THREE.FrontSide
    std.metalness = 0
    if (role === 'tshirt') {
      // 棉质：哑光
      std.roughness = 0.92
      std.color.set('#f4f2ee')
    } else if (role === 'trousers') {
      // 长裤：略有质感
      std.roughness = 0.86
      std.color.set('#14141a')
    } else {
      std.roughness = 0.62
    }
    std.needsUpdate = true
  }
  return role
}

/** 按角色建立 mesh 索引，供渲染与调试使用。 */
export function splitOutfit(root: THREE.Object3D): {
  body: THREE.Mesh | null
  tshirt: THREE.Mesh | null
  trousers: THREE.Mesh | null
} {
  let body: THREE.Mesh | null = null
  let tshirt: THREE.Mesh | null = null
  let trousers: THREE.Mesh | null = null
  root.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh) return
    const role = tuneOutfitMesh(mesh)
    if (role === 'body') body = mesh
    else if (role === 'tshirt') tshirt = mesh
    else if (role === 'trousers') trousers = mesh
  })
  return { body, tshirt, trousers }
}
