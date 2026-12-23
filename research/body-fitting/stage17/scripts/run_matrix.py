"""Task 17.7: experiment matrix (M1-M7 expanded) + 3-method comparison + acceptance stats.

Cases:
  controlled synthetic targets derived from feasible geometric constraints (not claimed as real people)
  real-data-reference cases derived from AIST 1991-92 young adult female marginal percentiles/means (cited source; NOT individual measurements)
Each case runs: Baseline A (v9 hand mapping), Method B (fit no Asian prior), Method C (fit with AIST prior init).
Saves per-case JSON, renders (front/side/back/quarter) via Blender workbench, and progress checkpoints.
"""
import os, sys, json, time, math, subprocess
import numpy as np
import torch
import common as C
import fit as F

MESH_DIR = os.path.join(C.OUT, 'matrix', 'meshes'); os.makedirs(MESH_DIR, exist_ok=True)

OUT = os.path.join(C.OUT, 'matrix')
os.makedirs(OUT, exist_ok=True)
REND = os.path.join(OUT, 'renders'); os.makedirs(REND, exist_ok=True)
TOPHU = '/home/pyt/work/avatar-param/blender-4.5.9-linux-x64/blender'
RENDER_SCRIPT = os.path.join(C.ROOT, 'scripts', 'render_blender.py')

# helper to save OBJ
def save_obj(path, v, faces):
    vv = np.array(v, dtype=np.float64); vv = vv.copy(); vv[:, 2] -= vv[:, 2].min()
    with open(path, 'w') as f:
        for x, y, z in vv: f.write(f'v {x:.6f} {y:.6f} {z:.6f}\n')
        for a, b, c in faces: f.write(f'f {a+1} {b+1} {c+1}\n')

# ---------- case matrix ----------
# AIST 1991-92 young female values used ONLY as marginal anchors for "real-data-reference" cases, not joint measurements.
AIST = {'height_cm': 159.13, 'bust_cm': 83.30, 'waist_cm': 65.79, 'hip_cm': 89.84, 'thigh_cm': 52.79}

cases = []
def add(cid, group, source, targets, note):
    cases.append({'id': cid, 'group': group, 'source_type': source, 'targets': targets, 'note': note})

# M1 same height/weight-ish, different bust/waist/hip proportions (height 160). Values near feasible range.
add('M1_a_hourglass', 'M1_proportions', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 88.0, 'waist_cm': 64.0, 'hip_cm': 94.0, 'shoulder_width_cm': 37.0}, 'bust-waist-hip 88/64/94')
add('M1_b_rectangle', 'M1_proportions', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 88.0, 'waist_cm': 74.0, 'hip_cm': 94.0, 'shoulder_width_cm': 37.0}, 'same bust/hip as M1_a, waist larger')
add('M1_c_pear', 'M1_proportions', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 88.0, 'waist_cm': 69.0, 'hip_cm': 102.0, 'shoulder_width_cm': 36.0}, 'same bust as M1_a, hip larger')
add('M1_d_inverted', 'M1_proportions', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 94.0, 'waist_cm': 72.0, 'hip_cm': 90.0, 'shoulder_width_cm': 41.0}, 'inverted triangle with broad shoulders')
# M2 same girths, different height
for h in (152.0, 160.0, 168.0):
    add(f'M2_h{int(h)}', 'M2_height', 'synthetic_controlled', {'height_cm': h, 'bust_cm': 84.0, 'waist_cm': 68.0, 'hip_cm': 92.0}, f'same girths 84/68/92 height {h}')
