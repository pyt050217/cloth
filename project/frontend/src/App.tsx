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
import { CapturePage } from './pages/CapturePage'
import { DailyOutfitPage } from './pages/DailyOutfitPage'
import { LoginPage } from './pages/LoginPage'
import { RecommendPage } from './pages/RecommendPage'
const ParamAvatarPage = lazy(() =>
  import('./pages/ParamAvatarPage').then((module) => ({ default: module.ParamAvatarPage })),
)
const PresetAvatarPage = lazy(() =>
  import('./pages/AvatarPage').then((module) => ({ default: module.AvatarPage })),
)

// 3D 相关的 three / react-three 体积较大，只在打开试穿页时加载。
const VirtualTryOnPage = lazy(() =>
  import('./pages/VirtualTryOnPage').then((module) => ({
    default: module.VirtualTryOnPage,
  })),
)
import { ShoppingAdvisorPage } from './pages/ShoppingAdvisorPage'
import { WardrobePage } from './pages/WardrobePage'
import type { Location, User } from './types'

type Tab =
  | 'wardrobe'
  | 'capture'
  | 'recommend'
  | 'tryon'
  | 'avatar'
  | 'daily'
  | 'advisor'

const TABS: { key: Tab; label: string }[] = [
  { key: 'wardrobe', label: '衣橱' },
  { key: 'capture', label: '添加衣物' },
  { key: 'recommend', label: '今日推荐' },
  { key: 'tryon', label: '虚拟试穿' },
  { key: 'avatar', label: '我的形象' },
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
  // 我的形象：参数化人体（默认）或原有的预设造型展示。
  const [avatarMode, setAvatarMode] = useState<'param' | 'preset'>('param')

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

        {tab === 'tryon' ? (
          <Suspense fallback={<p className="muted">正在加载 3D 试穿…</p>}>
            <VirtualTryOnPage />
          </Suspense>
        ) : null}

        {tab === 'avatar' && user ? (
          <div className="avatar-mode-bar">
            <div className="chip-row" role="tablist" aria-label="形象模式">
              <button
                type="button"
                role="tab"
                aria-selected={avatarMode === 'param'}
                className={avatarMode === 'param' ? 'chip active' : 'chip'}
                onClick={() => setAvatarMode('param')}
              >
                我的参数形象
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={avatarMode === 'preset'}
                className={avatarMode === 'preset' ? 'chip active' : 'chip'}
                onClick={() => setAvatarMode('preset')}
              >
                预设造型展示
              </button>
            </div>
            <p className="muted">
              {avatarMode === 'param'
                ? '按身高、体重与三围生成近似人体，可旋转查看。'
                : '原有三套完整角色，仅作造型参考，不可拆件换装。'}
            </p>
          </div>
        ) : null}

        {tab === 'avatar' && user && avatarMode === 'param' ? (
          <Suspense fallback={<p className="muted">正在加载个人形象…</p>}>
            <ParamAvatarPage userId={user.id} onStartTryOn={() => setTab('tryon')} />
          </Suspense>
        ) : null}

        {tab === 'avatar' && user && avatarMode === 'preset' ? (
          <Suspense fallback={<p className="muted">正在加载预设造型…</p>}>
            <PresetAvatarPage userId={user.id} locations={locations} />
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
