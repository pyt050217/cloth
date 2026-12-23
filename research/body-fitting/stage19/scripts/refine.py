"""Stage 18.1: bust measurement refinement + exact-measurement local fine-tune.

Part 1: proxy-vs-exact discrepancy diagnosis after unification (bust band 0.670..0.775,
        same level grid exact/proxy, support beta tuning).
Part 2: after proxy optimization (staged), a short coordinate/pattern search using the
        independent exact measurement refines provided targets. Test on M2_h168 and
        regression on previously passed cases.
"""
import os, sys, json, time, math
import numpy as np
import common as C
import fit as F

OUT = os.path.join(C.OUT, 'refine')
os.makedirs(OUT, exist_ok=True)

def loss_exact(x, base, targets):
    x = np.clip(x, F.LO, F.HI)
    ph_over, lc = F.vec_to_params(x)
    ph = dict(base); ph.update(ph_over)
    out, _, _ = C.forward(ph, lc)
    v = C.body_vertices(out).detach().cpu().numpy().astype(np.float64)
    ex = C.exact_measure(v, out)
    val = 0.0; errs = {}
    for k, t in targets.items():
        e = float(ex.get(k, float('nan'))) - t
        errs[k] = e
        tol = F.TOL[k]
        val += (e / tol) ** 2 if np.isfinite(e) else 100.0
    # small regularization on lc and phenotype distance from current
    return val, ex, v, errs

def exact_refine(x0, base, targets, rounds=2, step0=0.08, max_evals=90, tol_factor=0.25, verbose=False):
    """Coordinate pattern search on exact_measure objective. Returns best x and history."""
    x = np.array(x0, dtype=np.float64).copy()
    best, ex, v, errs = loss_exact(x, base, targets)
    evals = 1
    hist = [dict(round=0, loss=round(best, 4), step=step0)]
    active = list(range(len(F.KEYS)))
    for r in range(rounds):
        step = step0 / (2 ** r)
        improved_any = False
        for i in active:
            for sgn in (1.0, -1.0):
                if evals >= max_evals: break
                cand = x.copy(); cand[i] = np.clip(x[i] + sgn * step, F.LO[i], F.HI[i])
                if abs(cand[i] - x[i]) < 1e-9: continue
                l, ex2, v2, errs2 = loss_exact(cand, base, targets)
                evals += 1
                if l < best - 1e-6:
                    x = cand; best = l; ex = ex2; v = v2; errs = errs2; improved_any = True
                    break
            if evals >= max_evals: break
        hist.append(dict(round=r + 1, loss=round(best, 4), step=step, evals=evals))
        # stopping: all target errors within tol_factor*TOL
        if all(abs(errs[k]) <= tol_factor * F.TOL[k] for k in targets):
            break
        if not improved_any and r >= 1:
            break
    return x, ex, v, errs, best, evals, hist

# ---------- Part 1: proxy vs exact evaluation over varied params ----------
def part1():
    rng = np.random.RandomState(23)
    base = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5,
                cupsize=0.5, firmness=0.5, african=1/3, asian=1/3, caucasian=1/3)
    tests = []
    # broad varied configurations: phenotypes + local changes
    for name, ph, lc in [
        ('base', {}, {}),
        ('height0.4', {'height': 0.4}, {}),
        ('height0.6', {'height': 0.6}, {}),
        ('height0.7', {'height': 0.7}, {}),
        ('height0.35', {'height': 0.35}, {}),
        ('weight0.1', {'weight': 0.1}, {}),
        ('weight0.9', {'weight': 0.9}, {}),
        ('muscle0.1', {'muscle': 0.1}, {}),
        ('muscle0.9', {'muscle': 0.9}, {}),
        ('cup1', {'cupsize': 1.0}, {}),
        ('cup0', {'cupsize': 0.0}, {}),
        ('proportions0.1', {'proportions': 0.1}, {}),
        ('asian1', {'asian': 1.0, 'caucasian': 0.0, 'african': 0.0}, {}),
        ('caucasian1', {'asian': 0.0, 'caucasian': 1.0, 'african': 0.0}, {}),
        ('bust+0.8', {}, {'measure-bust-circ-incr': 0.8}),
        ('bust-0.5', {}, {'measure-bust-circ-incr': -0.5}),
        ('waist+0.8', {}, {'measure-waist-circ-incr': 0.8}),
        ('hips+0.8', {}, {'measure-hips-circ-incr': 0.8}),
        ('torso-depth+0.8', {}, {'torso-scale-depth-incr': 0.8}),
        ('hip-depth+0.8', {}, {'hip-scale-depth-incr': 0.8}),
        ('comboA', {'height': 0.6, 'weight': 0.3}, {'measure-bust-circ-incr': 0.4, 'measure-waist-circ-incr': -0.3, 'measure-hips-circ-incr': 0.4}),
        ('comboB', {'height': 0.35, 'weight': 0.8, 'muscle': 0.3}, {'measure-bust-circ-incr': -0.3, 'torso-scale-depth-incr': 0.5}),
    ]:
        p = dict(base); p.update(ph)
        o, _, _ = C.forward(p, lc)
        v = C.body_vertices(o).detach().numpy().astype(np.float64)
        ex = C.exact_measure(v, o); px = C.proxy_measure(o)
        row = {'name': name, 'ph': ph, 'lc': lc, 'bust_frac': ex.get('_bust_frac'), 'waist_frac': ex.get('_waist_frac'), 'hip_frac': ex.get('_hip_frac')}
        for k in ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'bust_width_cm', 'bust_depth_cm', 'waist_width_cm', 'waist_depth_cm', 'hip_width_cm', 'hip_depth_cm']:
            e = float(ex.get(k, float('nan'))); pr = float(px.get(k, float('nan')))
            row[k] = {'exact': round(e, 2), 'proxy': round(pr, 2), 'diff': round(pr - e, 2)}
        row['contour_cm'] = {k: round(float(ex.get(k, float('nan'))), 2) for k in ['bust_contour_cm', 'waist_contour_cm', 'hip_contour_cm']}
        row['hull_minus_contour'] = {k.replace('_contour_cm', ''): round(float(ex.get(k.replace('_contour_cm', '_cm'), float('nan')) - ex.get(k, float('nan'))), 2) for k in ['bust_contour_cm', 'waist_contour_cm', 'hip_contour_cm']}
        tests.append(row)
    maxdiff = {}
    for k in ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm', 'thigh_cm', 'bust_width_cm', 'bust_depth_cm', 'waist_width_cm', 'waist_depth_cm', 'hip_width_cm', 'hip_depth_cm']:
        diffs = [abs(t[k]['diff']) for t in tests if np.isfinite(t[k]['diff'])]
        maxdiff[k] = round(max(diffs), 2) if diffs else None
    worst = sorted(tests, key=lambda t: -abs(t['bust_cm']['diff']))[:5]
    out = {'n_cases': len(tests), 'max_abs_diff_cm': maxdiff, 'worst_bust_cases': [{'name': t['name'], 'bust': t['bust_cm'], 'frac': t['bust_frac']} for t in worst],
           'cases': tests,
           'note': 'Stage 18.1: exact and proxy now use identical level grid (BUST_LEVELS 0.670..0.775 step 0.005; WAIST 0.570..0.660; HIP 0.470..0.560) and same torso geometric filter; residual difference is support-function smoothing (beta=1500) vs scipy hull, ~0.2-0.5 cm. bust_contour_cm is the true closed-section polyline length; convex hull overestimates bust contour by ~1.5 cm at the upper bust/axillary level, concentrated near arm/axilla fold; hull remains the consistent tape-like outer bound used for fitting/acceptance.'}
    json.dump(out, open(os.path.join(OUT, 'bust_proxy_exact_check.json'), 'w'), ensure_ascii=False, indent=1)
    print('part1 maxdiff', maxdiff)
    print('worst', [(w['name'], w['bust_cm']['exact'], w['bust_cm']['proxy'], w['bust_cm']['diff'], w['bust_frac']) for w in worst])
    print('contour hull delta base', tests[0]['hull_minus_contour'])
    return out

