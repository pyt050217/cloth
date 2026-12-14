/**
 * 预设造型 3D 舞台。
 *
 * 三个资产都是 CC0 的完整单人角色（Quaternius，经 Poly Pizza 下载）。
 * 切换造型 = 替换整个角色模型；不拆件、不混用骨骼。
 *
 * 取景策略：模型加载后**按实测包围盒**自动计算相机距离与目标高度，
 * 而不是假设一个固定的 1.75 m 身高——三个资产的比例并不一致。
 */

import { Suspense, useEffect, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { clone } from 'three/examples/jsm/utils/SkeletonUtils.js'
import { AVATAR_BASE_URL, PRESET_CAMERA, VIEW_DIRECTIONS, type PresetLook, type ViewAngle } from '../avatar/assets'
import { loadAvatarAsset, type LoadedAsset } from '../avatar/loader'

export interface AvatarStageProps {
  look: PresetLook
  view: ViewAngle
  resetSignal: number
  fullscreen: boolean
  onMeasured?: (info: { height: number; centerY: number }) => void
}

export function AvatarStage({ look, view, resetSignal, fullscreen, onMeasured }: AvatarStageProps) {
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
          gl.toneMappingExposure = 1.05
          gl.outputColorSpace = THREE.SRGBColorSpace
        }}
      >
        <color attach="background" args={['#f7f3ec']} />
        <StudioLights />
        <Suspense fallback={null}>
          <PresetCharacter
            look={look}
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
      <span>正在载入 3D 形象 {Math.round(progress)}%</span>
    </div>
  )
}

/** 暖色摄影棚布光：主光 + 补光 + 轮廓光。 */
function StudioLights() {
  return (
    <>
      <ambientLight intensity={0.55} color="#fff6ea" />
      <hemisphereLight intensity={0.5} color="#fffaf2" groundColor="#d8cfc2" />
      <directionalLight
        position={[2.2, 3.4, 2.6]}
        intensity={2.1}
        color="#fff1dd"
        castShadow
        shadow-mapSize-width={1024}
        shadow-mapSize-height={1024}
        shadow-bias={-0.0006}
      />
      <directionalLight position={[-2.6, 1.8, 1.4]} intensity={0.75} color="#eef3ff" />
      <directionalLight position={[0, 2.2, -3]} intensity={1.0} color="#ffffff" />
    </>
  )
}

interface Frame {
  center: THREE.Vector3
  /** 让整个人物落在画面内的相机距离。 */
  distance: number
}

/**
 * 由包围盒计算取景：以竖直方向为主，按相机 FOV 与画布宽高比留出边距。
 * 人物站在 y=0（脚底），所以 target 取包围盒中点。
 */
function frameFor(box: THREE.Box3, camera: THREE.PerspectiveCamera): Frame {
  const size = new THREE.Vector3()
  const center = new THREE.Vector3()
  box.getSize(size)
  box.getCenter(center)

  const vFov = (camera.fov * Math.PI) / 180
  const fitHeight = size.y / (2 * Math.tan(vFov / 2))
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
  const fitWidth = Math.max(size.x, size.z) / (2 * Math.tan(hFov / 2))
  // 1.25 的余量：留出头顶与脚底的空间，避免贴边。
  const distance = Math.max(fitHeight, fitWidth) * 1.25

  return { center, distance }
}

function PresetCharacter({
  look,
  view,
  resetSignal,
  fullscreen,
  onReady,
  onMeasured,
}: {
  look: PresetLook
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

  useEffect(() => {
    let cancelled = false
    setAsset(null)
    setFailed(false)
    setFrame(null)
    loadAvatarAsset(`${AVATAR_BASE_URL}/${look.file}`)
      .then((loaded) => {
        if (cancelled) return
        // 骨骼角色必须用 SkeletonUtils.clone：普通 Object3D.clone 不重绑骨骼，
        // 克隆体仍指向原模型骨架，切换/重入时会错位。资产被缓存复用，克隆不可避免。
        const scene = clone(loaded.scene) as THREE.Group
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
          mesh.frustumCulled = false
        })
        // 用克隆体实测包围盒（原始资产可能被多次 clone）。
        scene.updateMatrixWorld(true)
        const box = new THREE.Box3().setFromObject(scene)
        setAsset({ scene, animations: loaded.animations })
        setFrame(frameFor(box, camera))
        onMeasured?.({ height: box.getSize(new THREE.Vector3()).y, centerY: box.getCenter(new THREE.Vector3()).y })
        onReady()
      })
      .catch(() => {
        if (!cancelled) setFailed(true)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [look.file])

  // 取景随：模型、观察方位、画布尺寸（含全屏切换）、重置按钮变化而重算。
  // `resetSignal` 必须在这个依赖里，否则「重置视角」按钮点了不会动。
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

export const PRESET_FRAME_HINT = '拖动旋转 · 滚轮缩放 · 支持正面 / 侧面 / 背面'
