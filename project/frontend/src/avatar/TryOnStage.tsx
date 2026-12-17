/**
 * 试穿舞台（成品服装 + morph 版）。
 *
 * 每件服装是独立 GLB，内含人体与服装网格以及全部 morph。
 * 切换服装时加载对应 GLB，版型与体型通过 morph 权重实时插值——不重建几何。
 *
 * 为什么每件 GLB 都带一份人体：离线烘焙时服装是在那具人体上拟合的，
 * 两者顶点一一对应；分开加载反而要维护「人体版本 ↔ 服装版本」的配对关系，
 * 更容易出错。代价是每件约 750 KB–1 MB，7 件合计 5.8 MB。
 */

import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { PRESET_CAMERA, VIEW_DIRECTIONS, type ViewAngle } from './assets'
import { loadAvatarAsset } from './loader'
import {
  BODY_URL,
  TEMPLATES,
  applyMorphs,

  templateFor,
  tuneMesh,
  type BodyShift,
  type TemplateInfo,
} from '../tryon/catalog'
import type { GarmentSpec } from '../tryon/spec'

export interface TryOnStageProps {
  view: ViewAngle
  resetSignal: number
  /** 要穿在身上的服装（已按互斥规则过滤） */
  garments: GarmentSpec[]
  /** 体型：由页面上的「偏瘦 / 标准 / 偏丰满」选择 */
  bodyShift: BodyShift
  onBuilt?: (info: { template: string; label: string; ms: number; triangles: number }) => void
  onError?: (message: string) => void
}

/** 舞台上最多同时显示的两件：上衣 + 下装，或者连衣裙。 */
interface OutfitPlan {
  top: GarmentSpec | null
  bottom: GarmentSpec | null
  dress: GarmentSpec | null
}

function planOf(garments: GarmentSpec[]): OutfitPlan {
  const dress = garments.find((g) => g.category === 'dress') ?? null
  if (dress) return { top: null, bottom: null, dress }
  return {
    top: garments.find((g) => g.category === 'top') ?? null,
    bottom: garments.find((g) => g.category === 'bottom') ?? null,
    dress: null,
  }
}

export function TryOnStage({
  view,
  resetSignal,
  garments,
  bodyShift,
  onBuilt,
  onError,
}: TryOnStageProps) {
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
          <OutfitScene
            view={view}
            resetSignal={resetSignal}
            garments={garments}
            bodyShift={bodyShift}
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
      <span>正在载入服装 {Math.round(progress)}%</span>
    </div>
  )
}

/** 摄影棚灯光：柔和主光 + 补光 + 轮廓光。刻意压低对比度。 */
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

/** 一个已加载的模板（人体 + 服装）。 */
interface LoadedTemplate {
  info: TemplateInfo
  root: THREE.Group
  body: THREE.Mesh | null
  garment: THREE.Mesh | null
}

