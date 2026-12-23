import * as THREE from './vendor/three.module.min.js'
import { OrbitControls } from './vendor/OrbitControls.js'

const stage = document.getElementById('stage')
const viewStatus = document.getElementById('viewStatus')
const overlay = document.getElementById('overlay')
const legend = document.getElementById('legend')

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
renderer.setSize(stage.clientWidth, stage.clientHeight)
stage.appendChild(renderer.domElement)
const scene = new THREE.Scene()
const camera = new THREE.PerspectiveCamera(32, stage.clientWidth / stage.clientHeight, 0.05, 50)
const controls = new OrbitControls(camera, renderer.domElement)
controls.enableDamping = true
controls.dampingFactor = 0.08
controls.minDistance = 1.2
controls.maxDistance = 6.0

// lights: soft studio
scene.add(new THREE.HemisphereLight(0xffffff, 0x303540, 1.6))
const d1 = new THREE.DirectionalLight(0xffffff, 2.2); d1.position.set(2, 3, 4); scene.add(d1)
const d2 = new THREE.DirectionalLight(0xaac4ff, 0.9); d2.position.set(-3, 1.5, -2); scene.add(d2)
const d3 = new THREE.DirectionalLight(0xffffff, 0.6); d3.position.set(0, 2, -4); scene.add(d3)

const matNew = new THREE.MeshStandardMaterial({ color: 0xc9d6e6, roughness: 0.72, metalness: 0.02, side: THREE.DoubleSide })
const matV9 = new THREE.MeshStandardMaterial({ color: 0xe0b08a, roughness: 0.78, metalness: 0.02, side: THREE.DoubleSide })
const grpNew = new THREE.Group(); const grpV9 = new THREE.Group()
scene.add(grpNew); scene.add(grpV9)

let state = { mode: 'new', targets: null, hasNew: false, hasV9: false }

function b64ToTyped(b64, Type) {
  const bin = atob(b64); const len = bin.length; const bytes = new Uint8Array(len)
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i)
  return new Type(bytes.buffer)
}

function buildMesh(vertsB64, facesB64, material, group) {
  while (group.children.length) { const c = group.children.pop(); c.geometry.dispose(); }
  const verts = b64ToTyped(vertsB64, Float32Array)
  const faces = b64ToTyped(facesB64, Int32Array)
  // our coordinates: x right/left, y back-front (negative = front), z up. three.js Y-up: map (x, z, -y)
  const n = verts.length / 3
  const pos = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) {
    pos[i * 3] = verts[i * 3]
    pos[i * 3 + 1] = verts[i * 3 + 2]
    pos[i * 3 + 2] = -verts[i * 3 + 1]
  }
  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  const idx = new Uint32Array(faces.length)
  for (let i = 0; i < idx.length; i++) idx[i] = faces[i]
  geo.setIndex(new THREE.BufferAttribute(idx, 1))
  geo.computeVertexNormals()
  geo.computeBoundingBox()
  const mesh = new THREE.Mesh(geo, material)
  group.add(mesh)
  const bb = geo.boundingBox
  group.userData.height = bb.max.y - bb.min.y
  group.userData.centerY = (bb.max.y + bb.min.y) / 2
  return group.userData
}

function applyMode() {
  const m = state.mode
  grpNew.visible = state.hasNew && (m === 'new' || m === 'compare')
  grpV9.visible = state.hasV9 && (m === 'v9' || m === 'compare')
  if (m === 'compare') {
    const H = grpNew.userData.height || 1.7
    const off = H * 0.36
    grpNew.position.x = -off / 2
    grpV9.position.x = off / 2
    grpV9.position.x += H * 0.0
    // move v9 to right of new
    grpV9.position.x = (grpNew.userData.height || H) * 0.34
    grpNew.position.x = -(grpV9.userData.height || H) * 0.34
    legend.textContent = '左（蓝灰）：新拟合模型  |  右（肤色）：v9 手工映射'
  } else if (m === 'new') {
    grpNew.position.x = 0; grpV9.position.x = 0
    legend.textContent = '新拟合模型（Method ' + (state.method || 'C') + '）'
  } else {
    grpNew.position.x = 0; grpV9.position.x = 0
    legend.textContent = 'v9 手工映射基线'
  }
}

