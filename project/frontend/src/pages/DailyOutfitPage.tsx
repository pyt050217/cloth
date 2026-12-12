import { useCallback, useEffect, useState } from 'react'
import {
  confirmWear,
  createPlan,
  deletePlan,
  describeError,
  garmentSummary,
  listGarments,
  listPlans,
  listWearEvents,
  revokeWear,
  updatePlan,
} from '../api/client'
import { Empty, ErrorBanner, Loading } from '../components/Feedback'
import {
  ACTIVITY_TAGS,
  CATEGORY_LABELS,
  type Category,
  type Garment,
  type GarmentStat,
  type Location,
  type Plan,
  type WearEvent,
} from '../types'

function today(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset()
  const local = new Date(now.getTime() - offset * 60000)
  return local.toISOString().slice(0, 10)
}

interface EditorState {
  garmentIds: string[]
  activity: string
}

export function DailyOutfitPage({ locations }: { locations: Location[] }) {
  const [day, setDay] = useState(today())
  const [plans, setPlans] = useState<Plan[]>([])
  const [events, setEvents] = useState<WearEvent[]>([])
  const [garments, setGarments] = useState<Garment[]>([])
  const [summary, setSummary] = useState<GarmentStat[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const [editing, setEditing] = useState<Plan | 'new' | null>(null)
  const [editor, setEditor] = useState<EditorState>({
    garmentIds: [],
    activity: ACTIVITY_TAGS[0],
  })
  const [editorError, setEditorError] = useState<string | null>(null)

  const home = locations.find((item) => item.is_current) ?? locations[0]

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [dayPlans, dayEvents, own, stats] = await Promise.all([
        listPlans(day),
        listWearEvents(day),
        listGarments(),
        garmentSummary(),
      ])
      setPlans(dayPlans)
      setEvents(dayEvents)
      setGarments(own)
      setSummary(stats.items)
    } catch (err) {
      setError(describeError(err))
    } finally {
      setLoading(false)
    }
  }, [day])

  useEffect(() => {
    void load()
  }, [load])

  const byId = new Map(garments.map((g) => [g.id, g]))
  const confirmedCount = events.filter((e) => e.status === 'confirmed').length

  function openNew() {
    setEditing('new')
    setEditor({ garmentIds: [], activity: ACTIVITY_TAGS[0] })
    setEditorError(null)
  }

  function openEdit(plan: Plan) {
    setEditing(plan)
    setEditor({
      garmentIds: plan.items.map((i) => i.garment_id),
      activity: plan.activity_tag,
    })
    setEditorError(null)
  }

  function toggleGarment(id: string) {
    setEditor((current) => ({
      ...current,
      garmentIds: current.garmentIds.includes(id)
        ? current.garmentIds.filter((g) => g !== id)
        : [...current.garmentIds, id],
    }))
  }

  async function saveEditor() {
    if (!home) {
      setEditorError('还没有地点，无法保存穿搭')
      return
    }
    if (editor.garmentIds.length === 0) {
      setEditorError('至少选择一件衣物')
      return
    }
    setBusy('save')
    setEditorError(null)
    try {
      if (editing === 'new') {
        await createPlan({
          date: day,
          location_id: home.id,
          activity_tag: editor.activity,
          garment_ids: editor.garmentIds,
        })
      } else if (editing) {
        await updatePlan(editing.id, {
          garment_ids: editor.garmentIds,
          activity_tag: editor.activity,
        })
      }
      setEditing(null)
      await load()
    } catch (err) {
      // 失败保留编辑内容，只在编辑器里显示错误。
      setEditorError(describeError(err))
    } finally {
      setBusy(null)
    }
  }

  async function removePlan(plan: Plan) {
    setBusy(`delete-${plan.id}`)
    setError(null)
    try {
      await deletePlan(plan.id)
      await load()
    } catch (err) {
      setError(describeError(err))
    } finally {
      setBusy(null)
    }
  }

  async function confirmPlan(plan: Plan) {
    setBusy(`confirm-${plan.id}`)
    setError(null)
    try {
      await confirmWear({
        date: day,
        garment_ids: plan.items.map((i) => i.garment_id),
        idempotency_key: `plan:${plan.id}`,
        activity_tag: plan.activity_tag,
      })
      await load()
    } catch (err) {
      setError(describeError(err))
    } finally {
      setBusy(null)
    }
  }

  async function revokeEvent(event: WearEvent) {
    setBusy(`revoke-${event.id}`)
    setError(null)
    try {
      await revokeWear(event.id)
      await load()
    } catch (err) {
      setError(describeError(err))
    } finally {
      setBusy(null)
    }
  }

  // 找到某套计划对应的实际穿着事件（若已确认）。
  function eventForPlan(plan: Plan): WearEvent | undefined {
    const key = `plan:${plan.id}`
    return events.find((e) => e.idempotency_key === key && e.status === 'confirmed')
  }

  if (loading) return <Loading label="正在读取今日穿搭…" />

  return (
    <section className="stack">
      <div className="row-between">
        <h2>每日穿搭</h2>
        <label className="field inline">
          <span>日期</span>
          <input
            type="date"
            value={day}
            onChange={(event) => setDay(event.target.value)}
          />
        </label>
      </div>

      <ErrorBanner message={error} onRetry={() => void load()} />

      <p className="muted">
        计划穿着与已经穿着是两件事：保存计划不会增加穿着次数，只有点「确认已穿着」才会。
        今天已确认 {confirmedCount}/3 套。
      </p>

      <div className="row-actions">
        <button
          type="button"
          className="primary"
          onClick={openNew}
          disabled={plans.length >= 3}
        >
          添加穿搭计划（{plans.length}/3）
        </button>
      </div>

      {plans.length === 0 ? (
        <Empty>这一天还没有穿搭计划。添加一套，或从今日推荐里选一套保存。</Empty>
      ) : (
        <ul className="plan-list">
          {plans.map((plan) => {
            const event = eventForPlan(plan)
            return (
              <li key={plan.id} className="card plan-card">
                <div className="row-between">
                  <h3>
                    方案 {plan.slot}
                    <span className="muted"> · {plan.activity_tag}</span>
                  </h3>
                  <span
                    className={
                      event ? 'badge badge-ok' : 'badge badge-pending'
                    }
                  >
                    {event ? '已确认穿着' : '仅计划'}
                  </span>
                </div>
                <ul className="look-items">
                  {plan.items.map((item) => (
                    <li key={item.garment_id} className="look-item">
                      <span className="look-category">
                        {CATEGORY_LABELS[item.category as Category] ?? item.category}
                      </span>
                      <span>{byId.get(item.garment_id)?.name ?? '（衣物已删除）'}</span>
                    </li>
                  ))}
                </ul>
                <div className="row-actions">
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => openEdit(plan)}
                    disabled={busy !== null}
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => void removePlan(plan)}
                    disabled={busy !== null}
                  >
                    {busy === `delete-${plan.id}` ? '删除中…' : '删除计划'}
                  </button>
                  {event ? (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => void revokeEvent(event)}
                      disabled={busy !== null}
                    >
                      {busy === `revoke-${event.id}` ? '撤销中…' : '撤销穿着'}
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="primary"
                      onClick={() => void confirmPlan(plan)}
                      disabled={busy !== null}
                    >
                      {busy === `confirm-${plan.id}` ? '确认中…' : '确认已穿着'}
                    </button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {/* 直接确认的穿着（非来自计划） */}
      {events.some((e) => !e.idempotency_key.startsWith('plan:')) ? (
        <div className="card stack">
          <h3>其他已确认穿着</h3>
          {events
            .filter(
              (e) => e.status === 'confirmed' && !e.idempotency_key.startsWith('plan:'),
            )
            .map((event) => (
              <div key={event.id} className="row-between">
                <span>
                  {event.items
                    .map((i) => byId.get(i.garment_id)?.name ?? '（已删除）')
                    .join('、')}
                </span>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void revokeEvent(event)}
                  disabled={busy !== null}
                >
                  撤销
                </button>
              </div>
            ))}
        </div>
      ) : null}

      <div className="card stack">
        <h3>衣物统计</h3>
        <p className="muted">
          穿着次数按自然日去重；未填价格或从未穿着时 CPW 显示原因而非 0。
        </p>
        {summary.length === 0 ? (
          <Empty>衣橱还没有衣物。</Empty>
        ) : (
          <table className="stats-table">
            <thead>
              <tr>
                <th>衣物</th>
                <th>价格</th>
                <th>穿着天数</th>
                <th>CPW</th>
                <th>最后穿着</th>
              </tr>
            </thead>
            <tbody>
              {summary.map((item) => (
                <tr key={item.garment_id}>
                  <td>{item.name}</td>
                  <td>
                    {item.price_cents === null
                      ? '待填写价格'
                      : `¥${(item.price_cents / 100).toFixed(2)}`}
                  </td>
                  <td>{item.wear_days}</td>
                  <td>
                    {item.cpw !== null
                      ? `¥${item.cpw}`
                      : item.cpw_reason === 'no_price'
                        ? '待填写价格'
                        : '尚未穿着'}
                  </td>
                  <td>{item.last_worn ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted">
          已填价格的衣物购买总额：
          ¥
          {(
            summary.reduce((sum, item) => sum + (item.price_cents ?? 0), 0) / 100
          ).toFixed(2)}
          （这是总额，不是平均 CPW）
        </p>
      </div>

      {editing ? (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card wide">
            <h3>{editing === 'new' ? '新增穿搭计划' : '编辑穿搭计划'}</h3>
            <label className="field">
              <span>活动场景</span>
              <select
                value={editor.activity}
                onChange={(event) =>
                  setEditor({ ...editor, activity: event.target.value })
                }
              >
                {ACTIVITY_TAGS.map((tag) => (
                  <option key={tag} value={tag}>
                    {tag}
                  </option>
                ))}
              </select>
            </label>
            <p className="muted">
              勾选衣物组合一套（鞋子可选）。已选 {editor.garmentIds.length} 件。
            </p>
            <div className="garment-picker">
              {garments.length === 0 ? (
                <Empty>衣橱还没有衣物。</Empty>
              ) : (
                garments.map((garment) => (
                  <label
                    key={garment.id}
                    className={
                      editor.garmentIds.includes(garment.id)
                        ? 'picker-item selected'
                        : 'picker-item'
                    }
                  >
                    <input
                      type="checkbox"
                      checked={editor.garmentIds.includes(garment.id)}
                      onChange={() => toggleGarment(garment.id)}
                    />
                    <span>
                      {garment.name}
                      <span className="muted">
                        {' '}
                        · {CATEGORY_LABELS[garment.category as Category] ?? garment.category}
                      </span>
                    </span>
                  </label>
                ))
              )}
            </div>
            {editorError ? <p className="error-text">{editorError}</p> : null}
            <div className="row-actions">
              <button
                type="button"
                className="secondary"
                onClick={() => setEditing(null)}
                disabled={busy !== null}
              >
                取消
              </button>
              <button
                type="button"
                className="primary"
                onClick={() => void saveEditor()}
                disabled={busy !== null}
              >
                {busy === 'save' ? '保存中…' : '保存计划'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  )
}
