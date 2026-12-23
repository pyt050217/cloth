const $ = (id) => document.getElementById(id)
const state = { avatar: null, version: null, garments: [], chosen: new Set(), records: [], savedLooks: [] }

async function loadGarments() {
  try {
    const d = await fetch('/api/garments').then(r => r.json())
    state.garments = d.garments || []
  } catch (e) { state.garments = [] }
  const catLabel = { top: '上衣', pants: '裤子', dress: '连衣裙', outerwear: '外套', skirt: '裙子' }
  if (!state.garments.length) { $('garmentGrid').innerHTML = '<div class="hint">未连接到本地研究服务（请启动 scripts/stage19_server.py）或无可用服装。</div>'; return }
  $('garmentHint').textContent = `共 ${state.garments.length} 件合法测试服装（多选组合）`
  $('garmentGrid').innerHTML = state.garments.map(g => `<div class="gcard" data-id="${g.id}"><img src="${g.url}" alt="${g.name}"/><div><b>${g.name}</b></div><div>${catLabel[g.category] || g.category}</div><div class="hint" style="font-size:10px">${g.id}</div></div>`).join('')
  document.querySelectorAll('.gcard').forEach(el => el.onclick = () => {
    const id = el.dataset.id
    if (state.chosen.has(id)) state.chosen.delete(id); else state.chosen.add(id)
    el.classList.toggle('sel', state.chosen.has(id)); renderChosen()
  })
}
function renderChosen() {
  const sel = state.garments.filter(g => state.chosen.has(g.id))
  $('chosenRefs').innerHTML = sel.length ? sel.map(g => `<div class="imgcard"><img src="${g.url}" style="max-height:150px"/><div>${g.name} · ${g.id}</div><div class="hint" style="font-size:10px">sha ${g.sha256.slice(0, 10)}…</div></div>`).join('') : '<div class="hint">尚未选择服装</div>'
}
function updateBinding() {
  const av = state.avatar
  const ver = av ? av.avatar_version : '—'
  $('bindingBadge').textContent = av ? `人物资产：${av.avatar_id} · v${ver}` : '人物资产：演示（未连接本地服务）'
  const cur = av ? av.current : null
  const personHash = cur ? (cur.realistic_standard_image_hash || (cur.standard_person_ref && cur.standard_person_ref.ref_hash) || '—') : '—'
  $('bindingTable').querySelector('tbody').innerHTML = `
    <tr><th>avatar_id</th><td>${av ? av.avatar_id : '—'}</td></tr>
    <tr><th>avatar_version</th><td>${ver}</td></tr>
    <tr><th>标准人物图哈希</th><td style="word-break:break-all;font-size:10px">${personHash}</td></tr>
    <tr><th>模型版本</th><td>nano-banana-2.1（mock，未调用）</td></tr>
    <tr><th>提示词版本</th><td>tryon-v1</td></tr>`
  $('personRefLabel').textContent = av ? `当前 avatar_version v${ver} 标准三维参考（同一个人物资产）` : '演示参考图（未保存资产）'
}
async function loadAvatar() {
  try {
    const avs = await fetch('/api/avatars').then(r => r.json()); const list = avs.avatars || []
    if (list.length) {
      const pick = list.find(a => a.avatar_id === localStorage.getItem('s19_avatar_id')) || list[list.length - 1]
      state.avatar = await fetch('/api/avatar/' + pick.avatar_id).then(r => r.json()); state.version = state.avatar.avatar_version
      localStorage.setItem('s19_avatar_id', state.avatar.avatar_id)
    }
  } catch (e) { /* static preview */ }
  updateBinding()
}
async function loadHistory() {
  try {
    const q = state.avatar ? `?avatar_id=${encodeURIComponent(state.avatar.avatar_id)}` : ''
    const d = await fetch('/api/tryons' + q).then(r => r.json())
    state.records = d.records || []
    if (state.avatar) state.records = state.records.filter(r => r.avatar_version === state.version)
  } catch (e) { state.records = [] }
  $('history').innerHTML = state.records.length ? state.records.map(r => `<div class="hcard"><div><span class="badge">v${r.avatar_version}</span> ${r.cache_hit ? '<span class="badge">缓存命中</span>' : ''}</div><div style="font-weight:600;margin:3px 0">${r.garment_combo}</div><div>视角 ${r.view} · ${r.model_version}</div><div class="hint">状态：${r.status === 'mock_ready' ? 'mock 已绑定（无付费图）' : r.status}</div><div class="hint" style="word-break:break-all;font-size:9px">key ${r.cache_key.slice(0, 16)}…</div></div>`).join('') : '<div class="hint">当前 avatar_version 暂无试穿记录</div>'
  const looks = JSON.parse(localStorage.getItem('s19_saved_looks') || '[]')
  $('savedLooks').innerHTML = looks.length ? looks.map(l => `<div>· ${l.name}：${l.combo}（v${l.version}）</div>`).join('') : '暂无保存搭配'
}
async function loadLegacy() {
  try {
    const d = await fetch('/api/legacy_tryons').then(r => r.json())
    $('legacyHistory').innerHTML = (d.items || []).map(x => `<div class="hcard"><img src="${x.image}"/><div>${x.label}</div><div class="hint">${x.avatar_version}（历史实验，非当前人物）</div></div>`).join('')
  } catch (e) { $('legacyHistory').innerHTML = '' }
}
async function generate() {
  if (!state.chosen.size) { $('genMsg').textContent = '请先选择至少一件服装。'; return }
  const payload = { avatar_id: state.avatar ? state.avatar.avatar_id : null, avatar_version: state.avatar ? state.avatar.avatar_version : null, garments: [...state.chosen], view: $('viewSel').value }
  if ($('chkStale').checked) payload.avatar_version = Math.max(0, (payload.avatar_version || 1) - 1)
  if ($('chkChain').checked) payload.person_input_was_previous_tryon = true
  if (!state.avatar) {
    // fallback local mock without server: show selected garments only + notice
    $('genMsg').textContent = '演示模式（未连接本地服务）：无法保存 mock 记录；请启动 scripts/stage19_server.py 进行版本/缓存绑定验证。'
    $('resultCard').innerHTML = '<div class="hint">演示模式：本轮 0 次付费调用，无新写实试穿图</div>'
    return
  }
  $('btnGenerate').disabled = true; $('genMsg').textContent = '生成状态：请求中（mock，无付费调用）…'; $('statusMsg').textContent = ''
  try {
    const r = await fetch('/api/tryon/request', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    const d = await r.json()
    if (d.error) { $('genMsg').innerHTML = `<span class="bad">已拒绝：</span>${d.error}`; $('resultCard').innerHTML = `<div class="hint bad">请求被拒绝：${d.error}</div>`; $('btnGenerate').disabled = false; return }
    const rec = d.record
    $('genMsg').innerHTML = `${d.cache_hit ? '<span class="badge ok">缓存命中（未重复创建）</span>' : '<span class="badge">新建 mock 记录</span>'} 状态：<b>${rec.status}</b>`
    $('resultMeta').innerHTML = `绑定：avatar_id=${rec.avatar_id} · avatar_version=${rec.avatar_version} · 人物参考哈希 ${rec.person_ref_hash.slice(0, 16)}… · 服装哈希 ${rec.garments.map(g => g.sha256.slice(0, 8)).join(', ')} · 视角 ${rec.view} · 模型 ${rec.model_version} · 提示词 ${rec.prompt_version}<br/><span class="warn">${d.consent_note || ''}</span>`
    $('consentNotes').textContent = d.consent_note || ''
    $('resultCard').innerHTML = `<div style="padding:14px;text-align:center"><div class="badge warn">mock 记录 · 未生成真实图片</div><div style="font-size:34px;margin:10px">🧥</div><div style="font-weight:600">${rec.garment_combo}</div><div class="hint">当前 avatar_version v${rec.avatar_version} · 缓存键 ${rec.cache_key.slice(0, 12)}…</div><div class="hint">真实试穿需肖像授权 + 付费批准（本轮 0 次调用 $0.00）</div></div>`
    loadHistory()
  } catch (e) { $('genMsg').textContent = '请求失败：' + e }
  $('btnGenerate').disabled = false
}
$('btnGenerate').onclick = generate
$('btnSaveLook').onclick = () => {
  if (!state.chosen.size) { $('statusMsg').textContent = '先选择服装组合。'; return }
  const arr = JSON.parse(localStorage.getItem('s19_saved_looks') || '[]')
  const name = '搭配 ' + (arr.length + 1)
  arr.push({ name, combo: [...state.chosen].join('+'), version: state.version || 'demo', ts: Date.now() })
  localStorage.setItem('s19_saved_looks', JSON.stringify(arr))
  $('statusMsg').textContent = '已保存搭配（仅本机研究页面存储）：' + name
  loadHistory()
}
; (async () => { await loadAvatar(); await loadGarments(); await loadHistory(); await loadLegacy() })()
