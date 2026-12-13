import { useCallback, useEffect, useState } from 'react'
import {
  describeError,
  fetchShoppingSuggestions,
  listGarments,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import { SuggestionThumb } from '../components/SuggestionThumb'
import type { Garment, ShoppingSuggestion } from '../types'

/** 建议类别 → 现有衣物类别（裤子/裙子都对应 bottom）。 */
function matchesGarment(
  suggestion: ShoppingSuggestion,
  garment: Garment,
): boolean {
  if (suggestion.category === 'top') return garment.category === 'top'
  if (suggestion.category === 'shoes') return garment.category === 'shoes'
  if (suggestion.category === 'dress') return garment.category === 'dress'
  if (suggestion.category === 'trousers' || suggestion.category === 'skirt') {
    if (garment.category !== 'bottom') return false
    const isSkirt = /裙/.test(`${garment.name} ${garment.style_tags.join(' ')}`)
    return suggestion.category === 'skirt' ? isSkirt : !isSkirt
  }
  return false
}

export function ShoppingAdvisorPage() {
  const [result, setResult] = useState<Awaited<
    ReturnType<typeof fetchShoppingSuggestions>
  > | null>(null)
  const [garments, setGarments] = useState<Garment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [dismissed, setDismissed] = useState<Set<string>>(new Set())
  const [expanded, setExpanded] = useState<string | null>(null)

  const loadGarments = useCallback(async () => {
    try {
      setGarments(await listGarments())
    } catch {
      // 仅用于“查看已有衣物”，失败不影响建议本身。
    }
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    setDismissed(new Set())
    setExpanded(null)
    try {
      setResult(await fetchShoppingSuggestions())
    } catch (err) {
      setError(describeError(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
    void loadGarments()
  }, [load, loadGarments])

  function keyOf(suggestion: ShoppingSuggestion): string {
    return `${suggestion.category}:${suggestion.name}`
  }

  const visible =
    result?.suggestions.filter((s) => !dismissed.has(keyOf(s))) ?? []
  const priority = visible.filter((s) => s.priority === '优先补充')
  const consider = visible.filter((s) => s.priority === '值得考虑')

  function card(suggestion: ShoppingSuggestion) {
    const key = keyOf(suggestion)
    const owned = garments.filter((g) => matchesGarment(suggestion, g))
    return (
      <li key={key} className="card suggestion-card">
        <div className="suggestion-head">
          <SuggestionThumb
            category={suggestion.category}
            color={suggestion.color}
            name={suggestion.name}
          />
          <div className="suggestion-headline">
            <div className="row-between">
              <h3>{suggestion.name}</h3>
              <span
                className={
                  suggestion.priority === '优先补充'
                    ? 'badge badge-warn'
                    : 'badge badge-ok'
                }
              >
                {suggestion.priority}
              </span>
            </div>
            <div className="chip-row">
              <span className="badge badge-soft">{suggestion.category_label}</span>
              <span className="badge badge-soft">{suggestion.color}</span>
              <span className="badge badge-soft">保暖 {suggestion.warmth_level}/5</span>
              <span className="badge badge-soft">{suggestion.fit}版型</span>
            </div>
          </div>
        </div>
        <p className="reason">{suggestion.reason}</p>
        <p className="muted">衣橱缺口：{suggestion.gap}</p>
        <div className="row-actions">
          <button
            type="button"
            className="secondary"
            onClick={() =>
              setExpanded(expanded === key ? null : key)
            }
          >
            {expanded === key ? '收起已有衣物' : `查看已有${suggestion.category_label}`}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() =>
              setDismissed((current) => new Set(current).add(key))
            }
          >
            不喜欢
          </button>
        </div>
        {expanded === key ? (
          owned.length === 0 ? (
            <p className="muted">该类别的衣橱里还没有衣物。</p>
          ) : (
            <ul className="look-items">
              {owned.map((g) => (
                <li key={g.id} className="look-item">
                  <span>
                    {g.name}
                    {g.color ? <span className="muted"> · {g.color}</span> : null}
                    {g.warmth_level ? (
                      <span className="muted"> · 保暖 {g.warmth_level}</span>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          )
        ) : null}
      </li>
    )
  }

  return (
    <section className="stack">
      <div className="row-between">
        <h2>购衣推荐</h2>
        <button
          type="button"
          className="primary"
          onClick={() => void load()}
          disabled={loading}
        >
          {loading ? '生成中…' : '重新生成建议'}
        </button>
      </div>

      <p className="muted">
        图形是按类别与颜色生成的示意，不是真实商品照片；不涉及品牌或商品链接。
      </p>

      <ErrorBanner message={error} onRetry={() => void load()} />

      {loading ? <Loading label="正在分析衣橱并生成建议…" /> : null}

      {!loading && result ? (
        <>
          {result.note ? <p className="notice">{result.note}</p> : null}
          {result.suggestions.length === 0 ? (
            <Empty>暂时没有购衣建议。补充衣橱后再来试试。</Empty>
          ) : visible.length === 0 ? (
            <Empty>你已经忽略全部建议，点「重新生成建议」再看看。</Empty>
          ) : (
            <>
              {priority.length > 0 ? (
                <>
                  <h3>优先补充</h3>
                  <ul className="suggestion-list">{priority.map(card)}</ul>
                </>
              ) : null}
              {consider.length > 0 ? (
                <>
                  <h3>值得考虑</h3>
                  <ul className="suggestion-list">{consider.map(card)}</ul>
                </>
              ) : null}
            </>
          )}
        </>
      ) : null}
    </section>
  )
}