# ---------- Part 2: exact refine experiments ----------
def part2():
    rows = [json.loads(l) for l in open(os.path.join(C.OUT, 'matrix', 'matrix_results.jsonl'))]
    by = {r['case']['id']: r for r in rows}
    cases = ['M2_h168', 'M1_a_hourglass', 'M2_h160', 'M5_bust_plus6', 'M7_apple', 'M8_height_waist', 'R_aist_mean_marginals', 'M5_hip_plus6', 'M1_c_pear']
    results = []
    for cid in cases:
        rec = by[cid]; targets = rec['case']['targets']; runC = rec['runs']['C']
        x0 = np.array(runC['final_x'], dtype=np.float64)
        base = F.BASE_PH_C
        t0 = time.time()
        x1, ex1, v1, errs1, loss1, evals, hist = exact_refine(x0, base, targets, rounds=3, step0=0.10, max_evals=110)
        dt = time.time() - t0
        ph_over, lc = F.vec_to_params(x1)
        ph = dict(base); ph.update(ph_over)
        passed = {k: bool(abs(errs1[k]) <= F.TOL[k]) for k in targets}
        result = {
            'case': cid, 'targets': targets, 'source_type': rec['case']['source_type'],
            'before_errors_cm': runC['errors_cm'], 'before_all_pass': runC['all_pass'],
            'after_errors_cm': {k: round(float(v), 3) for k, v in errs1.items()},
            'after_all_pass': all(passed.values()), 'after_passed': passed,
            'exact_after': {k: (None if not np.isfinite(float(ex1.get(k, float('nan')))) else round(float(ex1[k]), 2)) for k in C.EXACT_KEYS},
            'exact_before': runC['exact_measurements_cm'],
            'final_x_before': [round(float(a), 4) for a in x0],
            'final_x_after': [round(float(a), 4) for a in x1],
            'evals': evals, 'elapsed_s': round(dt, 2), 'history': hist,
            'final_params': {'phenotypes': {k: round(float(v), 4) for k, v in ph.items()}, 'local_changes': {k: round(float(v), 4) for k, v in lc.items()}},
        }
        import trimesh
        tm = trimesh.Trimesh(vertices=v1, faces=C.topology()['body_f'], process=False)
        result['geometry'] = {'watertight': bool(tm.is_watertight), 'euler': int(tm.euler_number), 'volume_m3': round(float(tm.volume), 5), 'degenerate_faces': int((tm.area_faces < 1e-10).sum())}
        np.save(os.path.join(OUT, f'{cid}_refined.npy'), v1.astype(np.float32))
        results.append(result)
        print(cid, 'before', runC['all_pass'], 'after', result['after_all_pass'], 'errs', result['after_errors_cm'], 'evals', evals, '%.1fs' % dt, flush=True)
    json.dump(results, open(os.path.join(OUT, 'exact_refine_results.json'), 'w'), ensure_ascii=False, indent=1)
    return results

if __name__ == '__main__':
    which = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if which in ('all', '1'): part1()
    if which in ('all', '2'): part2()
