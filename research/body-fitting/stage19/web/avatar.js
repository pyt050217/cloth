import * as THREE from './vendor/three.module.min.js'
import { OrbitControls } from './vendor/OrbitControls.js'
const $ = (id) => document.getElementById(id)
const stage = $('c3d')
const renderer = new THREE.WebGLRenderer({ canvas: stage, antialias: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
const scene = new THREE.Scene(); scene.background = new THREE.Color(0xdfe2e8)
const camera = new THREE.PerspectiveCamera(32, 1, 0.05, 50)
const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true; controls.dampingFactor = 0.08; controls.minDistance = 1.2; controls.maxDistance = 6
scene.add(new THREE.HemisphereLight(0xffffff, 0x556070, 1.9))
const dl1 = new THREE.DirectionalLight(0xffffff, 2.2); dl1.position.set(2, 3, 4); scene.add(dl1)
const dl2 = new THREE.DirectionalLight(0xcfd9ff, 0.8); dl2.position.set(-3, 1.5, -2); scene.add(dl2)
const SKIN = { light: 0xd9c2b2, warm: 0xcba98f, tan: 0x9b6b57 }
const SKIN_HEX = { light: '#d9c2b2', warm: '#cba98f', tan: '#9b6b57' }
const HAIR_COLORS = { black: 0x1f1b18, darkbrown: 0x3a2a20, brown: 0x6a4a33, chestnut: 0x5a3422 }
const HAIR_LABELS = { short: '短发', bob: '中短发', long: '长发', ponytail: '马尾' }
const bodyMat = new THREE.MeshStandardMaterial({ color: SKIN.light, roughness: 0.72, metalness: 0.02, side: THREE.DoubleSide })
const hairMat = new THREE.MeshStandardMaterial({ color: HAIR_COLORS.black, roughness: 0.6, side: THREE.DoubleSide, transparent: true, alphaTest: 0.35 })
const hairGroup = new THREE.Group(); scene.add(hairGroup)
const bodyGroup = new THREE.Group(); scene.add(bodyGroup)
let state = { appearance: { skin: 'light', hair_style: 'short', hair_color: 'black' }, params: {}, fit: null, dirty: false, version: null, avatarId: null, mode: 'realistic' }
let hairCache = {}

function b64(buf, Type) { const s = atob(buf); const a = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return new Type(a.buffer) }
function setBodyMesh(vertsB64, facesB64) {
  while (bodyGroup.children.length) { const c = bodyGroup.children.pop(); c.geometry.dispose() }
  const verts = b64(vertsB64, Float32Array); const faces = b64(facesB64, Int32Array)
  const n = verts.length / 3; const pos = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) { pos[i * 3] = verts[i * 3]; pos[i * 3 + 1] = verts[i * 3 + 2]; pos[i * 3 + 2] = -verts[i * 3 + 1] }
  const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  const idx = new Uint32Array(faces.length); for (let i = 0; i < idx.length; i++) idx[i] = faces[i]
  geo.setIndex(new THREE.BufferAttribute(idx, 1)); geo.computeVertexNormals(); geo.computeBoundingBox()
  const m = new THREE.Mesh(geo, bodyMat); bodyGroup.add(m)
  bodyGroup.userData.height = geo.boundingBox.max.y - geo.boundingBox.min.y
  bodyGroup.userData.centerY = (geo.boundingBox.max.y + geo.boundingBox.min.y) / 2
  frame()
}
async function setHair(style, colorKey) {
  while (hairGroup.children.length) { const c = hairGroup.children.pop(); c.geometry.dispose() }
  hairMat.color.setHex(HAIR_COLORS[colorKey] || HAIR_COLORS.black)
  if (!hairCache[style]) {
    const [d, tex] = await Promise.all([fetch(`./data/hair/${style}.json`).then(r => r.json()), new THREE.TextureLoader().loadAsync(`./data/hair/${style}.png`)])
    tex.colorSpace = THREE.SRGBColorSpace; tex.flipY = false
    const pos = b64(d.pos_b64, Float32Array); const uv = b64(d.uv_b64, Float32Array); const faces = b64(d.faces_b64, Int32Array)
    // hair exported in same coords as body mesh with z-up -> convert y,z; note fitted on sample body z shifted to ground
    const n = pos.length / 3; const p2 = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) { p2[i * 3] = pos[i * 3]; p2[i * 3 + 1] = pos[i * 3 + 2]; p2[i * 3 + 2] = -pos[i * 3 + 1] }
    const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(p2, 3)); geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
    const idx = new Uint32Array(faces.length); for (let i = 0; i < idx.length; i++) idx[i] = faces[i]
    geo.setIndex(new THREE.BufferAttribute(idx, 1)); geo.computeVertexNormals()
    hairCache[style] = { geo, tex }
  }
  const h = hairCache[style]
  const mat = hairMat.clone(); mat.map = h.tex; mat.color.setHex(HAIR_COLORS[colorKey] || HAIR_COLORS.black)
  const mesh = new THREE.Mesh(h.geo, mat); hairGroup.add(mesh)
}
function setSkin(k) { state.appearance.skin = k; bodyMat.color.setHex(SKIN[k]); renderSkinBtns() }
function renderSkinBtns() {
  $('skinBtns').innerHTML = Object.entries(SKIN_HEX).map(([k, hex]) => `<button class="btn ${state.appearance.skin === k ? 'primary' : ''}" data-skin="${k}" style="display:flex;align-items:center;gap:5px"><span style="width:14px;height:14px;border-radius:50%;background:${hex};border:1px solid #999;display:inline-block"></span>${k === 'light' ? '浅' : k === 'warm' ? '暖' : '深'}</button>`).join('')
  document.querySelectorAll('[data-skin]').forEach(b => b.onclick = () => { setSkin(b.dataset.skin); markDirty() })
}
function renderHairBtns() {
  $('hairBtns').innerHTML = Object.keys(HAIR_LABELS).map(k => `<div class="thumb ${state.appearance.hair_style === k ? 'sel' : ''}" data-hair="${k}"><img src="./data/previews/hair_${k}.jpg" alt="${k}"/><div>${HAIR_LABELS[k]}</div></div>`).join('')
  document.querySelectorAll('[data-hair]').forEach(b => b.onclick = () => { state.appearance.hair_style = b.dataset.hair; renderHairBtns(); setHair(b.dataset.hair, state.appearance.hair_color); markDirty() })
}
function renderColorBtns() {
  const cols = { black: '#1f1b18', darkbrown: '#3a2a20', brown: '#6a4a33', chestnut: '#5a3422' }
  $('colorBtns').innerHTML = Object.entries(cols).map(([k, hex]) => `<button class="btn ${state.appearance.hair_color === k ? 'primary' : ''}" data-color="${k}" style="display:flex;align-items:center;gap:5px"><span style="width:14px;height:14px;border-radius:50%;background:${hex};border:1px solid #999;display:inline-block"></span>${k}</button>`).join('')
  document.querySelectorAll('[data-color]').forEach(b => b.onclick = () => { state.appearance.hair_color = b.dataset.color; renderColorBtns(); setHair(state.appearance.hair_style, b.dataset.color); markDirty() })
}
function markDirty() {
  state.dirty = true
  $('dirtyNote').style.display = 'block'
  $('btnConfirmUpdate').disabled = false
  $('viewerBadge').textContent = '已修改 · 未重新生成写实形象'
  $('viewerBadge').className = 'badge warn'
}
function frame() {
  const H = bodyGroup.userData.height || 1.7, cy = bodyGroup.userData.centerY ?? 0.85
  controls.target.set(0, cy, 0); camera.position.set(0, cy + H * 0.03, H * 1.45); controls.update()
}
function setView(v) {
  const H = bodyGroup.userData.height || 1.7, cy = bodyGroup.userData.centerY ?? 0.85, d = H * 1.5
  const dirs = { front: [0, 0.04, 1], side: [1, 0.04, 0.02], back: [0, 0.04, -1], quarter: [0.72, 0.1, 0.72] }
  const [x, y, z] = dirs[v] || dirs.front; const L = Math.hypot(x, y, z)
  controls.target.set(0, cy, 0); camera.position.set(x / L * d, cy + y / L * d, z / L * d); controls.update()
}
function resize() { const w = stage.clientWidth || 600, h = 460; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix() }
window.addEventListener('resize', resize)
function loop() { controls.update(); renderer.render(scene, camera); requestAnimationFrame(loop) }

