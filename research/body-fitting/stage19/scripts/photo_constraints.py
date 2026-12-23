"""Stage 18.3: photo proportion constraints prototype and synthetic validation (A/B/C)."""
import os, sys, json, time
import numpy as np
import torch
torch.set_num_threads(int(os.environ.get('TORCH_THREADS','2')))
from PIL import Image, ImageDraw
import common as C
import fit as F

OUT = os.path.join(C.OUT, 'photo'); os.makedirs(OUT, exist_ok=True)
T = C.topology(); FACES = T['body_f']

def render_mask(v, faces, view='front', RH=800, A=1.6):
    """Synthetic orthographic silhouette mask (body-only, A-pose)."""
    v = np.asarray(v, dtype=float)
    if view == 'front':
        hx = v[:, 0]
    else:
        hx = v[:, 1]
    zmin, zmax = v[:, 2].min(), v[:, 2].max(); H = zmax - zmin
    sc = RH / H
    RW = int((hx.max() - hx.min()) * sc) + 60
    img = Image.new('L', (RW, RH), 0); dr = ImageDraw.Draw(img)
    px = (hx - hx.min()) * sc + 30; py = RH - 1 - (v[:, 2] - zmin) * sc
    for a, b, c in faces:
        dr.polygon([(px[a], py[a]), (px[b], py[b]), (px[c], py[c])], fill=255)
    return np.array(img) > 127

def runs_row(mask_row):
    xs = np.nonzero(mask_row)[0]
    if len(xs) == 0: return []
    runs = []; s = xs[0]; prev = xs[0]
    for x in xs[1:]:
        if x != prev + 1:
            runs.append((int(s), int(prev))); s = x
        prev = x
    runs.append((int(s), int(prev)))
    return runs

def extract_ratios(mask):
    rows = np.nonzero(mask.any(1))[0]
    top, bot = int(rows.min()), int(rows.max()); Hpx = bot - top + 1
    cols = np.nonzero(mask.any(0))[0]; cx = float(np.median(cols))
    def center_run(f):
        r = int(round(bot - f * (Hpx - 1)))
        if r < 0 or r >= mask.shape[0]: return None
        runs = runs_row(mask[r])
        if not runs: return None
        cand = [ru for ru in runs if ru[0] <= cx <= ru[1]]
        if not cand:
            cand = [min(runs, key=lambda ru: abs((ru[0] + ru[1]) / 2 - cx))]
        ru = cand[0]
        return ru[1] - ru[0] + 1
    def total_run_width(f):
        r = int(round(bot - f * (Hpx - 1)))
        if r < 0 or r >= mask.shape[0]: return None
        runs = runs_row(mask[r])
        if not runs: return None
        return max(ru[1] for ru in runs) - min(ru[0] for ru in runs) + 1
    waist_rows = [(float(f), center_run(f)) for f in np.arange(0.56, 0.665, 0.005)]
    hip_rows = [(float(f), center_run(f)) for f in np.arange(0.45, 0.56, 0.005)]
    waist_rows = [(f, w) for f, w in waist_rows if w]; hip_rows = [(f, w) for f, w in hip_rows if w]
    f_w, w_w = min(waist_rows, key=lambda t: t[1])
    f_h, w_h = max(hip_rows, key=lambda t: t[1])
    w_c = center_run(0.68); w_ch = total_run_width(0.71)
    # chest width at 0.72: center run excludes arms (arms separated below 0.74)
    def n_big_runs(f):
        r = int(round(bot - f * (Hpx - 1)))
        runs = runs_row(mask[r])
        return sum(1 for ru in runs if (ru[1] - ru[0] + 1) > 0.06 * Hpx)
    crotch_f = None
    for f in np.arange(0.50, 0.30, -0.005):
        if n_big_runs(float(f)) >= 2:
            crotch_f = float(f); break
    shoulder_f = None
    for f in np.arange(0.95, 0.70, -0.005):
        w = total_run_width(float(f))
        if w is not None and w > 0.22 * Hpx:
            shoulder_f = float(f); break
    return {
        'H_px': Hpx,
        'waist_level_frac': round(float(f_w), 3), 'waist_width_px': int(w_w),
        'hip_level_frac': round(float(f_h), 3), 'hip_width_px': int(w_h),
        'waist_to_hip_width_ratio': round(float(w_w / w_h), 4),
        'hip_width_to_height': round(float(w_h / Hpx), 4),
        'chest68_width_to_height': round(float(w_c / Hpx), 4) if w_c else None,
        'chest71_total_width_to_height': round(float(w_ch / Hpx), 4) if w_ch else None,
        'chest68_to_hip_ratio': round(float(w_c / w_h), 4) if w_c else None,
        'leg_fraction_silhouette': round(crotch_f, 4) if crotch_f is not None else None,
        'shoulder_top_fraction': round(shoulder_f, 4) if shoulder_f is not None else None,
    }

