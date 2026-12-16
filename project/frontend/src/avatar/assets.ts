/**
 * 3D 舞台的相机与观察方位常量。
 *
 * 预设造型资产（三套 Quaternius 角色）已在本版移除：它们的建模质量
 * 与 v9 参数化人体差距过大，保留会让用户在两套明显不同的形象之间困惑。
 * 现在只有 v9 一套参数化人体（见 modelV9.ts）。
 */

import * as THREE from 'three'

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
