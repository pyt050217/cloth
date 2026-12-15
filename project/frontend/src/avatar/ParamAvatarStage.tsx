/**
 * 参数化人体 3D 舞台。
 *
 * 与 AvatarStage（预设造型）不同：这里只有一个参数化人体模型，
 * 形态由 morph targets 驱动，衣物与人体同网格，颜色由材质槽控制。
 */

import { Suspense, useEffect, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { PRESET_CAMERA, VIEW_DIRECTIONS, type ViewAngle } from '../avatar/assets'
import { loadAvatarAsset, type LoadedAsset } from '../avatar/loader'
import { BASE, morphWeights, type AvatarParams } from '../avatar/parametrics'

export const PARAM_AVATAR_URL = '/avatar/param/body.glb'

export interface ParamAvatarStageProps {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  fullscreen: boolean
  /** 每次模型重建时回调实测身高（米），用于说明「近似」程度。 */
  onMeasured?: (info: { height: number; centerY: number }) => void
}

export function ParamAvatarStage({ params, view, resetSignal, fullscreen, onMeasured }: ParamAvatarStageProps) {
  const [loading, setLoading] = useState(true)
  return (
    <div className="avatar-stage">
      <Canvas
        shadows
        dpr={[1, 2]}
        camera={{ position: [0, 1.0, 3.0], fov: PRESET_CAMERA.fov, near: 0.05, far: 100 }}
        gl={{ antialias: true, preserveDrawingBuffer: true }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping
          gl.toneMappingExposure = 1.0
          gl.outputColorSpace = THREE.SRGBColorSpace
        }}
      >
        <color attach="background" args={['#f7f3ec']} />
        <StudioLights />
        <Suspense fallback={null}>
          <ParamCharacter
            params={params}
            view={view}
            resetSignal={resetSignal}
            fullscreen={fullscreen}
            onReady={() => setLoading(false)}
            onMeasured={onMeasured}
          />
        </Suspense>
        <ContactShadows position={[0, 0.002, 0]} opacity={0.26} scale={4} blur={2.4} far={2} color="#6b5d4f" />
      </Canvas>
      <LoadBadge hidden={!loading} />
    </div>
  )
}

function LoadBadge({ hidden }: { hidden: boolean }) {
  const { progress, active } = useProgress()
  if (hidden && !active) return null
  return (
    <div className="avatar-loading">
      <span>正在载入 3D 人体 {Math.round(progress)}%</span>
    </div>
  )
}

function StudioLights() {
  return (
    <>
      <ambientLight intensity={0.6} color="#fff6ea" />
      <hemisphereLight intensity={0.45} color="#fffaf2" groundColor="#d8cfc2" />
      <directionalLight
        position={[2.2, 3.4, 2.6]}
        intensity={2.0}
        color="#fff1dd"
        castShadow
        shadow-mapSize-width={1024}
        shadow-mapSize-height={1024}
        shadow-bias={-0.0006}
      />
      <directionalLight position={[-2.6, 1.8, 1.4]} intensity={0.7} color="#eef3ff" />
      <directionalLight position={[0, 2.2, -3]} intensity={0.9} color="#ffffff" />
    </>
  )
}

interface Frame {
  center: THREE.Vector3
  distance: number
}

/** 按已知身高取景：人物站在 y=0，包围盒中心取身高一半。 */
function frameForHeight(heightM: number, camera: THREE.PerspectiveCamera): Frame {
  const vFov = (camera.fov * Math.PI) / 180
  const fitHeight = heightM / (2 * Math.tan(vFov / 2))
  // 肩宽约身高的 0.28，留一点横向余量。
  const widthM = heightM * 0.34
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
  const fitWidth = widthM / (2 * Math.tan(hFov / 2))
  return {
    center: new THREE.Vector3(0, heightM / 2, 0),
    distance: Math.max(fitHeight, fitWidth) * 1.18,
  }
}


/** GLB 里的 morph 名称 → mesh.morphTargetDictionary 的 index。 */
function morphIndex(scene: THREE.Object3D, name: string): number | undefined {
  let found: number | undefined
  scene.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh || !mesh.morphTargetDictionary || found !== undefined) return
    const index = mesh.morphTargetDictionary[name]
    if (index !== undefined) found = index
  })
  return found
}

function applyMorphs(scene: THREE.Object3D, weights: Record<string, number>): void {
  scene.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh || !mesh.morphTargetDictionary || !mesh.morphTargetInfluences) return
    for (const [name, weight] of Object.entries(weights)) {
      const index = mesh.morphTargetDictionary[name]
      if (index !== undefined) mesh.morphTargetInfluences[index] = weight
    }
  })
}

