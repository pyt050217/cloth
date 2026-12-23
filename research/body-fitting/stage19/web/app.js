import * as THREE from './vendor/three.module.min.js'
import { OrbitControls } from './vendor/OrbitControls.js'

const $ = (id) => document.getElementById(id)
const stage = $('stage')
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
renderer.setSize(stage.clientWidth, stage.clientHeight)
stage.appendChild(renderer.domElement)
const scene = new THREE.Scene()
const camera = new THREE.PerspectiveCamera(32, stage.clientWidth / stage.clientHeight, 0.05, 50)
const controls = new OrbitControls(camera, renderer.domElement)
controls.enableDamping = true; controls.dampingFactor = 0.08; controls.minDistance = 1.2; controls.maxDistance = 6.0
scene.add(new THREE.HemisphereLight(0xffffff, 0x303540, 1.6))
const d1 = new THREE.DirectionalLight(0xffffff, 2.2); d1.position.set(2, 3, 4); scene.add(d1)
const d2 = new THREE.DirectionalLight(0xaac4ff, 0.9); d2.position.set(-3, 1.5, -2); scene.add(d2)
const matNew = new THREE.MeshStandardMaterial({ color: 0xc9d6e6, roughness: 0.72, metalness: 0.02, side: THREE.DoubleSide })
const matV9 = new THREE.MeshStandardMaterial({ color: 0xe0b08a, roughness: 0.78, metalness: 0.02, side: THREE.DoubleSide })
const grpNew = new THREE.Group(); const grpV9 = new THREE.Group(); scene.add(grpNew); scene.add(grpV9)
let state = { step: 1, createMode: 'manual', method: 'C', hasNew: false, hasV9: false, mode: 'new', lastFit: null, appearance: { skin: 'light', hair_style: 'short', hair_color: 'black' }, photo: null, landmarks: [], quality: null, ratios: null, confirmed: false, avatarId: null, savedVersion: null }
const STEPS = ['1 方式', '2 基础信息', '3 生成人体', '4 外观', '5 确认', '6 保存']

function b64ToTyped(b64, Type) { const bin = atob(b64); const bytes = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i); return new Type(bytes.buffer) }
function buildMesh(vertsB64, facesB64, material, group) {
  while (group.children.length) { const c = group.children.pop(); c.geometry.dispose() }
  const verts = b64ToTyped(vertsB64, Float32Array); const faces = b64ToTyped(facesB64, Int32Array)
  const n = verts.length / 3; const pos = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) { pos[i * 3] = verts[i * 3]; pos[i * 3 + 1] = verts[i * 3 + 2]; pos[i * 3 + 2] = -verts[i * 3 + 1] }
  const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  const idx = new Uint32Array(faces.length); for (let i = 0; i < idx.length; i++) idx[i] = faces[i]
  geo.setIndex(new THREE.BufferAttribute(idx, 1)); geo.computeVertexNormals(); geo.computeBoundingBox()
  group.add(new THREE.Mesh(geo, material))
  group.userData.height = geo.boundingBox.max.y - geo.boundingBox.min.y
  group.userData.centerY = (geo.boundingBox.max.y + geo.boundingBox.min.y) / 2
}
function applyMode() {
  const m = state.mode
  grpNew.visible = state.hasNew && (m === 'new' || m === 'compare')
  grpV9.visible = state.hasV9 && (m === 'v9' || m === 'compare')
  if (m === 'compare') { const H = grpNew.userData.height || grpV9.userData.height || 1.7; grpNew.position.x = -H * 0.34; grpV9.position.x = H * 0.34; $('legend').textContent = '左（蓝灰）：新拟合模型  |  右（肤色）：v9 基线' }
  else { grpNew.position.x = 0; grpV9.position.x = 0; $('legend').textContent = m === 'v9' ? 'v9 手工映射基线' : ('新拟合模型 · Method ' + state.method) }
}
function currentHeight() { return (grpNew.visible ? grpNew.userData.height : null) || (grpV9.visible ? grpV9.userData.height : null) || 1.7 }
function currentCenter() { return (grpNew.visible ? grpNew.userData.centerY : null) ?? 0.85 }
function frameCamera() { const H = currentHeight(), cy = currentCenter(), d = H * (state.mode === 'compare' ? 1.85 : 1.45); controls.target.set(0, cy, 0); camera.position.set(0, cy + H * 0.03, d); controls.update() }
function setView(v) { const H = currentHeight(), cy = currentCenter(), d = H * (state.mode === 'compare' ? 1.9 : 1.5); const dirs = { front: [0, 0.04, 1], side: [1, 0.04, 0.02], back: [0, 0.04, -1], quarter: [0.72, 0.10, 0.72] }; const [x, y, z] = dirs[v] || dirs.front; const L = Math.hypot(x, y, z); controls.target.set(0, cy, 0); camera.position.set(x / L * d, cy + y / L * d, z / L * d); controls.update() }
function resize() { const w = stage.clientWidth, h = stage.clientHeight; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix() }
window.addEventListener('resize', resize)
function loop() { controls.update(); renderer.render(scene, camera); requestAnimationFrame(loop) }