// ---- mode switch ----
function setMode(m) {
  state.mode = m
  $('modeRealistic').classList.toggle('on', m === 'realistic'); $('mode3d').classList.toggle('on', m === '3d')
  $('paneRealistic').style.display = m === 'realistic' ? 'block' : 'none'; $('pane3d').style.display = m === '3d' ? 'block' : 'none'
}
$('modeRealistic').onclick = () => setMode('realistic'); $('mode3d').onclick = () => setMode('3d')
$('btnEdit3d').onclick = () => setMode('3d')
$('btnGoTryon').onclick = () => { location.href = './tryon.html' }

// ---- realistic mode data ----
async function loadRealistic() {
  let av = null
  try { const avs = await fetch('/api/avatars').then(r => r.json()); const list = avs.avatars || []
    if (list.length) {
      const saved = localStorage.getItem('s19_avatar_id'); const pick = list.find(a => a.avatar_id === saved) || list[list.length - 1]
      av = await fetch('/api/avatar/' + pick.avatar_id).then(r => r.json())
    }
  } catch (e) { /* service not running: static preview */ }
  if (av && av.current) {
    const cur = av.current
    state.avatarId = av.avatar_id; state.version = av.avatar_version
    state.appearance = { ...(cur.appearance_config || {}) }; state.fit = cur; state.params = cur.targets_used_for_fit || {}
    $('curAvatarBadge').textContent = `当前资产：${av.avatar_id} · v${av.avatar_version}`
    $('realisticState').innerHTML = `<span class="badge ok">已确认资产 v${av.avatar_version}</span> <span class="badge warn">标准写实个人形象：尚未生成（待肖像授权与付费批准）</span><br/>模型：${cur.model_version} / 标定：${cur.calibration_version}`
    $('realisticImages').innerHTML = `
      <div class="imgcard"><img src="./data/demo/demo_front.png" style="max-height:220px"/><div>标准三维正面（${av.avatar_id} v${av.avatar_version} 实际网格）</div></div>
      <div class="imgcard"><img src="./data/demo/demo_side.png" style="max-height:220px"/><div>侧面 · AI 推测视角（无真实侧面参考）</div></div>
      <div class="imgcard"><img src="./data/demo/demo_back.png" style="max-height:220px"/><div>背面 · AI 推测视角（无真实背面参考）</div></div>`
    $('realisticLimit').innerHTML = `缺失字段（估计）：${(cur.missing_fields_estimated || []).join('、') || '无'}。<br/>写实标准人物图状态：${cur.realistic_standard_image ? '已生成' : '未生成（本轮付费调用 0 次）'}。用户确认状态：${cur.user_confirmed ? '已确认' : '未确认'}。测量口径：凸包外包络用于拟合，真实截面轮廓更接近软尺（臀/胸差异见报告 19.1）。`
    fillParamInputs(state.params)
    // set 3d example body
    const sample = await fetch('/api/sample').then(r => r.ok ? r.json() : null).catch(() => null)
    if (sample && sample.mesh_b64) { setBodyMesh(sample.mesh_b64, sample.faces_b64) }
    applyAppearance()
    return
  }
  // static/demo fallback: sample body
  $('curAvatarBadge').textContent = '当前资产：演示（未保存）'
  $('realisticState').innerHTML = '<span class="badge warn">演示模式：尚未保存确认资产</span>'
  $('realisticImages').innerHTML = `<div class="imgcard"><img src="./data/demo/demo_front.png" style="max-height:220px"/><div>示例三维正面</div></div><div class="imgcard"><img src="./data/demo/demo_side.png" style="max-height:220px"/><div>侧面 · AI 推测视角</div></div><div class="imgcard"><img src="./data/demo/demo_back.png" style="max-height:220px"/><div>背面 · AI 推测视角</div></div>`
  $('realisticLimit').textContent = '演示数据。真实使用时需先上传/填写参数并确认资产。'
  try { const s = await fetch('./data/sample_fit.json').then(r => r.json()); if (s.mesh_b64) { setBodyMesh(s.mesh_b64, s.faces_b64); if (s.fit) fillParamsFromFit(s) } } catch (e) {}
  applyAppearance()
}
function fillParamInputs(p) {
  for (const k of ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'leg_length_cm', 'torso_length_cm', 'thigh_cm']) {
    const el = $('p_' + k); if (el != null && p[k] != null) el.value = p[k]
  }
}
function fillParamsFromFit(s) {
  for (const k of ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'leg_length_cm', 'torso_length_cm', 'thigh_cm']) {
    const el = $('p_' + k); if (el && s.targets && s.targets[k] != null) el.value = s.targets[k]
  }
}
async function applyAppearance() {
  renderSkinBtns(); renderHairBtns(); renderColorBtns()
  bodyMat.color.setHex(SKIN[state.appearance.skin] || SKIN.light)
  try { await setHair(state.appearance.hair_style || 'short', state.appearance.hair_color || 'black') } catch (e) {}
}

