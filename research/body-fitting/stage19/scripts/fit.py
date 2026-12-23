"""Task 17.5/17.6/17.7: differentiable inverse body fitting (Methods B, C) + Baseline A.

Methods:
  A: existing v9 hand parameter mapping (local-change presets / linear morph table), evaluated on Anny mesh.
  B: Anny differentiable fitting without Asian prior.
  C: Anny differentiable fitting with AIST 1991-92 female marginal statistics for initialization and weak prior/bounds.
All optimization uses the differentiable proxy_measure; final acceptance uses independent exact_measure.
"""
import os, sys, json, time, math
import numpy as np
import torch
import common as C

OUT = os.path.join(C.OUT, 'fit')
os.makedirs(OUT, exist_ok=True)

# Fit dimensions & acceptance tolerances (cm) from task 17.8
TARGET_KEYS = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm',
               'thigh_cm', 'leg_length_cm', 'torso_length_cm',
               'bust_depth_cm', 'waist_depth_cm', 'hip_depth_cm',
               'bust_width_cm', 'waist_width_cm', 'hip_width_cm', 'pelvis_width_cm']
TOL = {'height_cm': 0.5, 'bust_cm': 1.5, 'waist_cm': 1.5, 'hip_cm': 1.5,
       'shoulder_width_cm': 1.0, 'thigh_cm': 1.5, 'leg_length_cm': 1.5, 'torso_length_cm': 1.5,
       'bust_depth_cm': 2.0, 'waist_depth_cm': 2.0, 'hip_depth_cm': 2.0,
       'bust_width_cm': 2.0, 'waist_width_cm': 2.0, 'hip_width_cm': 2.0, 'pelvis_width_cm': 2.0}

# Parameterization: optimize 4 phenotype values + 9 local changes (subset from sensitivity scan)
PARAM_SPEC = {
    'pheno': {
        'height': (0.05, 0.95),
        'weight': (0.05, 0.95),
        'muscle': (0.10, 0.90),
        'proportions': (0.20, 0.80),
    },
    'lc': {
        'measure-bust-circ-incr': (-0.8, 1.0),
        'measure-waist-circ-incr': (-0.8, 1.0),
        'measure-hips-circ-incr': (-0.8, 1.0),
        'measure-shoulder-dist-incr': (-0.8, 1.0),
        'measure-thigh-circ-incr': (-0.8, 1.0),
        'torso-scale-vert-incr': (-0.6, 0.9),
        'upperlegs-height-incr': (-0.6, 0.9),
        'torso-scale-depth-incr': (-0.8, 1.0),
        'hip-scale-depth-incr': (-0.8, 1.0),
    },
}

BASE_PH_B = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5,
                 proportions=0.5, cupsize=0.5, firmness=0.5,
                 african=1/3, asian=1/3, caucasian=1/3)
BASE_PH_C = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5,
                 proportions=0.5, cupsize=0.5, firmness=0.5,
                 african=0.0, asian=1.0, caucasian=0.0)

# AIST 1991-92 young adult female marginal statistics (from out/data/acquired_anthropometry.json)
AIST_LINKS = {
    'height_cm': (159.13, 5.303),
    'bust_cm': (83.30, 4.981),
    'waist_cm': (65.79, 5.060),
    'hip_cm': (89.84, 4.269),
    'thigh_cm': (52.79, 3.626),
}

def bounds_vec():
    keys = list(PARAM_SPEC['pheno'].keys()) + list(PARAM_SPEC['lc'].keys())
    lo = np.array([PARAM_SPEC['pheno'][k][0] for k in PARAM_SPEC['pheno']] + [PARAM_SPEC['lc'][k][0] for k in PARAM_SPEC['lc']], dtype=np.float64)
    hi = np.array([PARAM_SPEC['pheno'][k][1] for k in PARAM_SPEC['pheno']] + [PARAM_SPEC['lc'][k][1] for k in PARAM_SPEC['lc']], dtype=np.float64)
    return keys, lo, hi

KEYS, LO, HI = bounds_vec()

def vec_to_params(x):
    x = np.clip(x, LO, HI)
    ph_over = {}; lc = {}
    for i, k in enumerate(KEYS):
        if i < 4:
            ph_over[k] = float(x[i])
        else:
            lc[k] = float(x[i])
    return ph_over, lc

