/**
 * 试穿舞台（成品服装版）。
 *
 * 与上一版的区别：不再在运行时用人体表面生成服装，而是直接加载 Blender
 * 离线做好的「人体 + 白 T + 黑裤」GLB。服装是成品网格，拓扑与版型由
 * Blender 保证，因此不会出现运行时生成带来的破碎与破洞。
 *
 * 用户仍可调整：
 * - 颜色（改材质 baseColor，不改变几何）
 * - 显示/隐藏某件衣服
 * - 视角（正面/侧面/背面/四分之三）、旋转缩放
 *
 * 身材参数目前只改变相机取景：成品服装是按基础人体绑定的，
 * 若要随身材变形，需要按 Phase 3 的方案在 Blender 里为每个 morph
 * 重新拟合并导出同拓扑 morph，这一版尚未实现（如实标注在界面上）。
 */

import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { PRESET_CAMERA, VIEW_DIRECTIONS, type ViewAngle } from './assets'
import { loadAvatarAsset } from './loader'
import { OUTFIT_URL, OUTFIT_LANDMARKS, splitOutfit } from '../tryon/outfit'
import type { GarmentSpec } from '../tryon/spec'

export interface TryOnStageProps {
  view: ViewAngle
  resetSignal: number
  /** 要显示的服装（决定上衣/裤子的可见性与颜色） */
  garments: GarmentSpec[]
  /** 仅供本地视觉验收：推近到某个局部（肩袖 / 裤腰裆部） */
  detail?: 'shoulder' | 'waist'
  onBuilt?: (info: { pieces: number; triangles: number; ms: number }) => void
  onError?: (message: string) => void
}

export function TryOnStage({ view, resetSignal, garments, detail, onBuilt, onError }: TryOnStageProps) {
  const [loading, setLoading] = useState(true)
  return (
    <div className="avatar-stage tryon-stage">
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
        <color attach="background" args={['#f4f1ec']} />
        <StudioLights />
        <Suspense fallback={null}>
          <OutfitModel
            view={view}
            resetSignal={resetSignal}
            garments={garments}
            detail={detail}
            onReady={() => setLoading(false)}
            onBuilt={onBuilt}
            onError={onError}
          />
        </Suspense>
        <ContactShadows position={[0, 0.002, 0]} opacity={0.24} scale={4} blur={2.6} far={2} color="#6b5d4f" />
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
      <span>正在载入穿搭 {Math.round(progress)}%</span>
    </div>
  )
}

/**
 * 摄影棚灯光：主光柔和、辅光补暗部、背后轮廓光。
 * 刻意压低对比度——过强光照会掩盖模型的真实问题。
 */
function StudioLights() {
  return (
    <>
      <ambientLight intensity={0.55} color="#fff8f0" />
      <hemisphereLight intensity={0.5} color="#fffdf8" groundColor="#cfc7ba" />
      <directionalLight
        position={[2.0, 3.2, 2.4]}
        intensity={1.5}
        color="#fff3e2"
        castShadow
        shadow-mapSize-width={2048}
        shadow-mapSize-height={2048}
        shadow-bias={-0.0004}
        shadow-normalBias={0.02}
      />
      <directionalLight position={[-2.4, 1.6, 1.8]} intensity={0.55} color="#eef3ff" />
      <directionalLight position={[0, 2.0, -2.8]} intensity={0.6} color="#ffffff" />
    </>
  )
}

interface Frame {
  center: THREE.Vector3
  distance: number
}

function frameForHeight(heightM: number, camera: THREE.PerspectiveCamera): Frame {
  const vFov = (camera.fov * Math.PI) / 180
  const fitHeight = heightM / (2 * Math.tan(vFov / 2))
  const widthM = heightM * 0.42
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
  const fitWidth = widthM / (2 * Math.tan(hFov / 2))
  return {
    center: new THREE.Vector3(0, heightM / 2, 0),
    distance: Math.max(fitHeight, fitWidth) * 1.12,
  }
}

