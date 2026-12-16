/**
 * 参数化人体 3D 舞台（v9）。
 *
 * v9 与旧 body.glb 的差异：
 *   旧：单网格 + 三个材质槽（Human.body / TopCloth / PantsCloth），肤色靠 material.color
 *   新：人体（BodyClean，10 morph）、眼、眉、睫、服装都是独立网格，肤色是贴图
 * 因此这里不再按材质槽名改颜色，而是走 modelV9 的统一流程。
 */

import { Suspense, useEffect, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { ContactShadows, OrbitControls, useProgress } from '@react-three/drei'
import * as THREE from 'three'
import { PRESET_CAMERA, VIEW_DIRECTIONS, type ViewAngle } from './assets'
import { loadAvatarAsset, type LoadedAsset } from './loader'
import { BASE, morphWeights, type AvatarParams } from './parametrics'
import {
  V9_BODY_URL,
  V9_HAIR_URLS,
  applyMorphWeights,
  preloadSkinTextures,
  prepareAvatarScene,
  tuneClothAndHair,
  skinIdFromHex,
  type HairStyle,
} from './modelV9'

export const PARAM_AVATAR_URL = V9_BODY_URL

export interface ParamAvatarStageProps {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  fullscreen: boolean
  hair?: HairStyle
  onMeasured?: (info: { height: number; centerY: number }) => void
}

export function ParamAvatarStage({
  params,
  view,
  resetSignal,
  fullscreen,
  hair = 'long',
  onMeasured,
}: ParamAvatarStageProps) {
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
            hair={hair}
            onReady={() => setLoading(false)}
            onMeasured={onMeasured}
          />
        </Suspense>
        <ContactShadows
          position={[0, 0.002, 0]}
          opacity={0.26}
          scale={4}
          blur={2.4}
          far={2}
          color="#6b5d4f"
        />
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

function ParamCharacter({
  params,
  view,
  resetSignal,
  fullscreen,
  hair,
  onReady,
  onMeasured,
}: {
  params: AvatarParams
  view: ViewAngle
  resetSignal: number
  fullscreen: boolean
  hair: HairStyle
  onReady: () => void
  onMeasured?: (info: { height: number; centerY: number }) => void
}) {
  const [asset, setAsset] = useState<LoadedAsset | null>(null)
  const [hairAsset, setHairAsset] = useState<LoadedAsset | null>(null)
  // 发型加载是异步的，加载完成时要用「当时最新」的参数，因此用 ref 保存一份。
  const paramsRef = useRef(params)
  paramsRef.current = params
  const [failed, setFailed] = useState(false)
  const [frame, setFrame] = useState<Frame | null>(null)
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera
  const size = useThree((state) => state.size)
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)
  const [textures, setTextures] = useState<Map<string, THREE.Texture>>(new Map())
  useEffect(() => {
    let cancelled = false
    preloadSkinTextures(new THREE.TextureLoader()).then((m) => {
      if (!cancelled) setTextures(new Map(m))
    })
    return () => { cancelled = true }
  }, [])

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
        })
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

  // 发型按需加载
  useEffect(() => {
    let cancelled = false
    loadAvatarAsset(V9_HAIR_URLS[hair])
      .then((loaded) => {
        if (cancelled) return
        // 注意：不要 clone。GLTFLoader 已经返回独立场景；
        // clone(true) 会共享 geometry 但重挂材质，卡片头发的 UV/alpha 会错乱。
        const scene = loaded.scene
        scene.traverse((object) => {
          const mesh = object as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.castShadow = true
          mesh.receiveShadow = true
        })
        // 发型是单独加载的，prepareAvatarScene 只处理主模型，
        // 这里必须单独调用一次，否则头发的 alphaTest/depthWrite 不会修正，
        // 渲染出来是两撮挂在脸颊的深色条状物（2026-12-16 实测）。
        tuneClothAndHair(scene)
        // 头发现在是带 height_inc/height_dec 的 GLB。
        // 不应用权重的话，身高拉长时头发不动，头顶会露出（秃头效果）。
        applyMorphWeights(scene, morphWeights(paramsRef.current) as unknown as Record<string, number>)
        setHairAsset({ scene, animations: [] })
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [hair])

  useEffect(() => {
    if (!asset) return
    prepareAvatarScene(
      asset.scene,
      morphWeights(params) as unknown as Record<string, number>,
      skinIdFromHex(params.skin),
      textures,
    )
    if (hairAsset) {
      applyMorphWeights(hairAsset.scene, morphWeights(params) as unknown as Record<string, number>)
    }
    const heightM = params.heightCm / 100
    setFrame(frameForHeight(heightM, camera))
    onMeasured?.({ height: heightM, centerY: heightM / 2 })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, params, textures, hairAsset])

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
      {hairAsset ? <primitive object={hairAsset.scene} /> : null}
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
