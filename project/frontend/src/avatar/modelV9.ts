/**
 * v9 人体模型的统一处理模块。
 *
 * 3D 展示（ParamAvatarStage）与二维试穿（bodyRender）都走这里，
 * 避免两套逻辑算出不同的人体。
 *
 * v9 与旧 body.glb 的结构差异：
 *   旧：单个 mesh，三个材质槽（Human.body / TopCloth / PantsCloth），无贴图，肤色靠 material.color
 *   新：多个独立 mesh
 *        BodyClean            —— 人体，10 个 morph，皮肤贴图
 *        high-poly            —— 眼球
 *        eyebrow001           —— 眉毛
 *        eyelashes01          —— 睫毛
 *        female_sportsuit01   —— 基础服装
 *        long01 / ponytail01 / short02 —— 发型（单独 GLB，按需加载）
 *
 * 因此识别必须按「角色」而不是按材质槽，且肤色必须替换贴图、不能乘色。
 */

import * as THREE from 'three'

export const V9_BODY_URL = '/avatar/v9/avatar_v9_main.glb'
export const V9_HAIR_URLS = {
  long: '/avatar/v9/hair_v9_long.glb',
  ponytail: '/avatar/v9/hair_v9_ponytail.glb',
  short: '/avatar/v9/hair_v9_short.glb',
} as const
export type HairStyle = keyof typeof V9_HAIR_URLS

/** 六档肤色的贴图。id 与 parametrics.ts 的 SKIN_TONES 一一对应。 */
export const V9_SKIN_URLS: Record<string, string> = {
  porcelain: '/avatar/v9/skins/porcelain.webp',
  fair: '/avatar/v9/skins/fair.webp',
  warm: '/avatar/v9/skins/warm.webp',
  tan: '/avatar/v9/skins/tan.webp',
  deep: '/avatar/v9/skins/deep.webp',
  ebony: '/avatar/v9/skins/ebony.webp',
}

/** 肤色 hex → 贴图 id（parametrics 里存的是 hex）。 */
export const SKIN_HEX_TO_ID: Record<string, string> = {
  '#f0d8c4': 'porcelain',
  '#e6bf9d': 'fair',
  '#c08a63': 'warm',
  '#a06e46': 'tan',
  '#6d452c': 'deep',
  '#4a2d1d': 'ebony',
}

export type PartRole = 'body' | 'eyes' | 'brows' | 'lashes' | 'cloth' | 'hair' | 'unknown'

// 名称匹配只作为兜底。
// ⚠️ three.js 加载 GLB 时会**去掉名字里的点号**（2026-12-16 实测）：
//   GLB 里 "BodyClean"      -> three.js 里 "Human001"
//   GLB 里 "Human.high-poly" -> three.js 里 "Humanhigh-poly"
// 所以不能靠 "BodyClean" 这个名字识别人体，主判据见 isBodyMesh()。
const ROLE_MATCHERS: [RegExp, PartRole][] = [
  [/high-?poly/i, 'eyes'],
  [/eyebrow/i, 'brows'],
  [/eyelash/i, 'lashes'],
  [/sportsuit|cloth/i, 'cloth'],
  [/long01|ponytail|short02/i, 'hair'],
  [/bodyclean|^human00\d*$/i, 'body'],
]

/**
 * 判断某个 mesh 是不是人体。
 *
 * 主判据：**它是唯一带 morph target 的 mesh**（10 个形态键）。
 * v9 里只有人体带 morph，服装/眼睛/头发都没有。
 * 这比按名字判断可靠——名字会被 three.js 改写。
 */
export function isBodyMesh(mesh: THREE.Mesh): boolean {
  // 先按名称排除已知的非人体部件。
  // 服装现在也带 morph（为了让布料跟随体型），所以不能只看「有没有 morph」。
  const byName = roleOf(mesh.name)
  if (byName !== 'unknown' && byName !== 'body') return false
  const dict = mesh.morphTargetDictionary
  if (dict && Object.keys(dict).length > 0) return true
  return byName === 'body'
}