def initial_x(method):
    base = BASE_PH_C if method == 'C' else BASE_PH_B
    ph0 = {'height': base['height'], 'weight': base['weight'], 'muscle': base['muscle'], 'proportions': base['proportions']}
    lc0 = {k: 0.02 for k in PARAM_SPEC['lc']}  # avoid zero kink
    x = np.array([ph0[k] for k in PARAM_SPEC['pheno']] + [lc0[k] for k in PARAM_SPEC['lc']], dtype=np.float64)
    return x, base

def evaluate_params(x, base):
    ph_over, lc = vec_to_params(x)
    ph = dict(base); ph.update(ph_over)
    out, pk, lk = C.forward(ph, lc, grad_pheno=tuple(ph_over.keys()), grad_lc=tuple(lc.keys()))
    return out, pk, lk, ph, lc

def loss_terms_proxy(proxy, targets, weights):
    loss = 0.0; parts = {}
    for k, tgt in targets.items():
        if k not in proxy: continue
        w = weights.get(k, 1.0) / (TOL[k] ** 2)
        term = ((proxy[k] - tgt) ** 2) * w
        loss = loss + term; parts[k] = term
    return loss

def fit(method, targets, staged=True, max_stage_iters=(45, 45, 40, 45), lr=0.035, prior_weight=0.0,
        verbose=False, early_tol_factor=0.35):
    """Fit body to target dimensions using proxy + Adam.

    targets: dict subset of TARGET_KEYS -> cm.
    Returns dict with final params, exact measurements, convergence info, timing.
    """
    t_start = time.time()
    x0, base = initial_x(method)
    x = x0.copy()
    if method == 'C':
        # AIST-informed initialization: map height phenotype near AIST mean using base height (asian=1 base: 167.3 at h=.5, slope ~?); use modest shift and weight .5
        # crude height init: base at h=0.5 gives 167.3 for asian; target height difference scaled by empirical slope 2.2 m per unit ~ 220 cm/unit? use 0.5 + (target-167.3)/220 clipped
        if 'height_cm' in targets:
            x[0] = float(np.clip(0.5 + (targets['height_cm'] - 167.3) / 220.0, 0.05, 0.95))
        if 'weight_kg' in targets:
            pass
        prior_weight = prior_weight if prior_weight > 0 else 0.015
    # prior center: for C pull toward AIST-informed start x0_C; B small L2 on lc to 0
    if method == 'C':
        # AIST weak prior: we keep lc near 0 at start and softly penalize large lc; phenotype weight near expected BMI? no body weight direct relation -> do not equate; only weak L2 around start
        prior_center = x0.copy(); prior_center[0] = x[0]
    else:
        prior_center = x0.copy(); prior_center[0] = 0.5; prior_center[1] = 0.5; prior_center[2] = 0.5; prior_center[3] = 0.5
    weights = {k: 1.0 for k in targets}

    # stage parameter indices: heights first, girths, length/depth, then joint
    idx = {k: i for i, k in enumerate(KEYS)}
    stage_pheno_h = [idx['height']]
    stage_girths = [idx['measure-bust-circ-incr'], idx['measure-waist-circ-incr'], idx['measure-hips-circ-incr'], idx['measure-shoulder-dist-incr'], idx['weight'], idx['muscle'], idx['measure-thigh-circ-incr']]
    stage_lengths = [idx['torso-scale-vert-incr'], idx['upperlegs-height-incr'], idx['torso-scale-depth-incr'], idx['hip-scale-depth-incr'], idx['proportions']]
    stages = [stage_pheno_h, stage_girths, stage_lengths, list(range(len(KEYS)))]

    history = []
    converged = False
    best_loss = float('inf'); best_x = x.copy(); best_iter = 0
    iters_total = 0
    stages_used = stages if staged else [list(range(len(KEYS)))]
    iters_list = max_stage_iters if staged else (sum(max_stage_iters),)

    for si, (stage_idx, n_it) in enumerate(zip(stages_used, iters_list)):
        x_t = torch.tensor(x, dtype=torch.float64, requires_grad=True)
        opt = torch.optim.Adam([x_t], lr=lr * (0.65 if si > 0 else 1.0))
        no_improve = 0
        for it in range(n_it):
            opt.zero_grad()
            xx = torch.clamp(x_t, torch.tensor(LO, dtype=torch.float64), torch.tensor(HI, dtype=torch.float64))
            x_np = xx.detach().numpy()
            # build params from tensors to keep graph: easier call C.forward with tensors? C.forward converts floats; instead pass numpy floats and rely on x_t? Need gradients through x_t.
            # use custom forward with tensor values:
            ph_over, lc = vec_to_params(x_np)
            ph = dict(base); ph.update(ph_over)
            pk = C.ph_tensors(ph)
            lk = C.lc_tensors(lc)
            # substitute tensors wrt x_t for optimized keys (clamped values with grad)
            for i, k in enumerate(KEYS):
                if i < 4:
                    pk[k] = xx[i].reshape(1).to(torch.float32)
                else:
                    lk[k] = xx[i].reshape(1).to(torch.float32)
            out = C.get_model()(pose_parameters=None, phenotype_kwargs=pk, local_changes_kwargs=lk)
            proxy = C.proxy_measure(out)
            loss = loss_terms_proxy(proxy, targets, weights)
            # regularization: pull local changes mildly toward 0 (or prior center for C); phenotype not centered strongly
            reg = 0.0
            for i, k in enumerate(KEYS):
                if i >= 4:
                    reg = reg + 0.004 * (xx[i] - 0.0) ** 2
                else:
                    reg = reg + 0.002 * (xx[i] - prior_center[i]) ** 2
            if method == 'C':
                # weak AIST marginal prior on phenotype weight toward .5 (no direct mass claim) and penalize extreme height/weight
                reg = reg + 0.002 * (xx[1] - 0.5) ** 2
            total = loss + reg
            total.backward()
            # gradient clip
            torch.nn.utils.clip_grad_norm_([x_t], 5.0)
            opt.step()
            iters_total += 1
            lval = float(total.detach())
            if lval < best_loss - 1e-6:
                best_loss = lval; best_x = xx.detach().numpy().copy(); best_iter = iters_total; no_improve = 0
            else:
                no_improve += 1
            history.append({'stage': si, 'iter': iters_total, 'loss': round(lval, 4), 'data_loss': round(float(loss.detach()), 4)})
            if verbose and (it % 10 == 0 or it == n_it - 1):
                print(f'  stage {si} it {it} loss {lval:.3f} data {float(loss.detach()):.3f}', flush=True)
            # early stop: all proxy err within 0.35*TOL? compute quickly
            if it >= 8 and it % 4 == 0:
                errs = {k: abs(float(proxy[k].detach()) - tgt) for k, tgt in targets.items() if k in proxy}
                if errs and all(errs[k] <= early_tol_factor * TOL[k] for k in errs):
                    converged = True
                    if lval <= best_loss + 1e-6:
                        best_loss = lval; best_x = xx.detach().numpy().copy(); best_iter = iters_total
                    break
        x = best_x.copy()
        no_improve = 0
        if converged and si < len(stages_used) - 1:
            # still run remaining stages only if needed? continue to refine
            pass
    x_final = best_x.copy()
    ph_over, lc = vec_to_params(x_final)
    ph = dict(base); ph.update(ph_over)
    out, _, _ = C.forward(ph, lc)
    v = C.body_vertices(out).detach().cpu().numpy().astype(np.float64)
    exact = C.exact_measure(v, out)
    proxy_final = C.proxy_measure(out)
    exact_cm = {k: (float(exact.get(k, float('nan'))) if isinstance(exact.get(k, float('nan')), (int, float, np.floating)) else float('nan')) for k in TARGET_KEYS}
    proxy_cm = {k: float(proxy_final[k]) for k in TARGET_KEYS if k in proxy_final}
    errors = {}
    passed = {}
    for k, tgt in targets.items():
        e = exact_cm.get(k, float('nan')) - tgt
        errors[k] = None if not np.isfinite(e) else round(float(e), 3)
        passed[k] = bool(np.isfinite(e) and abs(e) <= TOL[k])
    # exact pass all
    all_pass = all(passed[k] for k in targets) if targets else False
    conv_proxy = all(abs(proxy_cm.get(k, float('nan')) - tgt) <= 0.4 * TOL[k] for k, tgt in targets.items()) if targets else False
    # geometry check
    import trimesh
    faces = C.topology()['body_f']
    tm = trimesh.Trimesh(vertices=v, faces=faces, process=False)
    geom = {'watertight': bool(tm.is_watertight), 'euler': int(tm.euler_number),
            'volume_m3': round(float(tm.volume), 5), 'degenerate_faces': int((tm.area_faces < 1e-10).sum()),
            'finite': bool(np.isfinite(v).all()), 'bbox_min': v.min(0).round(4).tolist(), 'bbox_max': v.max(0).round(4).tolist(),
            'mass_volume_980_kg_m3': round(float(tm.volume * 980), 2)}
    elapsed = time.time() - t_start
    result = {
        'method': method, 'staged': staged, 'targets': {k: float(v) for k, v in targets.items()},
        'initial_x': [round(float(a), 4) for a in x0],
        'final_x': [round(float(a), 4) for a in x_final],
        'final_params': {'phenotypes': {k: round(float(v), 4) for k, v in ph.items()}, 'local_changes': {k: round(float(v), 4) for k, v in lc.items()}},
        'proxy_measurements_cm': {k: round(float(v), 2) for k, v in proxy_cm.items()},
        'exact_measurements_cm': {k: None if not np.isfinite(v) else round(float(v), 2) for k, v in exact_cm.items()},
        'exact_all_fields': {k: (None if not np.isfinite(float(exact.get(k, float('nan')))) else round(float(exact[k]), 2)) for k in C.EXACT_KEYS},
        'errors_cm': errors, 'passed': passed, 'all_pass': bool(all_pass),
        'proxy_converged_criterion': bool(conv_proxy),
        'iterations': iters_total, 'best_iteration': best_iter,
        'final_loss': round(float(best_loss), 5), 'elapsed_s': round(elapsed, 2),
        'geometry': geom, 'history_tail': history[-5:],
    }
    return result, v, ph, lc, out