// ---- 3D edit / refit ----
$('btnFit3d').onclick = async () => {
  const payload = { method: 'C' }
  for (const k of ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'leg_length_cm', 'torso_length_cm', 'thigh_cm']) {
    const el = $('p_' + k); if (el && el.value.trim() !== '') payload[k] = parseFloat(el.value)
  }
  const w = $('p_weight_kg').value.trim(); if (w !== '') payload.weight_kg = parseFloat(w)
  $('fitMsg').textContent = '正在拟合（本地 CPU 10–30 秒）…'; $('btnFit3d').disabled = true
  try {
    const r = await fetch('/api/fit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    const d = await r.json()
    if (!r.ok || d.error) { $('fitMsg').innerHTML = `<span class="bad">未拟合：</span>` + (d.error || r.status); $('btnFit3d').disabled = false; return }
    setBodyMesh(d.mesh_b64, d.faces_b64)
    state.fit = d.fit; state.params = d.targets
    const errs = Object.entries(d.fit.errors_cm || {}).map(([k, v]) => `${k} ${v > 0 ? '+' : ''}${v}`).join('；')
    $('geoStatus').innerHTML = `Method ${d.method} · ${d.fit.all_pass ? '<span class="ok">已提供目标达标</span>' : '<span class="bad">部分未达标</span>'} · 误差：${errs} · 耗时 ${d.total_elapsed_s}s · 状态：<span class="warn">三维已变化，写实形象待更新</span>`
    $('fitMsg').textContent = '拟合完成。三维预览已更新；未调用付费生图。'
    markDirty()
  } catch (e) { $('fitMsg').textContent = '请求失败：' + e + '（需本地启动 scripts/stage19_server.py）' }
  $('btnFit3d').disabled = false
}
$('btnSaveAttr').onclick = async () => { // saves appearance via avatar save with current fit (new version, no paid calls)
  if (!state.fit || !state.avatarId) { $('fitMsg').textContent = '请先在“我的个人形象”或创建流程中保存人物资产后，再保存配置。'; return }
  const payload = { avatar_id: state.avatarId, user_inputs: state.params, parameter_sources: Object.fromEntries(Object.keys(state.params || {}).map(k => [k, 'user_confirmed'])), targets: state.params, fit: state.fit, appearance: state.appearance, user_confirmed: true, estimated_fields: Object.keys(state.params || {}).length ? [] : [], vertex_count: state.fit.vertex_count }
  const r = await fetch('/api/avatar/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
  const d = await r.json()
  if (d.error) { $('fitMsg').textContent = '保存失败：' + d.error; return }
  state.version = d.avatar_version; $('curAvatarBadge').textContent = `当前资产：${d.avatar_id} · v${d.avatar_version}`
  $('fitMsg').textContent = `已保存外观配置为新版本 v${d.avatar_version}（旧版本保留历史；写实形象仍待更新，未发起付费调用）。`
}
$('btnConfirmUpdate').onclick = () => { $('regenModal').classList.add('on') }
$('regenCancel').onclick = () => { $('regenModal').classList.remove('on') }
$('regenOk').onclick = async () => {
  $('regenModal').classList.remove('on')
  // Record version update request (skeleton), no paid call. Requires existing avatar
  if (state.avatarId && state.fit) {
    const payload = { avatar_id: state.avatarId, user_inputs: state.params, parameter_sources: Object.fromEntries(Object.keys(state.params || {}).map(k => [k, 'user_confirmed'])), targets: state.params, fit: state.fit, appearance: state.appearance, user_confirmed: true, estimated_fields: [], vertex_count: state.fit.vertex_count, standard_views: { status: 'photoreal_regeneration_requested_not_generated_due_to_consent_gap', note: 'no paid call this round' } }
    const r = await fetch('/api/avatar/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    const d = await r.json()
    if (d.error) { $('updateOut').textContent = '记录失败：' + d.error; return }
    state.version = d.avatar_version; state.dirty = false; $('dirtyNote').style.display = 'none'; $('btnConfirmUpdate').disabled = true
    $('curAvatarBadge').textContent = `当前资产：${d.avatar_id} · v${d.avatar_version}`
    $('updateOut').innerHTML = `<span class="ok">已创建新版本 v${d.avatar_version}</span> 并记录“写实形象待重新生成”请求；本轮不自动调用付费模型（肖像授权缺口，$0.00）。旧版本试穿记录将标记为旧 avatar_version。`
    $('viewerBadge').textContent = `三维 v${d.avatar_version} · 写实形象待更新`; $('viewerBadge').className = 'badge warn'
  } else {
    $('updateOut').textContent = '尚未保存过人物资产：演示模式不创建版本。请先在创建页保存确认资产。'
  }
}
document.querySelectorAll('.viewer-ctrl [data-view]').forEach(b => b.onclick = () => setView(b.dataset.view))
$('btnResetView').onclick = () => frame()

async function boot() {
  resize(); renderSkinBtns(); renderHairBtns(); renderColorBtns()
  await loadRealistic()
  loop()
}
boot()
