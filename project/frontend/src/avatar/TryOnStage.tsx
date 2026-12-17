/**
 * 试穿舞台：把「我的形象」里的人体换上试穿服装。
 *
 * 复用 v9 人体与 modelV9 的整备流程（肤色贴图、morph、渲染设置），
 * 只额外做两件事：
 *   1. 隐藏模型自带的运动服（否则会和试穿的衣服重叠）；
 *   2. 用 garmentGeometry 在人体上派生试穿服装，并让衣服跟随同一个 morph。
 *
 * 视角与「我的形象」一致（正面 / 侧面 / 背面 / 四分之三），可拖动旋转、滚轮缩放。
 */

import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { PRESET_CAMERA, VIEW_DIRECTIONS, type ViewAngle } from './assets'
import { loadAvatarAsset } from './loader'
import { BASE, morphWeights, type AvatarParams } from './parametrics'
import {
  V9_BODY_URL,
  V9_HAIR_URLS,
  applyMorphWeights,
  bodyMeshOf,
  preloadSkinTextures,
  prepareAvatarScene,
  roleOfMesh,
  skinIdFromHex,
  tuneClothAndHair,
  type HairStyle,
} from './modelV9'
import { buildTryOn, disposeTryOn, syncPartMorphs, syncTryOnMorphs, type TryOnResult } from '../tryon/engine'
import type { GarmentSpec } from '../tryon/spec'

export interface TryOnStageProps {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  hair?: HairStyle
  /** 要穿在身上的服装（已按互斥规则过滤） */
  garments: GarmentSpec[]
  /** 是否启用布料模拟（默认开启；本地验证可关闭） */
  simulate?: boolean
  /** 试穿构建完成后的回调（用于界面显示件数与耗时） */
  onBuilt?: (info: { pieces: number; triangles: number; simMs?: number; penetrating?: number }) => void
  onError?: (message: string) => void
}