function frameCamera() {
  const H = (grpNew.visible ? grpNew.userData.height : null) || (grpV9.visible ? grpV9.userData.height : null) || 1.7
  const cy = (grpNew.visible ? grpNew.userData.centerY : null) ?? 0.85
  const d = H * (state.mode === 'compare' ? 1.85 : 1.45)
  controls.target.set(0, cy, 0)
  camera.position.set(0, cy + H * 0.03, d)
  camera.updateProjectionMatrix(); controls.update()
}

function setView(v) {
  const H = (grpNew.visible ? grpNew.userData.height : null) || (grpV9.visible ? grpV9.userData.height : null) || 1.7
  const cy = (grpNew.visible ? grpNew.userData.centerY : null) ?? 0.85
  const d = H * (state.mode === 'compare' ? 1.9 : 1.5)
  const dirs = { front: [0, 0.04, 1], side: [1, 0.04, 0.02], back: [0, 0.04, -1], quarter: [0.72, 0.10, 0.72] }
  const [x, y, z] = dirs[v] || dirs.front
  const L = Math.hypot(x, y, z)
  controls.target.set(0, cy, 0)
  camera.position.set(x / L * d, cy + y / L * d, z / L * d)
  controls.update()
}

function renderLoop() {
  controls.update(); renderer.render(scene, camera); requestAnimationFrame(renderLoop)
}
function resize() {
  const w = stage.clientWidth, h = stage.clientHeight
  renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix()
}
window.addEventListener('resize', resize)

