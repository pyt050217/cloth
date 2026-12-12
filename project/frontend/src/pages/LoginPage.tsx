import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  ApiError,
  describeError,
  login as apiLogin,
  register as apiRegister,
} from '../api/client'
import type { User } from '../types'

/** 登录 / 注册页：同一个表单，按 mode 切换。 */
export function LoginPage({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    // 后端要求 username 3–64 字符、password 8–256 字符；这里先给可读提示。
    if (username.trim().length < 3) {
      setError('用户名至少 3 个字符')
      return
    }
    if (password.length < 8) {
      setError('密码至少 8 个字符')
      return
    }
    setBusy(true)
    try {
      const user =
        mode === 'register'
          ? await apiRegister(username.trim(), password)
          : await apiLogin(username.trim(), password)
      onSignedIn(user)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'username_taken') {
        setError('该用户名已被占用，请换一个')
      } else if (err instanceof ApiError && err.status === 401) {
        setError('用户名或密码错误')
      } else {
        setError(describeError(err))
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="centered">
      <div className="card auth-card">
        <h1>AI Wardrobe</h1>
        <p className="tagline">根据天气与活动，从你的衣橱推荐当日穿搭。</p>

        <div className="tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={mode === 'login' ? 'tab active' : 'tab'}
            onClick={() => {
              setMode('login')
              setError(null)
            }}
          >
            登录
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={mode === 'register' ? 'tab active' : 'tab'}
            onClick={() => {
              setMode('register')
              setError(null)
            }}
          >
            注册
          </button>
        </div>

        <form onSubmit={submit} className="stack">
          <label className="field">
            <span>用户名</span>
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label className="field">
            <span>密码</span>
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete={
                mode === 'register' ? 'new-password' : 'current-password'
              }
              required
            />
          </label>

          {error ? (
            <div className="error-banner" role="alert">
              {error}
            </div>
          ) : null}

          <button type="submit" className="primary" disabled={busy}>
            {busy ? '请稍候…' : mode === 'register' ? '注册并登录' : '登录'}
          </button>
        </form>
      </div>
    </main>
  )
}