function OutfitScene({
  view,
  resetSignal,
  garments,
  bodyShift,
  onReady,
  onBuilt,
  onError,
}: {
  view: ViewAngle
  resetSignal: number
  garments: GarmentSpec[]
  bodyShift: BodyShift
  onReady: () => void
  onBuilt?: TryOnStageProps['onBuilt']
  onError?: (message: string) => void
}) {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera
  const size = useThree((state) => state.size)
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)
  const [frame, setFrame] = useState<Frame | null>(null)
  const [loaded, setLoaded] = useState<Record<string, LoadedTemplate>>({})
  const [bodyRoot, setBodyRoot] = useState<THREE.Mesh | null>(null)
  const [headHeight, setHeadHeight] = useState(1.66)

  /** 共用人体：只加载一次。 */
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(BODY_URL)
      .then((asset) => {
        if (cancelled) return
        let body: THREE.Mesh | null = null
        asset.scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          tuneMesh(mesh, 'body')
          body = mesh
        })
        if (body) {
          const box = new THREE.Box3().setFromObject(body)
          setHeadHeight(box.max.y)
          setBodyRoot(body)
        }
      })
      .catch((error) => {
        if (!cancelled) onError?.(`人体加载失败：${error instanceof Error ? error.message : String(error)}`)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const plan = useMemo(() => planOf(garments), [garments])
  const wanted = useMemo(() => {
    const specs: { spec: GarmentSpec; info: TemplateInfo }[] = []
    for (const spec of [plan.top, plan.bottom, plan.dress]) {
      if (!spec) continue
      const info = templateFor(spec)
      if (info) specs.push({ spec, info })
    }
    return specs
  }, [plan])

  /** 按需加载模板（同一 URL 只加载一次，loader 内部已缓存）。 */
  useEffect(() => {
    let cancelled = false
    const missing = wanted.filter(({ info }) => !loaded[info.id])
    if (missing.length === 0) {
      // 没有任何可用服装（例如连衣裙暂无资产）时也要结束加载态，
      // 否则界面会一直停在「正在载入服装 0%」（2026-12-17 实测）
      onReady()
      return
    }
    for (const { info } of missing) {
      const started = performance.now()
      loadAvatarAsset(info.url)
        .then((asset) => {
          if (cancelled) return
          const root = asset.scene
          let garment: THREE.Mesh | null = null
          root.traverse((object) => {
            const mesh = object as THREE.Mesh
            if (!mesh.isMesh) return
            tuneMesh(mesh, 'garment')
            garment = mesh
          })
          const triangles = countTriangles(garment)
          onBuilt?.({
            template: info.id,
            label: info.label,
            ms: performance.now() - started,
            triangles,
          })
          setLoaded((current) => ({
            ...current,
            [info.id]: { info, root, body: null, garment },
          }))
          onReady()
        })
        .catch((error) => {
          if (!cancelled) {
            onError?.(`服装「${info.label}」加载失败：${error instanceof Error ? error.message : String(error)}`)
          }
        })
    }
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted])

  /** 服装颜色与版型跟随用户选择。 */
  useEffect(() => {
    for (const { spec, info } of wanted) {
      const entry = loaded[info.id]
      if (!entry || !entry.garment) continue
      applyMorphs(entry.garment, spec.fit, bodyShift)
      applyColor(entry.garment, spec.colorHex)
    }
  }, [loaded, wanted, bodyShift])

  /** 相机取景：以人体高度为准。 */
  useEffect(() => {
    if (!frame) {
      setFrame(frameForHeight(headHeight, camera))
      return
    }
    const [x, y, z] = VIEW_DIRECTIONS[view]
    const dir = new THREE.Vector3(x, y, z).normalize()
    camera.position.copy(frame.center.clone().addScaledVector(dir, frame.distance))
    camera.lookAt(frame.center)
    camera.updateProjectionMatrix()
    if (controls.current) {
      controls.current.target.copy(frame.center)
      controls.current.update()
    }
  }, [frame, view, size.width, size.height, resetSignal, camera, headHeight])

  /**
   * 渲染内容：**一具人体 + 所有需要的服装网格**。
   *
   * 不直接挂载整棵 root，因为每件 GLB 都自带人体，同时挂载会叠出多具人体
   * 互相穿插（2026-12-17 实测：胸口与腰腹成片碎片）。
   * 这里只取第一件的人体，服装网格则逐件取出、统一挂到同一父节点下，
   * 保证视野里永远只有一具身体 + 各自独立的服装。
   */
  /** 人体也跟随体型切换（否则只有衣服在变、人没变）。 */
  useEffect(() => {
    if (!bodyRoot) return
    applyMorphs(bodyRoot, 'regular', bodyShift)
  }, [bodyRoot, bodyShift])

  const bodyMesh = bodyRoot

  const garmentMeshes = useMemo(
    () =>
      wanted
        .map(({ info }) => loaded[info.id]?.garment)
        .filter((mesh): mesh is THREE.Mesh => Boolean(mesh)),
    [loaded, wanted],
  )

  return (
    <>
      {bodyMesh ? <primitive object={bodyMesh} /> : null}
      {garmentMeshes.map((mesh) => (
        <primitive key={mesh.uuid} object={mesh} />
      ))}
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

function countTriangles(mesh: THREE.Mesh | null): number {
  if (!mesh) return 0
  const index = mesh.geometry.getIndex()
  const pos = mesh.geometry.getAttribute('position')
  return Math.round(index ? index.count / 3 : pos ? pos.count / 3 : 0)
}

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

export { TEMPLATES }
