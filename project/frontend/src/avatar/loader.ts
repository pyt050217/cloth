/**
 * GLB 加载与缓存（预设造型版）。
 *
 * 三套资产都是 CC0 的**完整单人角色**（见 docs/avatar-assets.md）。
 * 同一文件只下载一次；切换造型直接加载对应整套模型，不拼装人体与服装。
 */

import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

export interface LoadedAsset {
  scene: THREE.Group
  animations: THREE.AnimationClip[]
}

const cache = new Map<string, Promise<LoadedAsset>>()

/** 共享的加载管理器：只用于进度条，不改变加载行为。 */
let sharedManager: THREE.LoadingManager | null = null
function sharedLoadingManager(): THREE.LoadingManager {
  if (!sharedManager) sharedManager = new THREE.LoadingManager()
  return sharedManager
}

export function loadAvatarAsset(url: string): Promise<LoadedAsset> {
  const cached = cache.get(url)
  if (cached) return cached

  const promise = new Promise<LoadedAsset>((resolve, reject) => {
    const loader = new GLTFLoader(sharedLoadingManager())
    loader.load(
      url,
      (gltf) => {
        gltf.scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
          // 复用 GLB 原材质，保持皮肤/布料贴图与色彩。
          if (Array.isArray(mesh.material)) {
            for (const material of mesh.material) {
              material.side = THREE.FrontSide
            }
          } else if (mesh.material) {
            mesh.material.side = THREE.FrontSide
          }
        })
        resolve({ scene: gltf.scene, animations: gltf.animations })
      },
      undefined,
      (error) => reject(error),
    )
  })
  cache.set(url, promise)
  return promise
}

/** 释放已加载的 GLB 几何与材质，并清空缓存。 */
export function disposeAvatarCache(): void {
  for (const promise of cache.values()) {
    promise
      .then(({ scene }) => {
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (mesh.isMesh) {
            mesh.geometry?.dispose()
            const material = mesh.material
            if (Array.isArray(material)) material.forEach((m) => m.dispose())
            else material?.dispose()
          }
        })
      })
      .catch(() => undefined)
  }
  cache.clear()
}