// ---- step navigation ----
function showStep(n) {
  state.step = n
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + n))
  $('steps').innerHTML = STEPS.map((s, i) => `<span class="step ${i + 1 === n ? 'active' : ''}">${s}</span>`).join('')
}
$('to2').onclick = () => showStep(2)
$('back1').onclick = () => showStep(1)
$('to3').onclick = () => showStep(3)
$('back2').onclick = () => showStep(2)
$('to4').onclick = () => { if (!state.lastFit) { $('fitMsg').textContent = '请先在第三步生成 3D 人体。'; return } refreshConfirm(); showStep(4) }
$('back3').onclick = () => showStep(3)
$('to5').onclick = () => { refreshConfirm(); showStep(5) }
$('back4').onclick = () => showStep(4)
$('restart').onclick = () => location.reload()
document.querySelectorAll('.option[data-mode]').forEach(el => el.onclick = () => {
  state.createMode = el.dataset.mode
  document.querySelectorAll('.option[data-mode]').forEach(x => x.classList.toggle('sel', x === el))
  $('photoBlock').style.display = state.createMode === 'photo' ? 'block' : 'none'
})
document.querySelectorAll('.option[data-method]').forEach(el => el.onclick = () => {
  state.method = el.dataset.method
  document.querySelectorAll('.option[data-method]').forEach(x => x.classList.toggle('sel', x === el))
})
const fields = ['height_cm', 'weight_kg', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
fields.forEach(k => { const el = $(k); if (el) el.addEventListener('input', () => el.classList.toggle('empty', el.value.trim() === '')) })

// ---- photo quality + manual landmarks ----
$('photoInput').onchange = (ev) => {
  const f = ev.target.files[0]; if (!f) return
  const reader = new FileReader()
  reader.onload = () => {
    state.photo = reader.result; state.landmarks = []; state.ratios = null; state.quality = null
    const img = new Image(); img.onload = () => drawPhoto(img); img.src = reader.result
    $('qualityOut').textContent = '照片已载入本地页面（未上传）；可先做质量检查，再标记关键点。'
  }
  reader.readAsDataURL(f)
}
let photoImg = null; let photoScale = 1
const LM_ORDER = [['head_top', '头顶'], ['l_shoulder', '左肩（画面左）'], ['r_shoulder', '右肩'], ['l_waist', '左腰最窄处'], ['r_waist', '右腰最窄处'], ['l_hip', '左臀最宽处'], ['r_hip', '右臀最宽处'], ['crotch', '裆部'], ['feet_bottom', '脚底']]
const LM_COLORS = ['#4da3ff', '#3ddc97', '#3ddc97', '#ffb347', '#ffb347', '#ff6b6b', '#ff6b6b', '#ffffff', '#c084fc']
function drawPhoto(img) {
  photoImg = img; const cv = $('photoCanvas'); const maxH = 420; photoScale = Math.min(1, maxH / img.height)
  cv.width = Math.round(img.width * photoScale); cv.height = Math.round(img.height * photoScale)
  cv.style.display = 'block'; redrawCanvas()
  $('lmHint').style.display = 'block'; $('lmRow').style.display = 'flex'
  $('lmHint').textContent = `请按顺序点击第 ${state.landmarks.length + 1} 个点：${LM_ORDER[state.landmarks.length]?.[1] || '已完成'}（点击越靠后越精确；可撤销）`
  if (!cv._bound) { cv._bound = true; cv.addEventListener('click', (e) => {
    if (!photoImg || state.landmarks.length >= LM_ORDER.length) return
    const rect = cv.getBoundingClientRect(); const x = (e.clientX - rect.left) * (cv.width / rect.width); const y = (e.clientY - rect.top) * (cv.height / rect.height)
    state.landmarks.push({ key: LM_ORDER[state.landmarks.length][0], x, y }); redrawCanvas()
    $('lmHint').textContent = state.landmarks.length >= LM_ORDER.length ? '9 个关键点已标完，请点击“用标注点计算比例”。' : `请点击第 ${state.landmarks.length + 1} 个点：${LM_ORDER[state.landmarks.length]?.[1]}`
  }) }
}
function redrawCanvas() {
  if (!photoImg) return; const cv = $('photoCanvas'); const ctx = cv.getContext('2d')
  ctx.drawImage(photoImg, 0, 0, cv.width, cv.height)
  state.landmarks.forEach((p, i) => { ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, Math.PI * 2); ctx.fillStyle = LM_COLORS[i]; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke(); ctx.fillStyle = '#000'; ctx.font = 'bold 11px sans-serif'; ctx.fillText(String(i + 1), p.x + 7, p.y - 6) })
}
$('lmUndo').onclick = () => { state.landmarks.pop(); redrawCanvas(); $('lmHint').textContent = `请点击第 ${state.landmarks.length + 1} 个点：${LM_ORDER[state.landmarks.length]?.[1] || '已完成'}` }
$('lmReset').onclick = () => { state.landmarks = []; state.ratios = null; redrawCanvas(); $('ratioOut').textContent = ''; $('lmHint').textContent = `请点击第 1 个点：${LM_ORDER[0][1]}` }
$('lmApply').onclick = async () => {
  if (state.landmarks.length < 9) { $('ratioOut').textContent = '请先标完 9 个点。'; return }
  const lm = {}; state.landmarks.forEach(p => lm[p.key] = [p.x / photoScale, p.y / photoScale])
  const r = await fetch('/api/photo_ratios', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ landmarks: lm }) })
  const d = await r.json()
  if (d.error) { $('ratioOut').textContent = '错误：' + d.error; return }
  state.ratios = d; $('ratioOut').innerHTML = `<b class="ok">比例已计算（来自人工标注，非绝对尺寸）</b>：肩/臀宽比 ${d.shoulder_to_hip_width_ratio}，腰/臀宽比 ${d.waist_to_hip_width_ratio}，腿长/身高 ${d.leg_fraction_silhouette}，躯干/身高 ${d.torso_fraction_silhouette}`
}
$('qualityBtn').onclick = async () => {
  if (!state.photo) { $('qualityOut').textContent = '请先选择照片。'; return }
  $('qualityOut').textContent = '检查中…'
  const r = await fetch('/api/photo_quality', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ image: state.photo }) })
  const d = await r.json()
  if (d.error) { $('qualityOut').textContent = '错误：' + d.error; return }
  state.quality = d
  const c = d.checks
  $('qualityOut').innerHTML = `<b>结论：${d.summary}</b>（允许用途：${d.allowed_use === 'full_body_proportion_assist' ? '全身比例辅助' : '仅外观参考'}）<br/>` +
    `分辨率 ${c.resolution.value.join('×')} ${c.resolution.ok ? '✓' : '✗'}；清晰度 ${c.sharpness.value} ${c.sharpness.ok ? '✓' : '⚠'}；完整全身 ${c.full_body_in_frame.value ? '✓' : '✗'}；单人人选 ${c.is_single_person_heuristic.value} 个前景区；人脸肤色区域 ${c.face_visible_heuristic.value}。<br/>` +
    `未自动检测（需用户确认）：遮挡、拍摄角度、姿态、衣物宽松、透视畸变。<br/>提示：${d.warnings.join('；')}`
}

