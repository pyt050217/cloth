/**
 * 虚拟形象 3D 资产注册表（预设造型版）。
 *
 * 许可与验证记录见 docs/avatar-assets.md 与 reports/avatar_asset_research/。
 *
 * 关键口径（产品已批准）：
 * - 三个资产都是**完整的单人角色**，各自带自己的骨骼与整套着装。
 * - 切换造型 = **整套替换角色模型**，不拆件、不混用骨骼。
 * - 界面必须使用「预设造型」这一名称，不得宣传为单件服装自由换装。
 */

import * as THREE from 'three'

export const AVATAR_BASE_URL = '/avatar/models'

export interface PresetLook {
  id: string
  /** 界面上显示的英文名（按产品批准的命名）。 */
  name: string
  /** 中文说明。 */
  label: string
  file: string
  /** 这套造型包含的着装，用于展示与「近似映射」。 */
  includes: string[]
  /** 与用户衣橱类别的近似对应，仅用于文案提示。 */
  covers: ('top' | 'bottom' | 'dress' | 'shoes')[]
  /** 来源与许可（必须与实际下载的一致）。 */
  source: {
    author: string
    license: 'CC0-1.0' | 'CC-BY-4.0'
    url: string
  }
  /** 推荐相机距离与目标高度（按实测包围盒微调）。 */
  camera: { distance: number; targetY: number }
}

export const PRESET_LOOKS: PresetLook[] = [
  {
    id: 'casual-pants',
    name: 'Casual Pants',
    label: '休闲裤装',
    file: 'c1_animated_woman_a.glb',
    includes: ['短袖上衣', '长裤', '平底鞋'],
    covers: ['top', 'bottom', 'shoes'],
    source: {
      author: 'Quaternius',
      license: 'CC0-1.0',
      url: 'https://poly.pizza/m/qJ2gsTUBHL',
    },
    camera: { distance: 2.55, targetY: 0.95 },
  },
  {
    id: 'summer-look',
    name: 'Summer Look',
    label: '夏日造型',
    file: 'c2_animated_woman_b.glb',
    includes: ['短袖上衣', '短裤', '长靴'],
    covers: ['top', 'bottom', 'shoes'],
    source: {
      author: 'Quaternius',
      license: 'CC0-1.0',
      url: 'https://poly.pizza/m/ZwF0K7WBmu',
    },
    camera: { distance: 2.55, targetY: 0.95 },
  },
  {
    id: 'dress-look',
    name: 'Dress Look',
    label: '连衣裙造型',
    file: 'c4_woman_casual.glb',
    includes: ['连衣裙', '平底鞋'],
    covers: ['dress', 'shoes'],
    source: {
      author: 'Quaternius',
      license: 'CC0-1.0',
      url: 'https://poly.pizza/m/zMyPlQXBzq',
    },
    camera: { distance: 2.4, targetY: 0.95 },
  },
]

export function presetById(id: string): PresetLook | undefined {
  return PRESET_LOOKS.find((look) => look.id === id)
}

/** 相机初始机位：正面略高于中心，方便观察全身。 */
export const PRESET_CAMERA = {
  fov: 32,
  minDistance: 1.3,
  maxDistance: 4.5,
  minPolarAngle: 0.3,
  maxPolarAngle: Math.PI * 0.62,
}

export type ViewAngle = 'front' | 'side' | 'back' | 'quarter'

/**
 * 观察方位：用于「正面 / 侧面 / 背面」快捷按钮。
 *
 * 这些资产**面向 +Z**。2026-12-16 用最小复现渲染确认：
 * 相机在 +Z 看到脸与 V 领正面，在 -Z 看到后脑勺与背部。
 */
export const VIEW_DIRECTIONS: Record<ViewAngle, [number, number, number]> = {
  front: [0, 0.12, 1],
  side: [1, 0.12, 0.02],
  back: [0, 0.12, -1],
  quarter: [0.75, 0.16, 0.75],
}

/** 造型切换不动画时也需要把相机重置到这个球面位置。 */
export function cameraPosition(
  targetY: number,
  distance: number,
  angle: ViewAngle,
): THREE.Vector3 {
  const [x, y, z] = VIEW_DIRECTIONS[angle]
  const length = Math.hypot(x, y, z) || 1
  return new THREE.Vector3(
    (x / length) * distance,
    targetY + (y / length) * distance * 0.18,
    (z / length) * distance,
  )
}