/** 按 mesh 名称判断它扮演什么角色（名称已被 three.js 改写，仅作兜底）。 */
export function roleOf(name: string): PartRole {
  for (const [re, role] of ROLE_MATCHERS) {
    if (re.test(name)) return role
  }
  return 'unknown'
}

/** 判定角色：优先用 morph 判据，其次用名称。 */
export function roleOfMesh(mesh: THREE.Mesh): PartRole {
  if (isBodyMesh(mesh)) return 'body'
  return roleOf(mesh.name)
}

/** 与角色无关地找出场景里所有 mesh。 */
export function meshesOf(root: THREE.Object3D): THREE.Mesh[] {
  const out: THREE.Mesh[] = []
  root.traverse((o) => {
    const m = o as THREE.Mesh
    if (m.isMesh) out.push(m)
  })
  return out
}

/** 人体网格（带 morph 的那一个）。 */
export function bodyMeshOf(root: THREE.Object3D): THREE.Mesh | null {
  for (const m of meshesOf(root)) {
    if (isBodyMesh(m)) return m
  }
  return null
}

/** 应用 morph 权重。只对带对应 morph 的 mesh 生效。 */
export function applyMorphWeights(root: THREE.Object3D, weights: Record<string, number>): number {
  let applied = 0
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh || !mesh.morphTargetDictionary || !mesh.morphTargetInfluences) return
    for (const [name, value] of Object.entries(weights)) {
      const idx = mesh.morphTargetDictionary[name]
      if (idx !== undefined) {
        mesh.morphTargetInfluences[idx] = value
        applied++
      }
    }
  })
  return applied
}

/**
 * 应用肤色。
 *
 * v9 的皮肤是贴图，**不能**再乘 material.color，否则会二次着色。
 * 这里把 body 材质的贴图换成对应档位的图片，并把 color 保持白色（三位相乘=原色）。
 */
export function applySkinTexture(
  root: THREE.Object3D,
  skinId: string,
  textures: Map<string, THREE.Texture>,
): boolean {
  const url = V9_SKIN_URLS[skinId]
  const tex = url ? textures.get(skinId) : undefined
  if (!tex) return false

  let changed = false
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh || roleOfMesh(mesh) !== 'body') return
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const mat of mats) {
      const std = mat as THREE.MeshStandardMaterial
      if (!std) continue
      std.map = tex
      // 贴图已是目标肤色，颜色必须回到白色，避免相乘变暗。
      std.color.set('#ffffff')
      std.needsUpdate = true
      changed = true
    }
  })
  return changed
}

/** 眼部贴图已经在 GLB 里内嵌，这里只确保不随肤色变化。 */
export function tuneEyeMaterial(root: THREE.Object3D): void {
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh || roleOfMesh(mesh) !== 'eyes') return
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const mat of mats) {
      const std = mat as THREE.MeshStandardMaterial
      if (!std) continue
      std.roughness = 0.18
      std.metalness = 0
      std.transparent = false
      std.side = THREE.FrontSide
    }
  })
}

/**
 * 把非布料部件设为单面。
 *
 * Blender 导出的 GLB 里所有材质都是 doubleSided（side=2）。
 * 人体的内表面（口腔、眼窝内侧）在双面下会与皮肤面打架，
 * 试穿渲染里表现为肤色块面错乱（2026-12-16 实测）。
 * 3D 展示侧 loader.ts 里本来就强制 FrontSide，试穿侧也必须一致。
 * 布料与头发保持双面（布料有内衬面，卡片头发需要从两侧看）。
 */
export function tuneOpaqueSingleSided(root: THREE.Object3D): void {
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh) return
    const role = roleOfMesh(mesh)
    if (role === 'cloth' || role === 'hair') return
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const mat of mats) {
      const std = mat as THREE.MeshStandardMaterial
      if (std) std.side = THREE.FrontSide
    }
  })
}