function OutfitModel({
  view,
  resetSignal,
  garments,
  detail,
  onReady,
  onBuilt,
  onError,
}: {
  view: ViewAngle
  resetSignal: number
  garments: GarmentSpec[]
  detail?: 'shoulder' | 'waist'
  onReady: () => void
  onBuilt?: (info: { pieces: number; triangles: number; ms: number }) => void
  onError?: (message: string) => void
}) {
  const [root, setRoot] = useState<THREE.Group | null>(null)
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera
  const size = useThree((state) => state.size)
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)
  const [frame, setFrame] = useState<Frame | null>(null)
  const parts = useRef<ReturnType<typeof splitOutfit> | null>(null)

  // 加载成品穿搭
  useEffect(() => {
    let cancelled = false
    const started = performance.now()
    loadAvatarAsset(OUTFIT_URL)
      .then((loaded) => {
        if (cancelled) return
        const scene = loaded.scene
        parts.current = splitOutfit(scene)
        scene.updateMatrixWorld(true)
        setRoot(scene)
        setFrame(frameForHeight(OUTFIT_LANDMARKS.height, camera))
        const triangles = countTriangles(scene)
        onBuilt?.({
          pieces: [parts.current.body, parts.current.tshirt, parts.current.trousers].filter(Boolean).length,
          triangles,
          ms: performance.now() - started,
        })
        onReady()
      })
      .catch((error) => {
        if (!cancelled) onError?.(`穿搭资产加载失败：${error instanceof Error ? error.message : String(error)}`)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /** 服装可见性与颜色跟随用户选择。 */
  useEffect(() => {
    const p = parts.current
    if (!p) return
    const top = garments.find((g) => g.category === 'top' || g.category === 'dress')
    const bottom = garments.find((g) => g.category === 'bottom')
    if (p.tshirt) {
      p.tshirt.visible = Boolean(top)
      if (top) applyColor(p.tshirt, top.colorHex)
    }
    if (p.trousers) {
      p.trousers.visible = Boolean(bottom)
      if (bottom) applyColor(p.trousers, bottom.colorHex)
    }
  }, [garments, root])

  /** 相机：按视角定位，并把画面框在全身。 */
  useEffect(() => {
    if (!frame) return
    const [x, y, z] = VIEW_DIRECTIONS[view]
    const dir = new THREE.Vector3(x, y, z).normalize()
    // 局部验收：把相机推向肩部或腰裆区域，距离缩短到 1/5
    const targets: Record<string, [number, number, number, number]> = {
      shoulder: [0, 1.30, 0, 0.22],
      waist: [0, 1.00, 0, 0.22],
    }
    const spec = detail ? targets[detail] : null
    const center = spec ? new THREE.Vector3(spec[0], spec[1], spec[2]) : frame.center
    const distance = spec ? frame.distance * spec[3] : frame.distance
    camera.position.copy(center.clone().addScaledVector(dir, distance))
    camera.lookAt(center)
    camera.updateProjectionMatrix()
    if (controls.current) {
      controls.current.target.copy(center)
      controls.current.update()
    }
  }, [frame, view, size.width, size.height, resetSignal, camera, detail])

  const object = useMemo(() => root, [root])
  return (
    <>
      {object ? <primitive object={object} /> : null}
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

function countTriangles(root: THREE.Object3D): number {
  let total = 0
  root.traverse((object) => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh) return
    const index = mesh.geometry.getIndex()
    const pos = mesh.geometry.getAttribute('position')
    total += index ? index.count / 3 : pos ? pos.count / 3 : 0
  })
  return Math.round(total)
}

/** 改材质颜色（成品服装只改颜色，不动几何）。 */
function applyColor(mesh: THREE.Mesh, hex: string): void {
  const color = new THREE.Color(hex)
  const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
  for (const material of materials) {
    const std = material as THREE.MeshStandardMaterial
    if (!std || !std.color) continue
    std.color.copy(color)
    std.needsUpdate = true
  }
}
