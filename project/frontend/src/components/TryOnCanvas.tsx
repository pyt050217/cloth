import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas } from '@react-three/fiber'
import { ContactShadows, OrbitControls, Stage } from '@react-three/drei'
import {
  buildClothing,
  buildHuman,
  colorToHex,
  type BodyShape,
  type ClothingCategory,
} from '../three/human'

export interface WornItem {
  category: ClothingCategory
  color: string | null
}

/**
 * 3D 人体展示：人体 + 已选服装。
 *
 * - 人体是真实 3D 网格（程序化几何体），支持旋转、缩放与重置视角。
 * - 服装是贴合身体部位的独立 3D 网格，不是二维图片覆盖。
 * - `heightM` / `bodyType` 通过 `body` 传入，已作为体型调整接口预留。
 */
export function TryOnCanvas({
  body,
  items,
  resetSignal,
}: {
  body: BodyShape
  items: WornItem[]
  resetSignal: number
}) {
  const controls = useRef<React.ComponentRef<typeof OrbitControls>>(null)

  useEffect(() => {
    controls.current?.reset()
  }, [resetSignal])

  return (
    <Canvas
      shadows
      camera={{ position: [0, 1.05, 3.4], fov: 38 }}
      dpr={[1, 1.75]}
      gl={{ antialias: true }}
    >
      <color attach="background" args={['#eef1f5']} />
      <Stage intensity={0.55} environment={null} shadows={false}>
        <HumanAndClothes body={body} items={items} />
      </Stage>
      <ContactShadows
        position={[0, 0.005, 0]}
        opacity={0.35}
        scale={4}
        blur={2.4}
        far={1.2}
      />
      <OrbitControls
        ref={controls}
        makeDefault
        target={[0, 0.95, 0]}
        enablePan={false}
        minDistance={1.8}
        maxDistance={6}
        minPolarAngle={0.25}
        maxPolarAngle={Math.PI * 0.62}
      />
    </Canvas>
  )
}

function HumanAndClothes({
  body,
  items,
}: {
  body: BodyShape
  items: WornItem[]
}) {
  const human = useMemo(() => buildHuman(body), [body])

  const clothes = useMemo(
    () =>
      items.map((item) => ({
        key: item.category,
        object: buildClothing(item.category, body, {
          color: colorToHex(item.color, item.category),
        }),
      })),
    [body, items],
  )

  return (
    <group>
      <primitive object={human} />
      {clothes.map(({ key, object }) => (
        <primitive key={key} object={object} />
      ))}
    </group>
  )
}

/** 供页面使用的“重置视角”信号：每次调用让 Canvas 回到初始机位。 */
export function useViewReset(): { signal: number; reset: () => void } {
  const [signal, setSignal] = useState(0)
  return { signal, reset: () => setSignal((value) => value + 1) }
}