// ---- appearance thumbnails ----
const THUMBS = {
  skin: [['light', '自然偏白'], ['warm', '暖肤色'], ['tan', '深肤色']],
  hair: [['short', '短发'], ['bob', '中短发'], ['long', '长发'], ['ponytail', '马尾']],
  color: [['black', '黑色'], ['darkbrown', '深棕'], ['brown', '棕色'], ['chestnut', '栗棕']],
}
function buildThumbs() {
  $('skinRow').innerHTML = THUMBS.skin.map(([id, lab]) => `<div class="thumb ${state.appearance.skin === id ? 'sel' : ''}" data-kind="skin" data-id="${id}"><img src="./data/previews/skin_${id}.jpg" alt="${lab}" /><div>${lab}</div></div>`).join('')
  $('hairRow').innerHTML = THUMBS.hair.map(([id, lab]) => `<div class="thumb ${state.appearance.hair_style === id ? 'sel' : ''}" data-kind="hair" data-id="${id}"><img src="./data/previews/hair_${id}.jpg" alt="${lab}" /><div>${lab}</div></div>`).join('')
  $('colorRow').innerHTML = THUMBS.color.map(([id, lab]) => `<div class="thumb ${state.appearance.hair_color === id ? 'sel' : ''}" data-kind="color" data-id="${id}"><img src="./data/previews/haircolor_${id}.jpg" alt="${lab}" /><div>${lab}</div></div>`).join('')
  document.querySelectorAll('.thumb').forEach(el => el.onclick = () => {
    const k = el.dataset.kind, id = el.dataset.id
    if (k === 'skin') state.appearance.skin = id
    if (k === 'hair') state.appearance.hair_style = id
    if (k === 'color') state.appearance.hair_color = id
    buildThumbs()
  })
}