def side_ratios(v, faces):
    m = render_mask(v, faces, 'side', RH=800)
    rows = np.nonzero(m.any(1))[0]; top, bot = int(rows.min()), int(rows.max()); Hpx = bot - top + 1
    def depth_at(f):
        r = int(round(bot - f * (Hpx - 1)))
        xs = np.nonzero(m[r])[0]
        return int(xs.max() - xs.min() + 1) if len(xs) else None
    out = {}
    for name, lo, hi in [('bust', 0.66, 0.74), ('waist', 0.57, 0.66), ('hip', 0.46, 0.56)]:
        vals = [(f, depth_at(f)) for f in np.arange(lo, hi, 0.005)]; vals = [(f, w) for f, w in vals if w]
        if name == 'waist':
            f0, w0 = min(vals, key=lambda t: t[1])
        else:
            f0, w0 = max(vals, key=lambda t: t[1])
        out[name + '_depth_to_height'] = round(float(w0 / Hpx), 4)
    return out

# -------- fitting with optional photo ratio loss --------
def fit_photo(method, targets, ratios=None, side=None, staged=True, max_stage_iters=(25, 25, 20, 25), lr=0.035):
    """method: 'A' (height+weight stat prior only), 'B' (user girths), 'C' (user girths + photo ratio constraints)."""
    t0 = time.time()
    x0, base = F.initial_x('C')
    if method == 'A':
        base = F.BASE_PH_C
    x = x0.copy()
    if 'height_cm' in targets:
        x[0] = float(np.clip(0.5 + (targets['height_cm'] - 167.3) / 220.0, 0.05, 0.95))
    idx = {k: i for i, k in enumerate(F.KEYS)}
    stages = [[idx['height']],
              [idx['measure-bust-circ-incr'], idx['measure-waist-circ-incr'], idx['measure-hips-circ-incr'], idx['measure-shoulder-dist-incr'], idx['weight'], idx['muscle'], idx['measure-thigh-circ-incr']],
              [idx['torso-scale-vert-incr'], idx['upperlegs-height-incr'], idx['torso-scale-depth-incr'], idx['hip-scale-depth-incr'], idx['proportions']],
              list(range(len(F.KEYS)))]
    if not staged: stages = [stages[-1]]; max_stage_iters = (sum(max_stage_iters),)
    use_ratios = method == 'C' and ratios is not None
    best_loss = float('inf'); best_x = x.copy(); iters = 0
    for si, (stage_idx, n_it) in enumerate(zip(stages, max_stage_iters)):
        x_t = torch.tensor(x, dtype=torch.float64, requires_grad=True)
        opt = torch.optim.Adam([x_t], lr=lr * (0.65 if si > 0 else 1.0))
        for it in range(n_it):
            opt.zero_grad()
            xx = torch.clamp(x_t, torch.tensor(F.LO, dtype=torch.float64), torch.tensor(F.HI, dtype=torch.float64))
            ph_over, lc = F.vec_to_params(xx.detach().numpy())
            ph = dict(base); ph.update(ph_over)
            pk = C.ph_tensors(ph); lk = C.lc_tensors(lc)
            for i, k in enumerate(F.KEYS):
                if i < 4: pk[k] = xx[i].reshape(1).to(torch.float32)
                else: lk[k] = xx[i].reshape(1).to(torch.float32)
            out = C.get_model()(pose_parameters=None, phenotype_kwargs=pk, local_changes_kwargs=lk)
            proxy = C.proxy_measure(out)
            loss = 0.0
            for k, tgt in targets.items():
                if k in proxy:
                    loss = loss + ((proxy[k] - tgt) ** 2) / (F.TOL[k] ** 2)
            reg = sum(0.004 * (xx[i] ** 2) if i >= 4 else 0.002 * (xx[i] - 0.5) ** 2 for i in range(len(F.KEYS)))
            if method in ('A', 'C'):
                reg = reg + 0.002 * (xx[1] - 0.5) ** 2
            if use_ratios:
                # ratio terms using proxy widths and heights
                if 'waist_to_hip_width_ratio' in ratios and 'waist_width_cm' in proxy and 'hip_width_cm' in proxy:
                    r = proxy['waist_width_cm'] / proxy['hip_width_cm']
                    loss = loss + ((r - ratios['waist_to_hip_width_ratio']) / 0.04) ** 2
                if 'hip_width_to_height' in ratios and 'hip_width_cm' in proxy:
                    r = proxy['hip_width_cm'] / proxy['height_cm']
                    loss = loss + ((r - ratios['hip_width_to_height']) / 0.015) ** 2
                if 'chest68_width_to_height' in ratios and 'bust_width_cm' in proxy:
                    r = proxy['bust_width_cm'] / proxy['height_cm']
                    loss = loss + ((r - ratios['chest68_width_to_height']) / 0.02) ** 2
                if 'leg_fraction_silhouette' in ratios and 'leg_length_cm' in proxy:
                    r = proxy['leg_length_cm'] / proxy['height_cm']
                    loss = loss + ((r - ratios['leg_fraction_silhouette']) / 0.015) ** 2
                if side is not None:
                    if 'waist_depth_to_height' in side and 'waist_depth_cm' in proxy:
                        loss = loss + ((proxy['waist_depth_cm'] / proxy['height_cm'] - side['waist_depth_to_height']) / 0.02) ** 2
                    if 'hip_depth_to_height' in side and 'hip_depth_cm' in proxy:
                        loss = loss + ((proxy['hip_depth_cm'] / proxy['height_cm'] - side['hip_depth_to_height']) / 0.02) ** 2
            total = loss + reg
            total.backward()
            torch.nn.utils.clip_grad_norm_([x_t], 5.0); opt.step(); iters += 1
            lv = float(total.detach())
            if lv < best_loss - 1e-5:
                best_loss = lv; best_x = xx.detach().numpy().copy()
        x = best_x.copy()
    ph_over, lc = F.vec_to_params(best_x)
    ph = dict(base); ph.update(ph_over)
    out, _, _ = C.forward(ph, lc)
    v = C.body_vertices(out).detach().cpu().numpy().astype(np.float64)
    ex = C.exact_measure(v, out)
    return {'method': method, 'final_x': [round(float(a), 4) for a in best_x], 'exact': {k: (None if not np.isfinite(float(ex.get(k, float('nan')))) else round(float(ex[k]), 2)) for k in C.EXACT_KEYS},
            'iterations': iters, 'elapsed_s': round(time.time() - t0, 2), 'loss': round(best_loss, 4)}, v