// ---- UI ----
const fields = ['height_cm', 'weight_kg', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
const fitTargetKeys = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
const labels = { height_cm: '身高', bust_cm: '胸围', waist_cm: '腰围', hip_cm: '臀围', shoulder_width_cm: '肩宽', thigh_cm: '大腿围', leg_length_cm: '腿长', torso_length_cm: '躯干长度', weight_kg: '体重' }
const TOL = { height_cm: 0.5, bust_cm: 1.5, waist_cm: 1.5, hip_cm: 1.5, shoulder_width_cm: 1.0, thigh_cm: 1.5, leg_length_cm: 1.5, torso_length_cm: 1.5 }
document.querySelectorAll('aside input').forEach(inp => {
  inp.addEventListener('input', () => { inp.classList.toggle('empty', inp.value.trim() === '') })
})

async function doFit() {
  const payload = { method: document.getElementById('method').value }
  for (const k of fields) {
    const el = document.getElementById(k); if (!el) continue
    const v = el.value.trim(); if (v !== '') payload[k] = parseFloat(v)
  }
  if (!payload.height_cm && !payload.bust_cm && !payload.waist_cm && !payload.hip_cm) {
    document.getElementById('fitMsg').textContent = '请至少填写身高或三围之一。'; return
  }
  const btn = document.getElementById('fitBtn'); btn.disabled = true
  document.getElementById('fitMsg').textContent = '正在优化（Anny 前向 + 自动微分，CPU ~10–20 秒）…'
  viewStatus.textContent = '拟合中…'
  try {
    const r = await fetch('/api/fit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    const data = await r.json()
    if (!r.ok || data.error) { document.getElementById('fitMsg').textContent = '错误：' + (data.error || r.status); viewStatus.textContent = '拟合失败'; btn.disabled = false; return }
    state.targets = data.targets; state.method = data.method
    buildMesh(data.mesh_b64, data.faces_b64, matNew, grpNew)
    state.hasNew = true
    if (data.baseline_mesh_b64) { buildMesh(data.baseline_mesh_b64, data.faces_b64, matV9, grpV9); state.hasV9 = true }
    if (state.mode === 'v9' && !state.hasV9) state.mode = 'new'
    applyMode(); setView('front')
    renderResults(data)
    document.getElementById('fitMsg').textContent = `完成：${data.fit.iterations} 次优化迭代，总耗时 ${data.total_elapsed_s}s（拟合 ${data.fit.elapsed_s}s）。`
    viewStatus.textContent = data.fit.all_pass ? '全部达标' : '部分指标未达标'
  } catch (e) {
    document.getElementById('fitMsg').textContent = '请求失败：' + e + '（如为静态预览，请按报告说明在本地启动研究服务后使用实时拟合）'; viewStatus.textContent = '请求失败'
  }
  btn.disabled = false
}

function renderResults(data) {
  const fit = data.fit; const base = data.baseline_v9
  const sum = document.getElementById('summary')
  const missing = data.estimated_fields.map(k => labels[k]).join('、') || '无'
  sum.innerHTML = `<span>方法 <b>${fit.method}</b></span><span>优化状态 <b>${fit.all_pass ? '全部达标' : '部分未达标'}</b></span><span>迭代 <b>${fit.iterations}</b></span><span>拟合耗时 <b>${fit.elapsed_s}s</b></span><span>总耗时 <b>${data.total_elapsed_s}s</b></span><span>缺失估计字段 <b>${missing}</b></span><span>网格 <b>${fit.geometry.watertight ? '水密' : '非水密'} / 退化面 ${fit.geometry.degenerate_faces}</b></span>`
  const tbody = document.querySelector('#dimTable tbody'); tbody.innerHTML = ''
  for (const k of fitTargetKeys) {
    const isProvided = data.provided_fields.includes(k)
    const target = data.targets[k]
    const actual = fit.exact_measurements_cm[k]
    let err = fit.errors_cm[k]; let pass = fit.passed[k]
    if (!isProvided) { err = (actual != null && target != null) ? actual - target : null }
    const bv = base ? base.exact_measurements_cm[k] : null
    const be = (base && isProvided && bv != null) ? (bv - target) : null
    const cls = (e) => e == null ? '' : (Math.abs(e) <= TOL[k] ? 'ok' : 'bad')
    const fmt = (x) => x == null ? '—' : Number(x).toFixed(2)
    tbody.innerHTML += `<tr><td>${labels[k]}${isProvided ? '' : ' <span class="muted">(估计)</span>'}</td><td>${isProvided ? fmt(target) + ' <span class="ok">用户</span>' : '—'}</td><td>${fmt(actual)}</td><td class="${cls(err)}">${err == null ? '—' : (err > 0 ? '+' : '') + err.toFixed(2)}</td><td>${pass ? '<span class="ok">是</span>' : '<span class="bad">否</span>'}</td><td>${fmt(bv)}</td><td class="${cls(be)}">${be == null ? '—' : (be > 0 ? '+' : '') + be.toFixed(2)}</td></tr>`
  }
  // extra fields row
  const extra = ['bust_depth_cm', 'waist_depth_cm', 'hip_depth_cm']
  tbody.innerHTML += `<tr><td colspan="7" style="color:var(--muted);padding-top:6px">未作为目标的补充实测（深度）</td></tr>` + extra.map(k => `<tr><td>${k}</td><td>—</td><td>${fit.all_fields_cm[k] == null ? '—' : fit.all_fields_cm[k].toFixed(2)}</td><td></td><td></td><td>—</td><td></td></tr>`).join('')
  const p = fit.final_params
  document.getElementById('subInfo').textContent = `最终 Anny 参数（phenotypes）：` + Object.entries(p.phenotypes).filter(([k]) => ['gender', 'age', 'muscle', 'weight', 'height', 'proportions', 'asian', 'caucasian'].includes(k)).map(([k, v]) => `${k}=${v}`).join(', ') + `；local changes：` + Object.entries(p.local_changes).map(([k, v]) => `${k}=${v}`).join(', ') + `。${data.weight_note}。${data.boundary}`
  if (base) document.getElementById('subInfo').textContent += ` v9 基线选中预设：${base.chosen_preset}（耗时 ${base.elapsed_s}s，${base.all_pass ? '达标' : '未全部达标'}）。`
}

document.getElementById('fitBtn').addEventListener('click', doFit)
document.getElementById('sampleBtn').addEventListener('click', async () => {
  try {
    let r = await fetch('/api/sample'); if (!r.ok) r = await fetch('./data/sample_fit.json')
    const d = await r.json()
    for (const k of fields) { const el = document.getElementById(k); if (el) { el.value = d.params[k] ?? ''; el.classList.toggle('empty', el.value === '') } }
    document.getElementById('method').value = d.method || 'C'
    document.getElementById('fitMsg').textContent = '已载入示例，点击“拟合生成 3D 人体”。'
  } catch (e) { document.getElementById('fitMsg').textContent = '示例载入失败：' + e }
})
document.querySelectorAll('.toolbar [data-view]').forEach(b => b.addEventListener('click', () => setView(b.dataset.view)))
document.querySelectorAll('.toolbar [data-mode]').forEach(b => b.addEventListener('click', () => {
  const mode = b.dataset.mode
  if (mode === 'v9' && !state.hasV9) { document.getElementById('fitMsg').textContent = '请先拟合一次以生成 v9 基线对照。'; return }
  state.mode = mode
  document.querySelectorAll('.toolbar [data-mode]').forEach(x => x.classList.toggle('active', x === b))
  applyMode(); frameCamera()
}))
document.getElementById('resetBtn').addEventListener('click', () => { frameCamera() })
// auto load sample fit (sample_fit.json) if available, so page shows a result on open
async function loadInitial() {
  try {
    let r = await fetch('/api/sample')
    if (!r.ok) r = await fetch('./data/sample_fit.json')
    if (!r.ok) return
    const data = await r.json()
    if (data && data.fit) {
      state.targets = data.targets; state.method = data.method
      buildMesh(data.mesh_b64, data.faces_b64, matNew, grpNew); state.hasNew = true
      if (data.baseline_mesh_b64) { buildMesh(data.baseline_mesh_b64, data.faces_b64, matV9, grpV9); state.hasV9 = true }
      applyMode(); setView('front'); renderResults(data)
      document.getElementById('fitMsg').textContent = '已载入预计算示例（真实拟合网格）；可修改参数后点击“拟合生成 3D 人体”重新拟合。'
      viewStatus.textContent = data.fit.all_pass ? '示例：全部达标' : '示例：部分未达标'
    }
  } catch (e) { /* no sample yet */ }
}
async function loadFromQuery() {
  const q = new URLSearchParams(location.search)
  const caseId = q.get('case')
  if (!caseId) return false
  try {
    const parts = caseId.split(':'); const cid = parts[0]; const meth = parts[1] || 'C'
    const r = await fetch(`/api/mesh/${encodeURIComponent(cid)}/${encodeURIComponent(meth)}`)
    const data = await r.json()
    if (!r.ok || data.error) return false
    buildMesh(data.mesh_b64, data.faces_b64, matNew, grpNew); state.hasNew = true
    if (parts[2] === 'compare') {
      const r2 = await fetch(`/api/mesh/${encodeURIComponent(cid)}/A`)
      const d2 = await r2.json()
      if (r2.ok && !d2.error) { buildMesh(d2.mesh_b64, d2.faces_b64, matV9, grpV9); state.hasV9 = true; state.mode = 'compare'; document.querySelectorAll('.toolbar [data-mode]').forEach(x => x.classList.toggle('active', x.dataset.mode === 'compare')) }
    }
    applyMode(); setView('front')
    document.getElementById('fitMsg').textContent = `已载入矩阵案例 ${cid}（Method ${meth}）的真实拟合网格；可修改参数重新拟合。`
    viewStatus.textContent = `案例 ${cid}`
    return true
  } catch (e) { return false }
}
;(async () => { const ok = await loadFromQuery(); if (!ok) await loadInitial(); frameCamera() })()
renderLoop()
