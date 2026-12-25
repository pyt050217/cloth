import { lazy, Suspense, useEffect, useState } from 'react'
import './App.css'
import {
  createLocation,
  currentUser,
  describeError,
  listLocations,
  logout as apiLogout,
  onUnauthorized,
} from './api/client'
import { ErrorBanner } from './components/Feedback'
import { AvatarPhotoPage } from './pages/AvatarPhotoPage'
import { CapturePage } from './pages/CapturePage'
import { DailyOutfitPage } from './pages/DailyOutfitPage'
import { LoginPage } from './pages/LoginPage'
import { RecommendPage } from './pages/RecommendPage'
const ParamAvatarPage = lazy(() =>
  import('./pages/ParamAvatarPage').then((module) => ({ default: module.ParamAvatarPage })),
)
// 试穿页同样依赖 three / react-three，与个人形象一起按需加载。
const TryOnPage = lazy(() =>
  import('./pages/TryOnPage').then((module) => ({ default: module.TryOnPage })),
)
// 3D 相关的 three / react-three 体积较大，只在打开试穿页时加载。
import { ShoppingAdvisorPage } from './pages/ShoppingAdvisorPage'
import { TryOn2DPage } from './pages/TryOn2DPage'
import { WardrobePage } from './pages/WardrobePage'
import type { Location, User } from './types'

type Tab =
  | 'wardrobe'
  | 'capture'
  | 'recommend'
  | 'avatar'
  | 'tryon'
  | 'tryon2d'
  | 'daily'
  | 'advisor'

/**
 * 虚拟试穿暂时下线（2026-12-18）。
 * 旧的 3D 试穿路线（v9 人体 / morph 适配 / 实时三维）已停止维护，
 * 代码与资产保留，入口隐藏；待新的 2D 方案验收后再恢复。
 */
const TRYON_ENABLED = false

const TABS: { key: Tab; label: string }[] = [
  { key: 'wardrobe', label: '衣橱' },
  { key: 'capture', label: '添加衣物' },
  { key: 'recommend', label: '今日推荐' },
  { key: 'avatar', label: '我的形象' },
  { key: 'tryon2d', label: '虚拟试穿' },
  ...(TRYON_ENABLED ? [{ key: 'tryon' as Tab, label: '虚拟试穿（旧）' }] : []),
  { key: 'daily', label: '每日穿搭' },
  { key: 'advisor', label: '购衣推荐' },
]

export default function App() {
  const [checking, setChecking] = useState(true)
  const [user, setUser] = useState<User | null>(null)
  const [tab, setTab] = useState<Tab>('wardrobe')
  const [locations, setLocations] = useState<Location[]>([])
  const [refreshKey, setRefreshKey] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [locationTried, setLocationTried] = useState(false)
  const [avatarMode, setAvatarMode] = useState<'photos' | 'params'>('photos')

  // 会话失效时统一回到登录页。
  useEffect(() => {
    onUnauthorized(() => {
      setUser(null)
      setLocations([])
    })
    return () => onUnauthorized(null)
  }, [])

  // 刷新页面后恢复登录状态。
  useEffect(() => {
    let cancelled = false
    currentUser()
      .then((restored) => {
        if (!cancelled) setUser(restored)
      })
      .catch(() => {
        if (!cancelled) setUser(null)
      })
      .finally(() => {
        if (!cancelled) setChecking(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!user) return
    setLocationTried(false)
    listLocations()
      .then(setLocations)
      .catch((err) => setError(describeError(err)))
      .finally(() => setLocationTried(true))
  }, [user])

  // 新用户没有地点就无法建衣物；按 MVP 范围自动建一个「家」。
  // 只在首次读取完成且确实为空时执行一次，避免失败后无限重试。
  useEffect(() => {
    if (!user || !locationTried || locations.length > 0) return
    let cancelled = false
    createLocation({ name: '家' })
      .then((created) => {
        if (!cancelled) setLocations([created])
      })
      .catch((err) => {
        if (!cancelled) {
          setError(describeError(err))
        }
      })
    return () => {
      cancelled = true
    }
  }, [user, locationTried, locations.length])

  async function signOut() {
    try {
      await apiLogout()
    } catch {
      // 登出失败也要清前端状态，否则用户卡在页面里。
    }
    setUser(null)
    setLocations([])
    setTab('wardrobe')
  }

  if (checking) {
    return (
      <main className="centered">
        <p className="muted">正在检查登录状态…</p>
      </main>
    )
  }

  if (!user) {
    return <LoginPage onSignedIn={setUser} />
  }

  return (
    <div className="shell">
      <header className="app-header">
        <div>
          <strong>AI Wardrobe</strong>
          <span className="muted"> · {user.username}</span>
        </div>
        <button
          type="button"
          className="secondary"
          onClick={() => void signOut()}
        >
          退出登录
        </button>
      </header>

      <nav className="tabs" role="tablist">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={tab === item.key ? 'tab active' : 'tab'}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <main className="page">
        <ErrorBanner message={error} />

        {tab === 'wardrobe' ? (
          <WardrobePage
            refreshKey={refreshKey}
            onQuickAdd={() => setTab('capture')}
          />
        ) : null}

        {tab === 'capture' ? (
          <CapturePage
            locations={locations}
            onCreated={() => setRefreshKey((value) => value + 1)}
          />
        ) : null}

        {tab === 'avatar' && user ? (
          <div className="avatar-mode-bar">
            <div className="chip-row" role="tablist" aria-label="个人形象功能">
              <button
                type="button"
                role="tab"
                aria-selected={avatarMode === 'photos'}
                className={avatarMode === 'photos' ? 'chip active' : 'chip'}
                onClick={() => setAvatarMode('photos')}
              >
                创建我的个人形象 · 上传照片
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={avatarMode === 'params'}
                className={avatarMode === 'params' ? 'chip active' : 'chip'}
                onClick={() => setAvatarMode('params')}
              >
                参数化人体预览（本机）
              </button>
            </div>
          </div>
        ) : null}

        {tab === 'avatar' && user && avatarMode === 'photos' ? (
          <AvatarPhotoPage />
        ) : null}

        {tab === 'avatar' && user && avatarMode === 'params' ? (
          <>
            <p className="muted avatar-mode-hint">按身高、体重与三围生成近似人体，可旋转查看。</p>
            <Suspense fallback={<p className="muted">正在加载个人形象…</p>}>
              <ParamAvatarPage userId={user.id} />
            </Suspense>
          </>
        ) : null}

        {tab === 'tryon2d' ? <TryOn2DPage /> : null}

        {TRYON_ENABLED && tab === 'tryon' && user ? (
          <Suspense fallback={<p className="muted">正在加载试穿…</p>}>
            <TryOnPage userId={user.id} onOpenAvatar={() => setTab('avatar')} />
          </Suspense>
        ) : null}

        {tab === 'daily' ? (
          <DailyOutfitPage locations={locations} />
        ) : null}

        {tab === 'advisor' ? <ShoppingAdvisorPage /> : null}

        {tab === 'recommend' ? (
          locations.length === 0 ? (
            <p className="muted">还没有地点，正在创建默认地点…</p>
          ) : (
            <RecommendPage locations={locations} />
          )
        ) : null}
      </main>
    </div>
  )
}
