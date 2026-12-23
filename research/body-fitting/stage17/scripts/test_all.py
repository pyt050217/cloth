"""Minimal reproducibility tests for Stage 17 research code."""
import os, sys, json
import numpy as np
import common as C
import fit as F

def main():
    checks = []
    # 1. determinism: same params -> identical vertices
    ph = dict(gender=1.0, age=2/3, asian=1/3, caucasian=1/3, african=1/3)
    o1, _, _ = C.forward(ph, {'measure-waist-circ-incr': 0.2})
    o2, _, _ = C.forward(ph, {'measure-waist-circ-incr': 0.2})
    v1 = C.body_vertices(o1).detach().numpy(); v2 = C.body_vertices(o2).detach().numpy()
    checks.append(('deterministic_vertices', bool(np.abs(v1 - v2).max() == 0)))
    # 2. waist lc increases waist measurement monotonically (on exact)
    e0 = C.exact_measure(v1, o1); e1 = C.exact_measure(C.body_vertices(C.forward(ph, {'measure-waist-circ-incr': 0.6})[0]).detach().numpy(), None)
    checks.append(('waist_lc_increases_waist', bool(e1['waist_cm'] > e0['waist_cm'])))
    # 3. proxy vs exact agreement under 2.5 cm for main girths on base
    px = C.proxy_measure(o1)
    diffs = {k: abs(float(px[k]) - float(e0[k])) for k in ['bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm']}
    checks.append(('proxy_exact_within_2.5cm', bool(max(diffs.values()) < 2.5)))
    # 4. watertight body mesh
    import trimesh
    tm = trimesh.Trimesh(vertices=v1, faces=C.topology()['body_f'], process=False)
    checks.append(('body_watertight', bool(tm.is_watertight and tm.euler_number == 2)))
    # 5. unit consistency height
    checks.append(('height_units', bool(abs((v1[:,2].max()-v1[:,2].min())*100 - e0['height_cm']) < 1e-6)))
    ok = all(c[1] for c in checks)
    print(json.dumps({'ok': ok, 'checks': checks}, ensure_ascii=False))
    json.dump({'ok': ok, 'checks': checks, 'diffs_proxy_exact': diffs}, open(os.path.join(C.OUT, 'test_results.json'), 'w'), ensure_ascii=False, indent=1)
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
