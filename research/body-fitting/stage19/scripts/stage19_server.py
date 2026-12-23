"""Stage 19 local research server (127.0.0.1 only). No production DB, no paid calls.

Research-only prototype for:
  - create mode: manual / photo-assisted (quality check + manual landmark ratios)
  - Method A/B/C fitting (reuses Stage 17 engine, with photo ratio loss for C)
  - appearance options (skin/hair/hair color; saved in avatar config; sample renders real Blender output)
  - unique avatar asset save/load/version in out/avatars/research/*.json (not production DB)
Run: PYTHONPATH=scripts ../v6-direction/venv/bin/python scripts/stage18_server.py 8766
"""
import os, sys, json, time, base64, threading, io, traceback
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import hashlib, uuid, urllib.parse
import input_guard as IG
import numpy as np
from PIL import Image
import common as C
import fit as F
import photo_constraints as P
import photo_quality as PQ

ROOT = os.environ.get('STAGE18_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB = os.path.join(ROOT, 'web')
OUT = os.path.join(ROOT, 'out')
AVDIR = os.path.join(OUT, 'avatars', 'research'); os.makedirs(AVDIR, exist_ok=True)
TRYD = os.path.join(OUT, 'tryons'); os.makedirs(TRYD, exist_ok=True)
TRYON_TEST_BASE = '/home/pyt/projects/cloth/project/frontend/public/tryon-test'
CONSENT_BLOCKED_MSG = '未执行付费生图：真实东亚成年女性测试人物的肖像及第三方 AI 处理授权尚未取得（本轮 0 次付费调用，$0.00）。'
UPLOADS = os.path.join(OUT, 'avatars', 'uploads'); os.makedirs(UPLOADS, exist_ok=True)
LOCK = threading.Lock()
BASE_PH_C = F.BASE_PH_C
SKINS = {'light': [0.82, 0.72, 0.64], 'warm': [0.78, 0.64, 0.52], 'tan': [0.62, 0.48, 0.38]}
HAIRS = ['short', 'bob', 'long', 'ponytail']
HAIR_COLORS = {'black': [0.12, 0.11, 0.10], 'darkbrown': [0.30, 0.21, 0.15], 'brown': [0.45, 0.32, 0.22]}
MODEL_VERSION = 'anny-0.6.2'
CALIB_VERSION = 'aist1991-92-female-marginal-prior-v0'

def mesh_payload(v):
    vv = np.array(v, dtype=np.float32).copy(); vv[:, 2] -= vv[:, 2].min()
    return base64.b64encode(vv.tobytes()).decode('ascii'), int(len(vv))

def faces_b64():
    f = C.topology()['body_f'].astype(np.int32)
    return base64.b64encode(f.tobytes()).decode('ascii')

def decode_image(data_url):
    if ',' in data_url: data_url = data_url.split(',', 1)[1]
    raw = base64.b64decode(data_url)
    im = Image.open(io.BytesIO(raw)).convert('RGB')
    return im, raw

def clean_targets(payload):
    keys = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
    tgt = {}
    for k in keys:
        v = payload.get(k)
        if v is None: continue
        try: v = float(v)
        except Exception: continue
        if v > 0: tgt[k] = v
    return tgt

def do_quality(payload):
    im, raw = decode_image(payload.get('image', ''))
    tmp = os.path.join(UPLOADS, f'q_{int(time.time()*1000)}.jpg'); im.save(tmp, quality=90)
    r = PQ.analyze(tmp)
    r.pop('path', None)
    return r

def ratios_from_landmarks(payload):
    """Manual landmark clicks provide pixel coordinates on displayed image:
    points: head_top, l_shoulder, r_shoulder, l_waist, r_waist, l_hip, r_hip, crotch, feet_bottom
    Landmarks are user-confirmed; returns scale-free ratios only (NO absolute cm)."""
    lm = payload.get('landmarks') or {}
    need = ['head_top', 'l_shoulder', 'r_shoulder', 'l_waist', 'r_waist', 'l_hip', 'r_hip', 'crotch', 'feet_bottom']
    if not all(k in lm for k in need):
        return {'error': '缺少人工确认的关键点: ' + need[0]}
    def d(a, b): return float(np.hypot(a[0] - b[0], a[1] - b[1]))
    Hpx = abs(lm['feet_bottom'][1] - lm['head_top'][1])
    if Hpx < 20: return {'error': '关键点距离过小'}
    sh = d(lm['l_shoulder'], lm['r_shoulder']); wa = d(lm['l_waist'], lm['r_waist']); hp = d(lm['l_hip'], lm['r_hip'])
    leg = abs(lm['feet_bottom'][1] - lm['crotch'][1])
    ratios = {
        'H_px': round(Hpx, 1),
        'shoulder_to_hip_width_ratio': round(sh / hp, 4) if hp > 1 else None,
        'waist_to_hip_width_ratio': round(wa / hp, 4) if hp > 1 else None,
        'shoulder_width_to_height': round(sh / Hpx, 4),
        'hip_width_to_height': round(hp / Hpx, 4),
        'waist_width_to_height': round(wa / Hpx, 4),
        'leg_fraction_silhouette': round(leg / Hpx, 4),
        'torso_fraction_silhouette': round((lm['crotch'][1] - lm['l_shoulder'][1]) / Hpx, 4),
        '_source': 'manual_landmarks_user_confirmed',
        'note': '由人工标注关键点得到的像素比例；不含绝对厘米；不同服装/姿态/透视会影响结果。',
    }
    return ratios

def do_fit(payload):
    tgt = clean_targets(payload)
    method = payload.get('method', 'B')
    if method not in ('A', 'B', 'C'): method = 'B'
    ratios = payload.get('photo_ratios')
    if method != 'C': ratios = None
    if not tgt and not ratios:
        return {'error': '请至少填写身高或一个围度参数'}
    g = IG.check_targets(tgt)
    if g['status'] != 'ok':
        return {'ok': False, 'status': 'rejected_out_of_range', 'guard': g, 'error': g['message'], 'raw_targets': g['raw_targets']}
    if 'height_cm' not in tgt: tgt['height_cm'] = float(payload.get('assumed_height_cm', 160.0))
    t0 = time.time()
    if method in ('A', 'B') or not ratios:
        # use stage17 fit; for A only height target (weight/stat prior)
        if method == 'A':
            r, v, ph, lc, out = F.fit('C', {'height_cm': tgt['height_cm']}, staged=True, max_stage_iters=(25, 25, 20, 25))
        else:
            r, v, ph, lc, out = F.fit('C', tgt, staged=True, max_stage_iters=(25, 25, 20, 25))
    else:
        r, v = P.fit_photo('C', tgt, ratios=ratios, staged=True)
        # reconstruct out for landmarks
        x = np.array(r['final_x']); ph_over, lc = F.vec_to_params(x); ph = dict(BASE_PH_C); ph.update(ph_over)
        out, _, _ = C.forward(ph, lc)
    exact = C.exact_measure(v, out)
    ex_cm = {k: (None if not np.isfinite(float(exact.get(k, float('nan')))) else round(float(exact[k]), 2)) for k in C.EXACT_KEYS}
    errors = {}; passed = {}
    for k, t in tgt.items():
        e = ex_cm.get(k)
        if e is None: continue
        errors[k] = round(e - t, 2); passed[k] = bool(abs(e - t) <= F.TOL[k])
    mb, nv = mesh_payload(v)
    estimated = [k for k in ['bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm'] if k not in tgt]
    resp = {'ok': True, 'method': method, 'targets': tgt, 'provided_fields': list(tgt.keys()), 'estimated_fields': estimated,
            'photo_ratios_used': ratios if method == 'C' else None,
            'fit': {'method': method, 'exact_measurements_cm': ex_cm, 'errors_cm': errors, 'passed': passed,
                    'all_pass': bool(all(passed.values())) if passed else False,
                    'iterations': r.get('iterations'), 'elapsed_s': r.get('elapsed_s'), 'final_x': r.get('final_x'),
                    'final_params': {'phenotypes': {k: round(float(vv), 4) for k, vv in ph.items()}, 'local_changes': {k: round(float(vv), 4) for k, vv in lc.items()}},
                    'proxy_converged': r.get('proxy_converged_criterion', None)},
            'mesh_b64': mb, 'vertex_count': nv, 'faces_b64': faces_b64(),
            'total_elapsed_s': round(time.time() - t0, 2),
            'boundary': '研究原型；Anny 合成网格拟合；未上线正式网站；缺失字段为估计值；不宣称医学级测量精度。'}
    return resp

def list_avatars():
    out = []
    for fn in sorted(os.listdir(AVDIR)):
        if fn.endswith('.json'):
            try:
                d = json.load(open(os.path.join(AVDIR, fn)))
                out.append({'avatar_id': d['avatar_id'], 'current_version': d['avatar_version'], 'versions': [h['avatar_version'] for h in d.get('history', [])], 'updated_at': d.get('updated_at')})
            except Exception: pass
    return out

def save_avatar(payload):
    """Research-only unique avatar asset with versioning. Does NOT touch production DB."""
    aid = payload.get('avatar_id') or ('av_' + str(int(time.time() * 1000)))
    fitd = payload.get('fit') or {}
    if not fitd.get('final_params'): return {'error': '缺少拟合参数，无法保存'}
    path = os.path.join(AVDIR, aid + '.json')
    with LOCK:
        if os.path.exists(path):
            d = json.load(open(path))
        else:
            d = {'avatar_id': aid, 'avatar_version': 0, 'history': [], 'created_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        newv = d['avatar_version'] + 1
        appearance = payload.get('appearance') or {}
        entry = {
            'avatar_id': aid, 'avatar_version': newv, 'model_version': MODEL_VERSION, 'calibration_version': CALIB_VERSION,
            'user_inputs': payload.get('user_inputs') or {}, 'parameter_sources': payload.get('parameter_sources') or {},
            'targets_used_for_fit': payload.get('targets') or {},
            'anny_parameters': fitd.get('final_params'),
            'fitted_dimensions_cm': fitd.get('exact_measurements_cm'),
            'fitting_errors_cm': fitd.get('errors_cm'),
            'mesh_reference': {'type': 'reproducible_from_parameters', 'vertex_count': payload.get('vertex_count'), 'note': 'mesh generated by Anny 0.6.2; local preview mesh not stored in repo'},
            'appearance_config': {'skin': appearance.get('skin', 'light'), 'hair_style': appearance.get('hair_style', 'short'), 'hair_color': appearance.get('hair_color', 'black'), 'note': 'appearance config saved; realistic render not generated locally (paid fusion pending)'},
            'photo_reference_id': payload.get('photo_reference_id'),
            'standard_views': payload.get('standard_views') or {'status': 'not_rendered_for_interactive_fit', 'note': '3-view offline render pending; same 3D mesh'},
            'realistic_standard_image': None,
            'realistic_standard_image_hash': None,
            'standard_person_ref': {'mode': '3d_config_only_no_photoreal_image', 'ref_hash': hashlib.sha256(json.dumps({'params': fitd.get('final_params'), 'appearance': appearance}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()},
            'measurement_caliber': {'girth_definition': 'hull_envelope_cm for stage17/18 fitted_dimensions; also record section_contour_cm where available', 'hull_is_outer_envelope_not_tape': True},
            'user_confirmed': bool(payload.get('user_confirmed', False)),
            'missing_fields_estimated': payload.get('estimated_fields') or [],
            'created_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
        }
        if not entry['user_confirmed']:
            return {'error': '必须用户确认后才能保存唯一人物资产'}
        d['history'].append(entry); d['avatar_version'] = newv; d['updated_at'] = entry['created_at']
        d['current'] = entry
        json.dump(d, open(path, 'w'), ensure_ascii=False, indent=1)
    return {'ok': True, 'avatar_id': aid, 'avatar_version': newv, 'saved_path': os.path.relpath(path, ROOT), 'entry': entry}

def get_avatar(aid):
    path = os.path.join(AVDIR, aid + '.json')
    if not os.path.exists(path): return {'error': 'not found'}
    return json.load(open(path))


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''): h.update(chunk)
    return h.hexdigest()

def list_garments():
    items = [
        ('tee-banfu2', 'T恤（印花）', 'top', 'tee-banfu2.jpg'), ('polo', 'Polo 衫', 'top', 'polo.jpg'),
        ('jeans', '牛仔裤', 'pants', 'jeans.jpg'), ('pants-khaki', '卡其长裤', 'pants', 'pants-khaki.jpg'),
        ('dress', '连衣裙', 'dress', 'dress.jpg'), ('dress-floral', '印花连衣裙', 'dress', 'dress-floral.jpg'),
        ('sweater', '针织衫', 'top', 'sweater.jpg'), ('r3/garment_outerwear', '蓝色西装外套', 'outerwear', 'piapi/r3/garment_outerwear.jpg'),
    ]
    out = []
    for gid, name, cat, rel in items:
        p = os.path.join(TRYON_TEST_BASE, rel)
        if os.path.exists(p):
            out.append({'id': gid, 'name': name, 'category': cat, 'url': '/assets/garments/' + os.path.basename(rel), 'sha256': _sha_file(p), 'source': rel})
    return out

def _tryon_key(avatar_id, avatar_version, person_ref_hash, garment_hashes, view, model_version, prompt_version):
    raw = json.dumps({'avatar_id': avatar_id, 'avatar_version': avatar_version, 'person_ref_hash': person_ref_hash,
                      'garments': garment_hashes, 'view': view, 'model_version': model_version, 'prompt_version': prompt_version}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

def tryon_create(payload):
    """Mock/try-on pipeline contract test: no paid generation. Enforces avatar version binding,
    cache key, no chaining of previous try-on output as person ref, idempotency."""
    aid = payload.get('avatar_id'); ver = payload.get('avatar_version')
    if not aid: return {'error': '缺少 avatar_id'}
    path = os.path.join(AVDIR, aid + '.json')
    if not os.path.exists(path): return {'error': '未找到人物资产'}
    av = json.load(open(path))
    cur = av.get('current') or {}
    if ver is not None and int(ver) != int(av.get('avatar_version', 0)):
        return {'error': f'avatar_version={ver} 不是当前版本（当前 v{av.get("avatar_version")}）；不得复用旧版本人物参考，请在新版本上重新试穿',
                'status': 'stale_avatar_version', 'current_version': av.get('avatar_version')}
    if payload.get('person_input_was_previous_tryon'):
        return {'error': '禁止以上一次试穿结果作为下一次人物参考；必须使用当前 avatar_version 的标准人物图', 'status': 'rejected_chained_person_input'}
    garments = payload.get('garments') or []
    if not garments: return {'error': '请至少选择一件衣物'}
    gmap = {g['id']: g for g in list_garments()}
    chosen = []
    for gid in garments:
        if gid not in gmap: return {'error': '未知衣物: ' + str(gid)}
        chosen.append(gmap[gid])
    view = payload.get('view', 'front')
    model_version = payload.get('model_version', 'nano-banana-2.1')
    prompt_version = payload.get('prompt_version', 'tryon-v1')
    person_ref_hash = cur.get('realistic_standard_image_hash') or cur.get('standard_person_ref', {}).get('ref_hash') or 'no_ref'
    gar_hash = [g['sha256'] for g in chosen]
    key = _tryon_key(aid, av['avatar_version'], person_ref_hash, gar_hash, view, model_version, prompt_version)
    # check cache
    rpath = os.path.join(TRYD, 'records.json')
    recs = json.load(open(rpath)) if os.path.exists(rpath) else []
    for r in recs:
        if r.get('cache_key') == key and r.get('status') == 'mock_ready':
            r2 = dict(r); r2['cache_hit'] = True; return {'ok': True, 'cache_hit': True, 'record': r2}
    rid = 'try_' + key[:12]
    rec = {
        'id': rid, 'cache_key': key, 'avatar_id': aid, 'avatar_version': av['avatar_version'],
        'person_ref_mode': cur.get('standard_person_ref', {}).get('mode', 'unknown'), 'person_ref_hash': person_ref_hash,
        'garments': [{'id': g['id'], 'name': g['name'], 'category': g['category'], 'sha256': g['sha256']} for g in chosen],
        'garment_combo': '+'.join(g['id'] for g in chosen), 'view': view, 'model_version': model_version, 'prompt_version': prompt_version,
        'status': 'mock_ready', 'status_note': '研究环境 mock 试穿记录：绑定当前 avatar_version 与服装哈希并验证缓存/版本隔离；未调用付费模型（肖像授权缺口，0 次调用 $0.00）。',
        'image': None, 'created_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'cache_hit': False,
    }
    with LOCK:
        recs = json.load(open(rpath)) if os.path.exists(rpath) else []
        # idempotency: same key returns existing even if status different
        for r in recs:
            if r.get('cache_key') == key:
                r2 = dict(r); r2['cache_hit'] = True; return {'ok': True, 'cache_hit': True, 'record': r2}
        recs.append(rec)
        json.dump(recs, open(rpath, 'w'), ensure_ascii=False, indent=1)
    return {'ok': True, 'cache_hit': False, 'record': rec, 'paid_calls': 0, 'consent_note': CONSENT_BLOCKED_MSG}

def list_tryons(aid=None, version=None):
    rpath = os.path.join(TRYD, 'records.json')
    recs = json.load(open(rpath)) if os.path.exists(rpath) else []
    return [r for r in recs if (aid is None or r['avatar_id'] == aid) and (version is None or int(r['avatar_version']) == int(version))]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)
    def log_message(self, fmt, *args): pass
    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/api/health': return self._json({'ok': True})
        if p == '/api/appearance_options': return self._json({'skins': SKINS, 'hairs': HAIRS, 'hair_colors': HAIR_COLORS, 'note': 'resolved preview assets may be unavailable; option list is fixed config'})
        if p == '/api/avatars': return self._json({'avatars': list_avatars()})
        if p == '/api/garments': return self._json({'garments': list_garments(), 'paid_calls': 0})
        if p == '/api/tryons':
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            return self._json({'records': list_tryons((q.get('avatar_id') or [None])[0], (q.get('version') or [None])[0]), 'paid_calls': 0, 'consent_note': CONSENT_BLOCKED_MSG})
        if p == '/api/guard_ranges': return self._json({'supported_range_cm': IG.SUPPORTED_RANGE, 'labels': IG.FIELD_LABELS})
        if p == '/api/legacy_tryons':
            return self._json({'note': '历史实验 Stage 13/14 试穿图（legacy avatar，非当前 avatar_version，仅 mock 展示交互）', 'items': [
                {'id': 'legacy_slim_tee_jeans', 'label': 'Stage 14 偏瘦 T恤+牛仔裤', 'avatar_version': 'legacy-v9-rb01', 'image': '/data/legacy_demo/slim_tee_jeans.jpg'},
                {'id': 'legacy_full_dress', 'label': 'Stage 14 丰满 连衣裙', 'avatar_version': 'legacy-v9-rb01', 'image': '/data/legacy_demo/full_dress.jpg'}
            ]})
        if p.startswith('/assets/garments/'):
            from urllib.parse import unquote
            fn = unquote(p.split('/assets/garments/')[1])
            for g in list_garments():
                if g['url'] == '/assets/garments/' + fn:
                    # map back to source path
                    full = os.path.join(TRYON_TEST_BASE, g['source'])
                    try:
                        data = open(full, 'rb').read(); self.send_response(200); self.send_header('Content-Type', 'image/jpeg'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data); return
                    except Exception as e: return self._json({'error': str(e)}, 404)
            return self._json({'error': 'not found'}, 404)
        if p.startswith('/api/avatar/'):
            return self._json(get_avatar(p.split('/')[-1]))
        if p == '/api/sample':
            try: return self._json(json.load(open(os.path.join(WEB, 'data', 'sample_fit.json'))))
            except Exception as e: return self._json({'error': str(e)}, 404)
        return super().do_GET()
    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length', '0')); payload = json.loads(self.rfile.read(n) or b'{}')
        except Exception as e: return self._json({'error': 'bad json: ' + str(e)}, 400)
        try:
            p = self.path.split('?')[0]
            if p == '/api/photo_quality': resp = do_quality(payload)
            elif p == '/api/photo_ratios': resp = ratios_from_landmarks(payload)
            elif p == '/api/fit': resp = do_fit(payload)
            elif p == '/api/avatar/save': resp = save_avatar(payload)
            elif p == '/api/tryon/request': resp = tryon_create(payload)
            else: resp = {'error': 'not found'}
        except Exception as e:
            resp = {'error': str(e), 'trace': traceback.format_exc()[-600:]}
        self._json(resp, 200 if 'error' not in resp else 400)

def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f'stage19 research server http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()

if __name__ == '__main__':
    main()