/** 服装与头发的渲染设置：双面（布料有内衬面）+ 不透明。 */
export function tuneClothAndHair(root: THREE.Object3D): void {
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh) return
    const role = roleOfMesh(mesh)
    if (role !== 'cloth' && role !== 'hair') return
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const mat of mats) {
      const std = mat as THREE.MeshStandardMaterial
      if (!std) continue
      std.side = THREE.DoubleSide
      if (role === 'cloth') {
        std.transparent = false
        std.roughness = Math.max(std.roughness, 0.85)
      } else {
        // 头发是卡片贴图，GLB 里是 transparent=true + depthWrite=false + alphaTest=0。
        // three.js 在 WebGL 里对这种组合的排序会出错，表现为
        // 「头顶只剩头皮、两颊各挂一撮」（2026-12-16 实测）。
        // Blender 里同一资产渲染完全正常，说明几何与贴图都没问题，只是渲染设置。
        //
        // 关键：贴图的 alpha 已经是 0/255 二值裁剪（25% 像素 <128），
        // 用 alphaTest 硬裁即可，不需要混合。同时关掉 transparent，
        // 让头发进入不透明队列并按深度正确排序。
        std.alphaTest = 0.5
        std.transparent = false
        std.depthWrite = true
        std.opacity = 1
        if (std.map) {
          // 预乘 alpha 会让 alphaTest 失效（颜色已被乘暗）
          std.map.premultiplyAlpha = false
          std.map.needsUpdate = true
        }
        std.needsUpdate = true
      }
    }
  })
}

/** 统一的整备流程：展示与试穿共用。 */
export function prepareAvatarScene(
  root: THREE.Object3D,
  morphs: Record<string, number>,
  skinId: string,
  textures: Map<string, THREE.Texture>,
): void {
  applyMorphWeights(root, morphs)
  applySkinTexture(root, skinId, textures)
  tuneOpaqueSingleSided(root)
  tuneEyeMaterial(root)
  tuneClothAndHair(root)
  root.updateMatrixWorld(true)
}

/** 从 hex 推出肤色档位 id。 */
export function skinIdFromHex(hex: string): string {
  return SKIN_HEX_TO_ID[hex.toLowerCase()] ?? 'warm'
}

/**
 * 肤色贴图加载（带缓存）。
 *
 * ⚠️ 必须 await 完成后再赋给材质。
 * TextureLoader.load() 是异步的，立刻返回的 Texture 还没有 image，
 * 赋给 material.map 后渲染出来是一片黑（2026-12-16 实测：
 * 试穿渲染里人体整个轮廓都是深色，因为贴图当时还没解码完）。
 */
const skinTexCache = new Map<string, THREE.Texture>()
const skinTexPending = new Map<string, Promise<THREE.Texture>>()

function makeTexture(loader: THREE.TextureLoader, url: string): Promise<THREE.Texture> {
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (t) => {
        t.colorSpace = THREE.SRGBColorSpace
        t.flipY = false
        t.wrapS = THREE.ClampToEdgeWrapping
        t.wrapT = THREE.ClampToEdgeWrapping
        resolve(t)
      },
      undefined,
      (e) => reject(e),
    )
  })
}

/** 预加载全部六档肤色，等全部就绪后返回缓存。 */
export async function preloadSkinTextures(loader: THREE.TextureLoader): Promise<Map<string, THREE.Texture>> {
  const jobs: Promise<void>[] = []
  for (const [id, url] of Object.entries(V9_SKIN_URLS)) {
    if (skinTexCache.has(id)) continue
    let pend = skinTexPending.get(id)
    if (!pend) {
      pend = makeTexture(loader, url)
      skinTexPending.set(id, pend)
    }
    jobs.push(pend.then((t) => {
      skinTexCache.set(id, t)
    }).catch(() => undefined))
  }
  await Promise.all(jobs)
  return skinTexCache
}

/** 同步取已加载的缓存（未加载的缺失）。 */
export function skinTextureMap(): Map<string, THREE.Texture> {
  return skinTexCache
}