export function TryOnStage({
  params,
  view,
  resetSignal,
  hair = 'long',
  garments,
  simulate = true,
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
        <color attach="background" args={['#f7f3ec']} />
        <StudioLights />
        <Suspense fallback={null}>
          <TryOnCharacter
            params={params}
            view={view}
            resetSignal={resetSignal}
            hair={hair}
            garments={garments}
            simulate={simulate}
            onReady={() => setLoading(false)}
            onBuilt={onBuilt}
            onError={onError}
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

function frameForHeight(heightM: number, camera: THREE.PerspectiveCamera): Frame {
  const vFov = (camera.fov * Math.PI) / 180
  const fitHeight = heightM / (2 * Math.tan(vFov / 2))
  const widthM = heightM * 0.34
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect)
  const fitWidth = widthM / (2 * Math.tan(hFov / 2))
  return {
    center: new THREE.Vector3(0, heightM / 2, 0),
    distance: Math.max(fitHeight, fitWidth) * 1.18,
  }
}

function TryOnCharacter({
  params,
  view,
  resetSignal,
  hair,
  garments,
  simulate,
  onReady,
  onBuilt,
  onError,
}: {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  hair: HairStyle
  garments: GarmentSpec[]
  simulate: boolean
  onReady: () => void
  onBuilt?: (info: { pieces: number; triangles: number; simMs?: number; penetrating?: number }) => void
  onError?: (message: string) => void
}) {
  const [asset, setAsset] = useState<{ scene: THREE.Group } | null>(null)
  const [hairScene, setHairScene] = useState<THREE.Group | null>(null)
  const [textures, setTextures] = useState<Map<string, THREE.Texture>>(new Map())
  const [frame, setFrame] = useState<Frame | null>(null)
  const [tryOn, setTryOn] = useState<TryOnResult | null>(null)
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera
  const size = useThree((state) => state.size)
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)
  const paramsRef = useRef(params)
  paramsRef.current = params
  /** 最近一次构建出的试穿网格，卸载/重建时据此释放。 */
  const lastTryOn = useRef<TryOnResult | null>(null)

  // 肤色贴图
  useEffect(() => {
    let cancelled = false
    preloadSkinTextures(new THREE.TextureLoader()).then((map) => {
      if (!cancelled) setTextures(new Map(map))
    })
    return () => {
      cancelled = true
    }
  }, [])

  // 人体
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(V9_BODY_URL)
      .then((loaded) => {
        if (cancelled) return
        const scene = loaded.scene.clone(true)
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
          mesh.frustumCulled = false
          // 自带运动服必须藏起来：它是真实网格，会和试穿衣服重叠。
          if (roleOfMesh(mesh) === 'cloth') mesh.visible = false
        })
        scene.updateMatrixWorld(true)
        setAsset({ scene })
        setFrame(frameForHeight(BASE.height, camera))
        onReady()
      })
      .catch(() => onError?.('人体模型加载失败，请刷新重试'))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 发型
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(V9_HAIR_URLS[hair])
      .then((loaded) => {
        if (cancelled) return
        const scene = loaded.scene
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
        })
        tuneClothAndHair(scene)
        applyMorphWeights(scene, morphWeights(paramsRef.current) as unknown as Record<string, number>)
        setHairScene(scene)
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [hair])

  // 参数变化：整备人体 → 同步部件 morph → 重建试穿服装
  useEffect(() => {
    if (!asset) return
    const weights = morphWeights(params) as unknown as Record<string, number>
    prepareAvatarScene(asset.scene, weights, skinIdFromHex(params.skin), textures)

    const body = bodyMeshOf(asset.scene)
    if (!body) {
      onError?.('没有在模型里找到人体网格')
      return
    }
    syncPartMorphs(asset.scene, weights)
    if (hairScene) applyMorphWeights(hairScene, weights)

    /**
     * 重建服装。
     *
     * 这里**不能**在 setState 的 updater 里释放旧几何：
     * React 的 updater 可能被调用两次（StrictMode 下必然双跑），
     * 第二次执行时第一个结果已经被释放，渲染出来的是一堆野指针，
     * 整页直接白屏。改为在 ref 里记录「上一批」，新结果赋好之后再释放它。
     */
    const result = buildTryOn(body, garments, simulate ? undefined : { simulate: false })
    const influences = body.morphTargetInfluences ?? []
    for (const piece of result.pieces) {
      if (!piece.mesh.morphTargetInfluences) continue
      for (let i = 0; i < piece.mesh.morphTargetInfluences.length; i += 1) {
        piece.mesh.morphTargetInfluences[i] = influences[i] ?? 0
      }
    }
    syncTryOnMorphs(result.pieces, body)

    const triangles = result.stats.reduce((sum, item) => sum + item.triangles, 0)
    const simMs = result.simulation.reduce((sum, item) => sum + item.ms, 0)
    const penetrating = result.simulation.reduce((sum, item) => sum + item.penetrating, 0)
    onBuilt?.({ pieces: result.pieces.length, triangles, simMs, penetrating })
    const previous = lastTryOn.current
    lastTryOn.current = result
    setTryOn(result)
    // 先让 React 换上新网格，下一帧再释放旧的，避免正在渲染的对象被销毁
    if (previous) requestAnimationFrame(() => disposeTryOn(previous))

    setFrame(frameForHeight(params.heightCm / 100, camera))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, params, textures, hairScene, garments, simulate])

  // 卸载时释放最后一组服装
  useEffect(() => {
    return () => {
      const last = lastTryOn.current
      lastTryOn.current = null
      if (last) disposeTryOn(last)
    }
  }, [])

  // 相机
  useEffect(() => {
    if (!frame) return
    const [x, y, z] = VIEW_DIRECTIONS[view]
    const dir = new THREE.Vector3(x, y, z).normalize()
    const center = frame.center
    const distance = frame.distance
    camera.position.copy(center.clone().addScaledVector(dir, distance))
    camera.lookAt(center)
    camera.updateProjectionMatrix()
    if (controls.current) {
      controls.current.target.copy(center)
      controls.current.update()
    }
  }, [frame, view, size.width, size.height, resetSignal, camera])

  const grouped = useMemo(() => (tryOn ? tryOn.group : null), [tryOn])

  return (
    <>
      {asset ? <primitive object={asset.scene} /> : null}
      {hairScene ? <primitive object={hairScene} /> : null}
      {grouped ? <primitive object={grouped} /> : null}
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