/** 用肤色替换皮肤材质的颜色；不改材质结构，只改颜色。 */
function applySkinColor(scene: THREE.Object3D, hex: string): void {
  const color = new THREE.Color(hex)
  scene.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh) return
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const material of materials) {
      if (!material) continue
      // 只改皮肤槽（名字来自 Blender 的 Human.body），衣物槽保持原色。
      if (material.name && /body|skin/i.test(material.name)) {
        const standard = material as THREE.MeshStandardMaterial
        if (standard.color) standard.color.copy(color)
      }
    }
  })
}

/** 让衣物材质颜色保持品牌中性色；同时稍微降低衣物光泽，避免像塑料。 */
function tuneGarmentMaterials(scene: THREE.Object3D): void {
  scene.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh) return
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const material of materials) {
      const standard = material as THREE.MeshStandardMaterial
      if (!standard || !standard.name) continue
      if (/TopCloth/i.test(standard.name)) {
        standard.color.set('#8ea3bf')
        standard.roughness = 0.92
      } else if (/PantsCloth/i.test(standard.name)) {
        standard.color.set('#2c3345')
        standard.roughness = 0.9
      }
    }
  })
}

function ParamCharacter({
  params,
  view,
  resetSignal,
  fullscreen,
  onReady,
  onMeasured,
}: {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  fullscreen: boolean
  onReady: () => void
  onMeasured?: (info: { height: number; centerY: number }) => void
}) {
  const [asset, setAsset] = useState<LoadedAsset | null>(null)
  const [failed, setFailed] = useState(false)
  const [frame, setFrame] = useState<Frame | null>(null)
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera
  const size = useThree((state) => state.size)
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)

  // 模型只加载一次；参数变化只改 morph 权重与材质，不重建场景。
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(PARAM_AVATAR_URL)
      .then((loaded) => {
        if (cancelled) return
        const scene = loaded.scene.clone(true)
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
          mesh.frustumCulled = false
        })
        tuneGarmentMaterials(scene)
        scene.updateMatrixWorld(true)
        setAsset({ scene, animations: loaded.animations })
        setFrame(frameForHeight(BASE.height, camera))
        onReady()
      })
      .catch(() => {
        if (!cancelled) setFailed(true)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 参数变化：写 morph 权重 + 肤色，并按标定值重算取景。
  // 注意：不能用 Box3.setFromObject 量身高 —— three.js 会把所有 morph target
  // 的最大位移一起算进包围盒，得到的是“所有形态全开”的尺寸，比实际高得多。
  useEffect(() => {
    if (!asset) return
    applyMorphs(asset.scene, morphWeights(params) as unknown as Record<string, number>)
    applySkinColor(asset.scene, params.skin)
    asset.scene.updateMatrixWorld(true)
    const heightM = params.heightCm / 100
    setFrame(frameForHeight(heightM, camera))
    onMeasured?.({ height: heightM, centerY: heightM / 2 })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, params])

  // 取景与视角
  useEffect(() => {
    if (!frame) return
    const [x, y, z] = VIEW_DIRECTIONS[view]
    const dir = new THREE.Vector3(x, y, z).normalize()
    camera.position.copy(frame.center.clone().addScaledVector(dir, frame.distance))
    camera.lookAt(frame.center)
    camera.updateProjectionMatrix()
    if (controls.current) {
      controls.current.target.copy(frame.center)
      controls.current.update()
    }
  }, [frame, view, size.width, size.height, fullscreen, resetSignal, camera])

  return (
    <>
      {failed ? (
        <mesh position={[0, 1, 0]}>
          <boxGeometry args={[0.3, 0.3, 0.3]} />
          <meshStandardMaterial color="#b03a3a" />
        </mesh>
      ) : asset ? (
        <primitive object={asset.scene} />
      ) : null}
      {frame ? (
        <OrbitControls
          ref={controls}
          makeDefault
          target={frame.center}
          enablePan={false}
          minDistance={frame.distance * 0.35}
          maxDistance={frame.distance * 1.8}
          minPolarAngle={PRESET_CAMERA.minPolarAngle}
          maxPolarAngle={PRESET_CAMERA.maxPolarAngle}
          enableDamping
          dampingFactor={0.08}
        />
      ) : null}
    </>
  )
}

export const PARAM_FRAME_HINT = '拖动旋转 · 滚轮缩放 · 支持正面 / 侧面 / 背面'

export { morphIndex }
