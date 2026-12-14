import { useEffect, useState } from 'react'
import { listGarmentPhotos } from '../api/client'
import type { Garment, GarmentPhoto } from '../types'

export interface GarmentVisual {
  garment: Garment
  photoUrl: string | null
  photos: GarmentPhoto[]
}

/**
 * 一次性取回所有衣物的照片。
 *
 * 之前每张卡片各自 fetch，衣橱一大就会并发几十个请求；
 * 这里合并成每件衣物一次（仍然走需要鉴权的照片接口，不绕过权限），
 * 失败只影响那一件衣物的图片，不影响列表本身。
 */
export function useGarmentVisuals(garments: Garment[]): {
  visuals: GarmentVisual[]
  loadingPhotos: boolean
} {
  const [photoMap, setPhotoMap] = useState<Record<string, GarmentPhoto[]>>({})
  const [loadingPhotos, setLoadingPhotos] = useState(false)

  const ids = garments.map((garment) => garment.id).join(',')

  useEffect(() => {
    if (!ids) {
      setPhotoMap({})
      return
    }
    let cancelled = false
    setLoadingPhotos(true)
    const missing = garments.filter((garment) => !(garment.id in photoMap))
    Promise.all(
      missing.map(async (garment) => {
        try {
          const photos = await listGarmentPhotos(garment.id)
          return [garment.id, photos] as const
        } catch {
          return [garment.id, [] as GarmentPhoto[]] as const
        }
      }),
    )
      .then((entries) => {
        if (cancelled) return
        setPhotoMap((current) => {
          const next = { ...current }
          for (const [id, photos] of entries) next[id] = photos
          return next
        })
      })
      .finally(() => {
        if (!cancelled) setLoadingPhotos(false)
      })
    return () => {
      cancelled = true
    }
    // 只依赖 id 列表；photoMap 只用于跳过已取过的衣物。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids])

  const visuals = garments.map((garment) => {
    const photos = photoMap[garment.id] ?? []
    return {
      garment,
      photos,
      photoUrl: photos[0]?.url ?? null,
    }
  })

  return { visuals, loadingPhotos }
}

/** 文本框：照片不可用时给一个带类别首字的占位，避免空白格。 */
export function categoryInitial(category: string): string {
  switch (category) {
    case 'top':
      return '衣'
    case 'bottom':
      return '裤'
    case 'dress':
      return '裙'
    case 'shoes':
      return '鞋'
    case 'outerwear':
      return '外'
    case 'bag':
      return '包'
    case 'accessories':
      return '饰'
    default:
      return '?'
  }
}