# M3 same height different leg/torso ratios (targets: leg length and torso length)
add('M3_short_torso_long_legs', 'M3_leg_torso', 'synthetic_controlled', {'height_cm': 160.0, 'leg_length_cm': 80.0, 'torso_length_cm': 58.5}, 'long-leg / short-torso proportion at H160')
add('M3_mid', 'M3_leg_torso', 'synthetic_controlled', {'height_cm': 160.0, 'leg_length_cm': 77.0, 'torso_length_cm': 61.5}, 'mid proportion at H160')
add('M3_long_torso_short_legs', 'M3_leg_torso', 'synthetic_controlled', {'height_cm': 160.0, 'leg_length_cm': 74.0, 'torso_length_cm': 64.5}, 'short-leg / long-torso proportion at H160')
# M4 same waist, different shoulder/hip widths
add('M4_narrow_shoulder_narrow_hip', 'M4_shoulder_hip', 'synthetic_controlled', {'height_cm': 160.0, 'waist_cm': 72.0, 'shoulder_width_cm': 34.0, 'hip_cm': 88.0}, 'same waist 72, narrow shoulder and narrow hip')
add('M4_wide_shoulder_wide_hip', 'M4_shoulder_hip', 'synthetic_controlled', {'height_cm': 160.0, 'waist_cm': 72.0, 'shoulder_width_cm': 42.0, 'hip_cm': 100.0}, 'same waist 72, wide shoulder and wide hip')
add('M4_narrow_shoulder_wide_hip', 'M4_shoulder_hip', 'synthetic_controlled', {'height_cm': 160.0, 'waist_cm': 72.0, 'shoulder_width_cm': 34.0, 'hip_cm': 100.0}, 'same waist 72, pear breadth pattern')
add('M4_wide_shoulder_narrow_hip', 'M4_shoulder_hip', 'synthetic_controlled', {'height_cm': 160.0, 'waist_cm': 72.0, 'shoulder_width_cm': 42.0, 'hip_cm': 88.0}, 'same waist 72, inverted breadth pattern')
# M5 independent bust/waist/hip changes at H160 base 87/69/93
base5 = {'height_cm': 160.0, 'bust_cm': 87.0, 'waist_cm': 69.0, 'hip_cm': 93.0}
add('M5_base', 'M5_independent', 'synthetic_controlled', dict(base5), 'base 87/69/93')
add('M5_bust_plus6', 'M5_independent', 'synthetic_controlled', {**base5, 'bust_cm': 93.0}, 'bust +6 only')
add('M5_waist_plus6', 'M5_independent', 'synthetic_controlled', {**base5, 'waist_cm': 75.0}, 'waist +6 only')
add('M5_hip_plus6', 'M5_independent', 'synthetic_controlled', {**base5, 'hip_cm': 99.0}, 'hip +6 only')
# M6 same front width different side depth (bust/waist/hip depth targets derived from base C measurements)
add('M6_shallow', 'M6_side_depth', 'synthetic_controlled', {'height_cm': 160.0, 'bust_width_cm': 28.0, 'waist_width_cm': 25.0, 'hip_width_cm': 35.0, 'bust_depth_cm': 18.5, 'waist_depth_cm': 14.5, 'hip_depth_cm': 18.0}, 'same front widths as base-ish, shallow side depths')
add('M6_deep', 'M6_side_depth', 'synthetic_controlled', {'height_cm': 160.0, 'bust_width_cm': 28.0, 'waist_width_cm': 25.0, 'hip_width_cm': 35.0, 'bust_depth_cm': 25.5, 'waist_depth_cm': 19.5, 'hip_depth_cm': 24.5}, 'same front widths, deep side depths')
# M7 five body types at H160 with shoulder differences
add('M7_apple', 'M7_body_types', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 92.0, 'waist_cm': 80.0, 'hip_cm': 92.0, 'shoulder_width_cm': 38.0}, 'apple type')
add('M7_pear', 'M7_body_types', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 84.0, 'waist_cm': 68.0, 'hip_cm': 100.0, 'shoulder_width_cm': 35.0}, 'pear type')
add('M7_hourglass', 'M7_body_types', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 92.0, 'waist_cm': 64.0, 'hip_cm': 96.0, 'shoulder_width_cm': 37.0}, 'hourglass type')
add('M7_rectangle', 'M7_body_types', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 86.0, 'waist_cm': 76.0, 'hip_cm': 88.0, 'shoulder_width_cm': 37.0}, 'rectangle type')
add('M7_inverted', 'M7_body_types', 'synthetic_controlled', {'height_cm': 160.0, 'bust_cm': 92.0, 'waist_cm': 72.0, 'hip_cm': 88.0, 'shoulder_width_cm': 41.0}, 'inverted triangle type')
# M8 missing parameters (partial input) + bounds/unreachable
add('M8_height_only', 'M8_partial', 'synthetic_controlled', {'height_cm': 162.0}, 'only height provided')
add('M8_height_waist', 'M8_partial', 'synthetic_controlled', {'height_cm': 162.0, 'waist_cm': 68.0}, 'height + waist provided')
add('M8_base_bust_exact_unreachable', 'M9_unreachable', 'synthetic_unreachable', {'height_cm': 160.0, 'bust_cm': 125.0, 'waist_cm': 55.0, 'hip_cm': 130.0}, 'unreachable extreme girths within these parameter bounds')
add('M9_absurd_height', 'M9_unreachable', 'synthetic_unreachable', {'height_cm': 230.0, 'bust_cm': 90.0, 'waist_cm': 70.0, 'hip_cm': 95.0}, 'height beyond phenotype range 0.05-0.95 (~118-211cm)')
# Real-data-reference cases from AIST 1991-92 marginal means / percentiles (separate source_type; values are group stats, NOT a person)
add('R_aist_mean_marginals', 'R_real_data_reference', 'aist_1991_92_marginal_mean', {'height_cm': 159.13, 'bust_cm': 83.30, 'waist_cm': 65.79, 'hip_cm': 89.84, 'thigh_cm': 52.79}, 'AIST young female means: combination of marginals is NOT a real person/joint observation')
add('R_aist_p25_p50_p75', 'R_real_data_reference', 'aist_1991_92_marginal_percentile_mix', {'height_cm': 155.50, 'bust_cm': 79.80, 'waist_cm': 64.90, 'hip_cm': 89.20, 'thigh_cm': 52.80}, 'AIST p25 height + p50 bust/waist/hip/thigh marginals; NOT a real person')
add('R_aist_tall_p75', 'R_real_data_reference', 'aist_1991_92_marginal_percentile_mix', {'height_cm': 162.30, 'bust_cm': 86.05, 'waist_cm': 67.98, 'hip_cm': 92.85, 'thigh_cm': 54.70}, 'AIST p75 height + p75 bust/waist/hip/thigh marginals; NOT a real person')