// ---- fit ----
async function doFit() {
  const payload = { method: state.method }
  for (const k of fields) { const el = $(k); if (!el) continue; const v = el.value.trim(); if (v !== '') payload[k] = parseFloat(v) }
  if (!payload.height_cm) { $('fitMsg').textContent = '请至少填写身高。'; return }
  if (state.method === 'C' && state.ratios) payload.photo_ratios = state.ratios
  const btn = $('fitBtn'); btn.disabled = true; $('fitMsg').textContent = '正在优化（Anny 前向 + 自动微分，CPU ~10–30 秒）…'; $('viewStatus').textContent = '拟合中…'
  try {
    const r = await fetch('/api/fit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    const data = await r.json()
    if (!r.ok || data.error) { $('fitMsg').textContent = (data.status === 'rejected_out_of_range' ? '输入超出支持范围（未修改原始输入）：' : '错误：') + (data.error || r.status); $('viewStatus').textContent = data.status === 'rejected_out_of_range' ? '已拒绝越界目标' : '拟合失败'; btn.disabled = false; return }
    state.lastFit = data; state.confirmed = false
    buildMesh(data.mesh_b64, data.faces_b64, matNew, grpNew); state.hasNew = true
    const rr = await fetch('/api/v9_baseline?t=' + Date.now()) // v9 baseline not implemented on server by default; skip gracefully
    state.hasV9 = false
    state.mode = 'new'; applyMode(); setView('front'); renderResults(data)
    $('fitMsg').textContent = `完成：${data.fit.iterations ?? '—'} 次迭代，耗时 ${data.total_elapsed_s}s。照片比例约束：${data.method === 'C' && data.photo_ratios_used ? '已使用人工标注比例' : '未使用'}。`
    $('viewStatus').textContent = data.fit.all_pass ? '全部已提供目标达标' : '部分已提供目标未达标'
  } catch (e) { $('fitMsg').textContent = '请求失败：' + e + '（请确认已启动本地研究服务 scripts/stage18_server.py）'; $('viewStatus').textContent = '请求失败' }
  btn.disabled = false
}
$('fitBtn').onclick = doFit
const fitTargetKeys = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
const labels = { height_cm: '身高', bust_cm: '胸围', waist_cm: '腰围', hip_cm: '臀围', shoulder_width_cm: '肩宽', thigh_cm: '大腿围', leg_length_cm: '腿长', torso_length_cm: '躯干长度' }
const TOL = { height_cm: 0.5, bust_cm: 1.5, waist_cm: 1.5, hip_cm: 1.5, shoulder_width_cm: 1.0, thigh_cm: 1.5, leg_length_cm: 1.5, torso_length_cm: 1.5 }
function renderResults(data) {
  const fit = data.fit
  $('summary').innerHTML = `<span>方法 <b>${data.method}</b></span><span>状态 <b>${fit.all_pass ? '已提供目标全部达标' : '存在未达标'}</b></span><span>拟合耗时 <b>${fit.elapsed_s ?? data.total_elapsed_s}s</b></span><span>缺失估计字段 <b>${data.estimated_fields.map(k => labels[k]).join('、') || '无'}</b></span>`
  const tbody = document.querySelector('#dimTable tbody'); tbody.innerHTML = ''
  for (const k of fitTargetKeys) {
    const provided = data.provided_fields.includes(k)
    const target = provided ? data.targets[k] : null
    const actual = fit.exact_measurements_cm?.[k] ?? null
    const err = provided ? fit.errors_cm?.[k] : null
    const pass = provided ? fit.passed?.[k] : null
    const cls = (e) => e == null ? '' : (Math.abs(e) <= TOL[k] ? 'ok' : 'bad')
    tbody.innerHTML += `<tr><td>${labels[k]}${provided ? '' : ' <span class="muted">(估计)</span>'}</td><td>${provided ? '<span class="ok">用户值</span> ' + Number(target).toFixed(2) : '—'}</td><td>${actual == null ? '—' : Number(actual).toFixed(2)}</td><td class="${cls(err)}">${err == null ? '—' : (err > 0 ? '+' : '') + Number(err).toFixed(2)}</td><td>${pass == null ? '—' : (pass ? '<span class="ok">是</span>' : '<span class="bad">否</span>')}</td><td>${(data.baseline_v9 && data.baseline_v9.exact_measurements_cm?.[k] != null) ? Number(data.baseline_v9.exact_measurements_cm[k]).toFixed(2) : '—'}</td></tr>`
  }
  const usesPhoto = data.method === 'C' && data.photo_ratios_used
  $('subInfo').textContent = `注：${data.boundary} 体重仅作辅助记录，不等于模型 weight 参数。` + (usesPhoto ? ' 当前结果受人工标注照片比例约束（非绝对尺寸、非真实三围）。' : '') + (data.method === 'A' ? ' Method A 仅用身高 + 统计先验，围度未按用户输入拟合。' : '')
}
function refreshConfirm() {
  if (!state.lastFit) { $('confirmSummary').textContent = '尚未拟合'; return }
  const d = state.lastFit, fit = d.fit
  const prov = d.provided_fields.map(k => `${labels[k] || k}=${d.targets[k]}`).join('；') || '无'
  const est = d.estimated_fields.map(k => labels[k]).join('、') || '无'
  const errs = Object.entries(fit.errors_cm || {}).map(([k, v]) => `${labels[k]} ${v > 0 ? '+' : ''}${v}`).join('；') || '无'
  $('confirmSummary').innerHTML = `<b>创建方式：</b>${state.createMode === 'photo' ? '上传照片（质量检查 + 人工标注比例）' : '手动创建'}<br/>` +
    `<b>拟合方法：</b>Method ${d.method}<br/><b>用户提供值：</b>${prov}<br/><b>系统估计/缺失字段：</b>${est}<br/>` +
    `<b>实际拟合误差：</b>${errs}<br/><b>照片比例约束：</b>${state.ratios ? '已使用人工标注的像素比例（非绝对尺寸）' : (state.createMode === 'photo' ? '未标注，未使用' : '无照片')}<br/>` +
    `<b>外观配置：</b>肤色 ${state.appearance.skin} / 发型 ${state.appearance.hair_style} / 发色 ${state.appearance.hair_color}<br/>` +
    `<b>限制：</b>Anny 合成网格工程验证；缺失字段为估计值；不宣称医学级测量；写实标准人物图尚未生成（无付费调用）。`
  state.confirmed = false; $('confirmBtn').disabled = false
}
$('confirmBtn').onclick = () => { state.confirmed = true; $('confirmBtn').disabled = true; showStep(6); $('saveOut').textContent = '已确认，点击“保存唯一人物资产”。' }
$('saveBtn').onclick = async () => {
  if (!state.lastFit || !state.confirmed) { $('saveOut').textContent = '请先完成第五步确认。'; return }
  const payload = { avatar_id: state.avatarId, user_inputs: { ...Object.fromEntries(state.providedValues || []), ...state.lastFit.targets }, parameter_sources: Object.fromEntries(Object.keys(state.lastFit.targets).map(k => [k, 'user_confirmed'])), targets: state.lastFit.targets, fit: state.lastFit.fit, appearance: state.appearance, photo_reference_id: state.photo ? 'local_' + (state.photoRef || (state.photoRef = 'img_' + Date.now())) : null, user_confirmed: true, estimated_fields: state.lastFit.estimated_fields, vertex_count: state.lastFit.vertex_count }
  const r = await fetch('/api/avatar/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
  const d = await r.json()
  if (d.error) { $('saveOut').textContent = '错误：' + d.error; return }
  state.avatarId = d.avatar_id; state.savedVersion = d.avatar_version
  $('saveOut').innerHTML = `<b class="ok">已保存研究资产：${d.avatar_id}，版本 v${d.avatar_version}</b>（${d.saved_path}）。再次保存会递增版本。`
  $('avatarJson').style.display = 'block'; $('avatarJson').textContent = JSON.stringify(d.entry, null, 1)
  listAvatars()
}
async function listAvatars() {
  try { const r = await fetch('/api/avatars'); const d = await r.json(); $('avatarList').innerHTML = (d.avatars || []).map(a => `<div>${a.avatar_id} · 当前 v${a.current_version} · 历史 ${a.versions.join(', ')}</div>`).join('') || '—' } catch (e) { $('avatarList').textContent = '—' }
}
// baseline v9 stub: no baseline request needed
const _origFetch = window.fetch

document.querySelectorAll('.toolbar [data-view]').forEach(b => b.onclick = () => setView(b.dataset.view))
document.querySelectorAll('.toolbar [data-mode]').forEach(b => b.onclick = () => {
  const mode = b.dataset.mode
  if (mode === 'v9' && !state.hasV9) { $('fitMsg').textContent = '本页未生成 v9 基线对照模型。'; return }
  state.mode = mode; document.querySelectorAll('.toolbar [data-mode]').forEach(x => x.classList.toggle('active', x === b)); applyMode(); frameCamera()
})
$('resetBtn').onclick = () => frameCamera()
// initial sample
async function init() {
  buildThumbs(); showStep(1)
  try {
    let r = await fetch('/api/sample'); if (!r.ok) r = await fetch('./data/sample_fit.json')
    if (r.ok) {
      const data = await r.json(); if (data && data.fit) {
        state.lastFit = data; state.method = data.method || 'C'
        const el = document.querySelector(`.option[data-method="${state.method}"]`); if (el) { document.querySelectorAll('.option[data-method]').forEach(x => x.classList.toggle('sel', x === el)) }
        buildMesh(data.mesh_b64, data.faces_b64, matNew, grpNew); state.hasNew = true
        if (data.baseline_mesh_b64) { buildMesh(data.baseline_mesh_b64, data.faces_b64, matV9, grpV9); state.hasV9 = true }
        state.mode = 'new'; applyMode(); setView('front'); renderResults(data)
        $('fitMsg').textContent = '已载入预计算真实示例（160 cm / 88 / 69 / 93 + 人工比例示例）；可修改参数重新生成。'
        $('viewStatus').textContent = '示例：' + (data.fit.all_pass ? '全部已提供目标达标' : '部分未达标')
      }
    }
  } catch (e) { /* static preview */ }
  listAvatars(); frameCamera(); loop()
}
init()