def main():
    shard = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    nshard = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 1
    rows = [json.loads(l) for l in open(os.path.join(C.OUT, 'matrix', 'matrix_results_s17.jsonl'))]
    by = {r['case']['id']: r for r in rows}
    cases = ['M1_a_hourglass', 'M1_b_rectangle', 'M1_c_pear', 'M1_d_inverted', 'M7_apple', 'M7_pear', 'M7_hourglass', 'M7_rectangle', 'M7_inverted', 'M4_wide_shoulder_wide_hip', 'M2_h168', 'M3_short_torso_long_legs']
    out_rows = []
    outp = os.path.join(OUT, f'synthetic_photo_experiment_part{shard}.jsonl')
    done = set()
    if os.path.exists(outp):
        for l in open(outp):
            try: done.add(json.loads(l)['case'])
            except Exception: pass
    for ci, cid in enumerate(cases):
        if ci % nshard != shard or cid in done: continue
        rec = by[cid]
        path = f'/home/pyt/workspace/ai-wardrobe/research/v16-asia-body-fitting/out/matrix/meshes/{cid}_C.npy'
        v_gt = np.load(path).astype(np.float64)
        ex_gt = C.exact_measure(v_gt, None, faces=FACES)
        # user inputs: height + bust/waist/hip from GT exact rounded to 1 decimal (tape-like)
        user = {'height_cm': round(float(ex_gt['height_cm']), 1), 'bust_cm': round(float(ex_gt['bust_cm']), 1), 'waist_cm': round(float(ex_gt['waist_cm']), 1), 'hip_cm': round(float(ex_gt['hip_cm']), 1)}
        # synthetic photo from GT orthographic silhouette
        mask = render_mask(v_gt, FACES, 'front', RH=600)
        ratios = extract_ratios(mask)
        side = side_ratios(v_gt, FACES)
        # for C we use silhouette ratios; compare with GT exact width/height ratios
        gt_ratios = {'waist_to_hip_width_ratio': float(ex_gt['waist_width_cm'] / ex_gt['hip_width_cm']),
                     'hip_width_to_height': float(ex_gt['hip_width_cm'] / ex_gt['height_cm']),
                     'chest68_width_to_height': float(ex_gt['bust_width_cm'] / ex_gt['height_cm']),
                     'leg_fraction_silhouette': float(ex_gt['leg_length_cm'] / ex_gt['height_cm'])}
        rec_row = {'case': cid, 'user_inputs': user, 'gt_exact': {k: round(float(ex_gt[k]), 2) for k in C.EXACT_KEYS},
                   'silhouette_ratios': ratios, 'gt_ratios': {k: round(v, 4) for k, v in gt_ratios.items()}, 'side_ratios': side}
        # A: height + weight only (weight not target) -> targets height only
        for method, tgt, use_r, use_s in [('A', {'height_cm': user['height_cm']}, None, None),
                                          ('B', user, None, None),
                                          ('C', user, ratios, None),
                                          ('C_side', user, ratios, side)]:
            r, v = fit_photo(method.replace('_side', ''), tgt, ratios=use_r, side=use_s, staged=True)
            ex = r['exact']
            # held-out metrics errors: measurements not given to B/C
            held = {}
            for k, tgtv in ex_gt.items():
                if k in ('height_cm', 'bust_cm', 'waist_cm', 'hip_cm') and k in C.EXACT_KEYS and not k.endswith('width_cm') and not k.endswith('depth_cm'):
                    if k in ('height_cm', 'bust_cm', 'waist_cm', 'hip_cm'):
                        continue
                if ex.get(k) is None: continue
                held[k] = round(float(ex[k] - ex_gt[k]), 2)
            rr = {
                'waist_to_hip_width_ratio_err': round(float((ex['waist_width_cm'] / ex['hip_width_cm']) - gt_ratios['waist_to_hip_width_ratio']), 4),
                'hip_width_to_height_err': round(float((ex['hip_width_cm'] / ex['height_cm']) - gt_ratios['hip_width_to_height']), 4),
                'chest_width_to_height_err': round(float((ex['bust_width_cm'] / ex['height_cm']) - gt_ratios['chest68_width_to_height']), 4),
                'leg_fraction_err': round(float((ex['leg_length_cm'] / ex['height_cm']) - gt_ratios['leg_fraction_silhouette']), 4),
            }
            rec_row[method] = {'exact': ex, 'heldout_abs_errors_cm': held, 'ratio_errors': rr, 'iterations': r['iterations'], 'elapsed_s': r['elapsed_s']}
        out_rows.append(rec_row)
        with open(outp, 'a') as f: f.write(json.dumps(rec_row, ensure_ascii=False) + '\n')
        print(cid, 'A/B/C ratios err:', {m: rec_row[m]['ratio_errors'] for m in ['A','B','C']}, flush=True)

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'ratios':
        pass
    main()