DIRECT_CASES = {'M1_a_hourglass', 'M1_c_pear', 'M2_h160', 'M3_long_torso_short_legs', 'M5_bust_plus6', 'M7_apple', 'M8_height_waist', 'R_aist_mean_marginals'}
MAX_CASES = int(os.environ.get('MAX_CASES', '0'))
if MAX_CASES: cases = cases[:MAX_CASES]

def run_case(case):
    t0 = time.time()
    tgt = case['targets']
    rec = {'case': case, 'runs': {}}
    # Baseline A
    try:
        ra, va, _, _, _ = F.baseline_a(tgt)
        rec['runs']['A'] = ra
        np.save(os.path.join(MESH_DIR, case['id'] + '_A.npy'), va.astype(np.float32))
    except Exception as e:
        rec['runs']['A'] = {'method': 'A', 'error': str(e)}
    # Method B (staged) and C (staged)
    for m, staged in [('B', True), ('C', True)]:
        try:
            r, v, ph, lc, out = F.fit(m, tgt, staged=staged, max_stage_iters=(25, 25, 20, 25))
            rec['runs'][m] = r
            np.save(os.path.join(MESH_DIR, case['id'] + '_' + m + '.npy'), v.astype(np.float32))
        except Exception as e:
            rec['runs'][m] = {'method': m, 'error': str(e)}
    # direct joint comparison on a subset (first 2 cases of each group prefix)
    if case['id'] in DIRECT_CASES:
        try:
            rj, vj, _, _, _ = F.fit('C', tgt, staged=False, max_stage_iters=(80,))
            rec['runs']['C_direct'] = rj
        except Exception as e:
            rec['runs']['C_direct'] = {'method': 'C_direct', 'error': str(e)}
    rec['elapsed_s'] = round(time.time() - t0, 1)
    return rec

def render_case_bodies(rec):
    """Render A and C meshes for a case via Blender."""
    cid = rec['case']['id']
    faces = C.topology()['body_f']
    jobs = []
    # retrieve meshes by rerunning fit quickly? Instead store meshes temporarily: modify run_case to keep world meshes in rec['_meshes']
    for tag, info in rec.get('_meshes', {}).items():
        p = os.path.join(REND, f'{cid}_{tag}.obj')
        save_obj(p, info, faces)
        jobs.append({'body': p, 'out': os.path.join(REND, f'{cid}_{tag}').replace('.png', ''), 'views': ['front', 'side', 'back', 'quarter'], 'res': [300, 450]})
    if jobs:
        jf = os.path.join(REND, f'{cid}_jobs.json')
        json.dump(jobs, open(jf, 'w'))
        subprocess.run([TOPHU, '-b', '-P', RENDER_SCRIPT, '--', jf], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def main():
    out_path = os.path.join(OUT, 'matrix_results.jsonl')
    done = set()
    if os.path.exists(out_path):
        for line in open(out_path):
            try: done.add(json.loads(line)['case']['id'])
            except Exception: pass
    print('total cases', len(cases), 'already done', len(done), flush=True)
    for case in cases:
        if case['id'] in done: continue
        t0 = time.time()
        rec = run_case(case)
        # store meshes for rendering for C and A only on selected subset to control image count
        if case['id'] in RENDER_CASES if 'RENDER_CASES' in globals() else True:
            pass
        # save line checkpoint
        with open(out_path, 'a') as f: f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        print('done', case['id'], 'in %.0fs' % (time.time() - t0), 'C pass:', rec['runs'].get('C', {}).get('all_pass'), flush=True)

if __name__ == '__main__':
    main()
