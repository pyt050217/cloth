"""Local research-only server for the Stage 17 interactive body fitting page.

Runs only on 127.0.0.1 (not deployed, not part of production site). No database.
Usage: PYTHONPATH=scripts python scripts/research_server.py [port]
API:
  GET  /                      -> web/index.html
  GET  /data/sample_fit.json  -> precomputed overview sample
  POST /api/fit  {height_cm, weight_kg?, bust_cm?, waist_cm?, hip_cm?, shoulder_width_cm?, thigh_cm?, leg_length_cm?, torso_length_cm?, method?}
       -> runs Method C (or B) fitting + Baseline A for comparison; returns mesh vertices (base64 float32), dims, errors, timing.
"""
import os, sys, json, time, base64, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import numpy as np
import common as C
import fit as F

ROOT = C.ROOT
WEB = os.path.join(ROOT, 'web')
CACHE = {}
LOCK = threading.Lock()

def mesh_b64(v):
    vv = np.array(v, dtype=np.float32).copy(); vv[:, 2] -= vv[:, 2].min()
    return base64.b64encode(vv.tobytes()).decode('ascii')

def faces_b64():
    f = C.topology()['body_f'].astype(np.int32)
    return base64.b64encode(f.tobytes()).decode('ascii')

def clean_targets(body):
    keys = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']
    tgt = {}
    for k in keys:
        v = body.get(k)
        if v is None: continue
        try: v = float(v)
        except Exception: continue
        if v > 0: tgt[k] = v
    return tgt

def do_fit(payload):
    tgt = clean_targets(payload)
    method = payload.get('method', 'C')
    if method not in ('B', 'C'): method = 'C'
    ck = json.dumps({'t': tgt, 'm': method}, sort_keys=True)
    with LOCK:
        if ck in CACHE: return CACHE[ck]
    if not tgt:
        return {'error': '请至少填写身高或一个围度参数'}
    t0 = time.time()
    try:
        resC, vC, ph, lc, out = F.fit(method, tgt, staged=True, max_stage_iters=(25, 25, 20, 25))
    except Exception as e:
        return {'error': '拟合失败: ' + str(e)}
    try:
        resA, vA, _, _, _ = F.baseline_a(tgt)
    except Exception as e:
        resA = {'error': str(e)}
    all_fields = {k: resC['exact_measurements_cm'].get(k, resC['exact_all_fields'].get(k)) for k in
                  ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm',
                   'bust_depth_cm', 'waist_depth_cm', 'hip_depth_cm']}
    base_fields = {k: resA.get('exact_measurements_cm', {}).get(k) for k in ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm']} if 'error' not in resA else None
    provided = list(tgt.keys())
    estimated = [k for k in ['bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'leg_length_cm', 'torso_length_cm'] if k not in tgt]
    resp = {
        'ok': True, 'method': method, 'targets': tgt, 'provided_fields': provided, 'estimated_fields': estimated,
        'weight_note': '用户体重仅作为辅助/初始化参考，不与 Anny weight phenotype 等同',
        'fit': {
            'method': resC['method'], 'staged': resC['staged'],
            'final_params': resC['final_params'],
            'exact_measurements_cm': resC['exact_measurements_cm'],
            'all_fields_cm': all_fields,
            'errors_cm': resC['errors_cm'], 'passed': resC['passed'], 'all_pass': resC['all_pass'],
            'iterations': resC['iterations'], 'elapsed_s': resC['elapsed_s'],
            'proxy_converged_criterion': resC['proxy_converged_criterion'],
            'geometry': resC['geometry'],
            'targets': resC['targets'],
        },
        'baseline_v9': None if base_fields is None else {
            'chosen_preset': resA['chosen_preset'], 'exact_measurements_cm': base_fields,
            'errors_cm': resA['errors_cm'], 'all_pass': resA['all_pass'], 'elapsed_s': resA['elapsed_s'],
        },
        'mesh_b64': mesh_b64(vC), 'vertex_count': int(len(vC)),
        'baseline_mesh_b64': None if base_fields is None else mesh_b64(vA),
        'faces_b64': faces_b64(), 'total_elapsed_s': round(time.time() - t0, 2),
        'boundary': '研究用本地实验页面；未上线正式网站；拟合基于 Anny 合成网格，不是医学级人体测量；缺失参数为估计值。',
    }
    # cache (strip mesh? keep small cache of metadata only)
    with LOCK:
        if len(CACHE) < 12: CACHE[ck] = resp
    return resp

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)
    def log_message(self, fmt, *args):
        pass
    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == '/api/health':
            return self._send_json({'ok': True})
        if self.path.startswith('/api/mesh/'):
            parts = self.path.split('/')
            if len(parts) >= 5:
                cid, meth = parts[3], parts[4]
                p = os.path.join(C.OUT, 'matrix', 'meshes', f'{cid}_{meth}.npy')
                if os.path.exists(p):
                    v = np.load(p)
                    return self._send_json({'ok': True, 'mesh_b64': mesh_b64(v), 'faces_b64': faces_b64()})
            return self._send_json({'error': 'mesh not found'}, 404)
        if self.path.startswith('/api/sample'):
            try:
                data = json.load(open(os.path.join(WEB, 'data', 'sample_fit.json')))
                return self._send_json(data)
            except Exception as e:
                return self._send_json({'error': str(e)}, 404)
        return super().do_GET()
    def do_POST(self):
        if self.path == '/api/fit':
            try:
                n = int(self.headers.get('Content-Length', '0'))
                payload = json.loads(self.rfile.read(n) or b'{}')
            except Exception as e:
                return self._send_json({'error': 'bad json: ' + str(e)}, 400)
            try:
                resp = do_fit(payload)
            except Exception as e:
                resp = {'error': 'server error: ' + str(e)}
            return self._send_json(resp, 200 if 'error' not in resp else 400)
        return self._send_json({'error': 'not found'}, 404)

def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f'research server on http://127.0.0.1:{port} (local only)', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()

if __name__ == '__main__':
    main()
