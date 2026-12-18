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
import { applyProjection, buildProjection, type ProjectionResult } from '../tryon/projection'
import {
  V9_BODY_URL,
  V9_HAIR_URLS,
  applyMorphWeights,
  applySkinTexture,
  preloadSkinTextures,
  skinIdFromHex,
  tuneClothAndHair,
} from './modelV9'
import {
  TEMPLATES,
  applyMorphs,

  templateFor,
  tuneMesh,
  type TemplateInfo,
} from '../tryon/catalog'
import type { GarmentSpec } from '../tryon/spec'

export interface TryOnStageProps {
  view: ViewAngle
  resetSignal: number
  /** 要穿在身上的服装（已按互斥规则过滤） */
  garments: GarmentSpec[]
  /** 身材 morph 权重：来自用户保存的个人形象（见 avatar/profile.ts） */
  morphs: Record<string, number>
  /** 肤色 hex（与「我的形象」同一个字段） */
  skin: string
  /** 发型 */
  hair: 'long' | 'ponytail' | 'short'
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
  morphs,
  skin,
  hair,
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
            morphs={morphs}
            skin={skin}
            hair={hair}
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
  const widthM = heightM * 0.52
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
  const fitWidth = widthM / (2 * Math.tan(hFov / 2))
  return {
    center: new THREE.Vector3(0, heightM / 2, 0),
    // 1.28 留出头顶与脚底余量，避免发型被裁掉
    distance: Math.max(fitHeight, fitWidth) * 1.28,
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
  morphs,
  skin,
  hair,
  onReady,
  onBuilt,
  onError,
}: {
  view: ViewAngle
  resetSignal: number
  garments: GarmentSpec[]
  morphs: Record<string, number>
  skin: string
  hair: 'long' | 'ponytail' | 'short'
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
  const [skinTextures, setSkinTextures] = useState<Map<string, THREE.Texture>>(new Map())
  const [hairScene, setHairScene] = useState<THREE.Group | null>(null)
  /** 每件服装到人体的投影关系（只建一次） */
  const projections = useRef<Map<string, ProjectionResult>>(new Map())

  /**
   * 人体直接使用 v9 —— 与「我的形象」是**同一个资产**，因此比例、肤色、
   * 发型天然一致；头发 GLB 的 height_inc 位移（+0.72 m）也只对 v9 成立。
   *
   * 早期试过重建人体再注入同名 morph，但 Blender 导出环节会丢失 shape key
   * （导出前数据正确、导出后 morph 全 0 且高度变 28.8 m，2026-12-17 反复实测），
   * 因此改回直接用 v9，服装另走运行时投影（见 tryon/projection.ts）。
   */
  useEffect(() => {
    let cancelled = false
    Promise.all([
      loadAvatarAsset(V9_BODY_URL),
      preloadSkinTextures(new THREE.TextureLoader()),
    ])
      .then(([asset, textures]) => {
        if (cancelled) return
        setSkinTextures(new Map(textures))
        /**
         * ⚠️ 必须 clone。
         *
         * `loadAvatarAsset` 有模块级缓存，同一 URL 返回**同一个 scene 对象**。
         * 「我的形象」页也用这个缓存，两边直接挂同一个对象会让
         * morphTargetInfluences 互相覆盖——实测表现为人体权重被设成全 1，
         * 几何被拉裂、服装破洞（2026-12-17）。
         * clone 后各页持有独立的 mesh，权重互不干扰。
         */
        const clone = asset.scene.clone(true)
        // 用数组收集：traverse 回调内的赋值不会被 TS 收窄识别
        const bodyList: THREE.Mesh[] = []
        clone.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          tuneMesh(mesh, 'body')
          bodyList.push(mesh)
        })
        const body: THREE.Mesh | null = bodyList[0] ?? null
        if (body) {
          const box = new THREE.Box3().setFromObject(body)
          setHeadHeight(box.max.y)
          /**
           * 立刻清零。GLTFLoader 会把 morphTargetInfluences 全部初始化为 0，
           * 但 clone(true) 之后某些版本会继承源对象的值（全 1），
           * 导致人体被同时拉向所有 inc/dec 方向、几何撕裂。
           * 这里显式清零，后续 effect 再按形象设置真实权重。
           */
          if (body.morphTargetInfluences) {
            body.morphTargetInfluences.fill(0)
          }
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

  /** 服装颜色跟随用户选择（形态由下面的投影 effect 处理）。 */
  useEffect(() => {
    for (const { spec, info } of wanted) {
      const entry = loaded[info.id]
      if (!entry?.garment) continue
      applyColor(entry.garment, spec.colorHex)
    }
  }, [loaded, wanted])

  /** 人体：应用身材 morph + 肤色贴图。 */
  useEffect(() => {
    if (!bodyRoot) return
    applyMorphs(bodyRoot, 'regular', morphs)
    if (skinTextures.size > 0) {
      applySkinTexture(bodyRoot, skinIdFromHex(skin), skinTextures)
    }
    /**
     * 服装跟随人体。
     *
     * 现在的资产有两类，判定方式不能只看某一个键名：
     * 1. **10-measure 形变**（新 T 恤）：烘焙了 shoulder / bust / waist / hip /
     *    height 各 inc/dec，共 10 个键，与 v9 人体的 measure 同名同义，
     *    直接用 `applyMorphs` 把同一份权重喂给服装即可。
     * 2. **Refit 成品**（其余旧资产）：只有 `body_slim` / `body_full` 两个体型键，
     *    同样走 `applyMorphs`。
     * 两者都不做运行时投影——投影在胸口会破洞（2026-12-17 实测）。
     *
     * 投影只在**两套键都没有**时作为回退启用。
     */
    for (const { spec, info } of wanted) {
      const entry = loaded[info.id]
      if (!entry?.garment) continue
      const garmentMorphs = entry.garment.morphTargetDictionary ?? {}
      const hasMeasureMorph = 'bust_inc' in garmentMorphs || 'height_inc' in garmentMorphs
      const hasRefitMorph = 'body_slim' in garmentMorphs || 'body_full' in garmentMorphs
      if (hasMeasureMorph || hasRefitMorph) {
        applyMorphs(entry.garment, spec.fit, morphs)
      } else {
        // 回退：老资产没有 body_* 形变，走运行时投影
        let projection = projections.current.get(info.id)
        if (!projection) {
          const saved = bodyRoot.morphTargetInfluences?.slice()
          if (bodyRoot.morphTargetInfluences) bodyRoot.morphTargetInfluences.fill(0)
          projection = buildProjection(bodyRoot.geometry, entry.garment.geometry) ?? undefined
          if (saved && bodyRoot.morphTargetInfluences) {
            for (let i = 0; i < saved.length; i += 1) bodyRoot.morphTargetInfluences[i] = saved[i]
          }
          if (projection) projections.current.set(info.id, projection)
        }
        if (projection) applyProjection(bodyRoot, entry.garment, projection)
        applyMorphs(entry.garment, spec.fit, {})
      }
    }
  }, [bodyRoot, morphs, skin, skinTextures])

  /** 发型：与「我的形象」共用同一套 GLB 与同样的 morph 同步方式。 */
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(V9_HAIR_URLS[hair])
      .then((asset) => {
        if (cancelled) return
        const scene = asset.scene
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
        })
        tuneClothAndHair(scene)
        applyMorphWeights(scene, morphs)
        setHairScene(scene)
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hair])

  /** 发型也要跟随身材 morph（否则身高变化时头发停在原位）。 */
  useEffect(() => {
    if (hairScene) applyMorphWeights(hairScene, morphs)
  }, [hairScene, morphs])

  /** 相机取景：按人体高度框住全身，并按视角定位。 */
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
      {hairScene ? <primitive object={hairScene} /> : null}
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