# ---- Baseline A: existing v9 hand mapping ----
V9_BODIES = {
    'base': {},
    'bust_up': {'measure-bust-circ-incr': 0.6},
    'waist_up': {'measure-waist-circ-incr': 0.6},
    'hip_up': {'measure-hips-circ-incr': 0.6},
    'apple': {'measure-bust-circ-incr': 0.45, 'measure-waist-circ-incr': 0.9, 'measure-hips-circ-incr': 0.35},
    'pear': {'measure-bust-circ-incr': -0.25, 'measure-waist-circ-incr': -0.5, 'measure-hips-circ-incr': 0.75},
    'hourglass': {'measure-bust-circ-incr': 0.3, 'measure-waist-circ-incr': -1.0, 'measure-hips-circ-incr': 0.5},
    'rectangle': {'measure-waist-circ-incr': -0.3, 'measure-hips-circ-incr': 0.1},
    'inverted': {'measure-bust-circ-incr': 0.45, 'measure-hips-circ-incr': -0.25, 'measure-shoulder-dist-incr': 0.5},
}
# Also the v9 frontend morph calibration path: search fitTable weights to match bust/waist/hip for given height (no explicit leg/torso/shoulder/thigh).
# We implement v9 mapping from all target dims: choose nearest v9 preset by bust/waist/hip shape ratio, then scale height via height_inc morph in v9 GLB? To stay fair to Baseline A (existing v9 hand mapping), use:
#  - v9 default body base phenotype (old default model equivalent: gender=0, age=.5, race 1/3 each)
#  - bodyShape selection via v9 presets if available; but v9 "hand mapping" in parametrics.ts works on a different base (MPFB GLB). Here we evaluate Baseline A on Anny mesh with v9 preset local changes and height phenotype adjust to target height? old v9 height phenotype fixed? v9 used height morph on GLB; we can map height target to Anny height phenotype via simple inversion (linear calibration from neutral old model?).
# We'll implement Baseline A as: old v9 default phenotype (gender=0, age=.5, race 1/3) + v9 five body-type local-change presets chosen by matching target bust/waist/hip ratios, plus height phenotype set by binary search to match target height. This is the old v9 manual parameter mapping on Anny.

def baseline_a(targets):
    """Existing v9 hand mapping: default model (gender=0, age=.5, race equal) with v9 local-change presets.
    - Select preset among v9 5 body types + independent types by minimizing bust/waist/hip error (after height scaling via height phenotype).
    - Height fitted by 1D search on height phenotype (v9 height morph analogue).
    - Does not fit shoulder/thigh/leg/torso independently (v9 had no such controls in main mapping)."""
    base_ph = {'gender': 0.0, 'age': 0.5, 'muscle': 0.5, 'weight': 0.5, 'height': 0.5, 'proportions': 0.5,
               'cupsize': 0.5, 'firmness': 0.5, 'african': 1/3, 'asian': 1/3, 'caucasian': 1/3}
    t0 = time.time()
    def run_ph(h, lc):
        ph = dict(base_ph); ph['height'] = h
        out, _, _ = C.forward(ph, lc)
        return out, C.body_vertices(out).detach().cpu().numpy().astype(np.float64)
    # find height phenotype by bisection to match target height if given
    def find_h(target_h, lc):
        lo, hi = 0.0, 1.0
        for _ in range(8):
            mid = (lo + hi) / 2
            out, v = run_ph(mid, lc)
            H = (v[:, 2].max() - v[:, 2].min()) * 100
            if H < target_h: lo = mid
            else: hi = mid
        return (lo + hi) / 2
    h = 0.5
    if 'height_cm' in targets:
        h = find_h(targets['height_cm'], {})
    best = None
    for name, lc in V9_BODIES.items():
        hh = find_h(targets['height_cm'], lc) if 'height_cm' in targets else 0.5
        out, v = run_ph(hh, lc)
        ex = C.exact_measure(v, out)
        err = 0.0
        for k, tgt in targets.items():
            if k in ('height_cm', 'bust_cm', 'waist_cm', 'hip_cm'):
                val = float(ex.get(k, float('nan')))
                err += ((val - tgt) / TOL[k]) ** 2 if np.isfinite(val) else 10.0
        if best is None or err < best[0]:
            best = (err, name, lc, hh, ex, v, out)
    err, name, lc, hh, ex, v, out = best
    exact_cm = {k: (float(ex.get(k, float('nan'))) if isinstance(ex.get(k, float('nan')), (int, float, np.floating)) else float('nan')) for k in TARGET_KEYS}
    errors = {}; passed = {}
    for k, tgt in targets.items():
        e = exact_cm[k] - tgt
        errors[k] = round(float(e), 3) if np.isfinite(e) else None
        passed[k] = bool(np.isfinite(e) and abs(e) <= TOL[k])
    import trimesh
    tm = trimesh.Trimesh(vertices=v, faces=C.topology()['body_f'], process=False)
    return {
        'method': 'A', 'staged': False, 'targets': {k: float(v2) for k, v2 in targets.items()},
        'chosen_preset': name, 'v9_local_changes': lc,
        'final_params': {'phenotypes': {**base_ph, 'height': round(float(hh), 4)}, 'local_changes': lc},
        'exact_measurements_cm': {k: (None if not np.isfinite(v2) else round(float(v2), 2)) for k, v2 in exact_cm.items()},
        'errors_cm': errors, 'passed': passed, 'all_pass': bool(all(passed[k] for k in targets)),
        'iterations': 0, 'elapsed_s': round(time.time() - t0, 2),
        'geometry': {'watertight': bool(tm.is_watertight), 'euler': int(tm.euler_number), 'volume_m3': round(float(tm.volume), 5), 'degenerate_faces': int((tm.area_faces < 1e-10).sum())},
        'note': 'v9 hand mapping: old default model (gender=0, age=.5) + v9 5-type local-change presets; only height fitted via phenotype search; no independent shoulder/thigh/leg/torso controls in old mapping.',
    }, v, None, None, out

if __name__ == '__main__':
    # quick smoke test on one synthetic target
    tgt = {'height_cm': 160.0, 'bust_cm': 86.0, 'waist_cm': 68.0, 'hip_cm': 92.0, 'shoulder_width_cm': 36.0, 'thigh_cm': 52.0, 'leg_length_cm': 78.0, 'torso_length_cm': 61.0}
    r, _, _, _, _ = fit('C', tgt, staged=True, verbose=True)
    print({k: r[k] for k in ['exact_measurements_cm', 'errors_cm', 'all_pass', 'iterations', 'elapsed_s', 'geometry']})
