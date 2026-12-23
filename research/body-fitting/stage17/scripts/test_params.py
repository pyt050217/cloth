"""Task 17.3: Anny parameter capability tests (low/mid/high).

Runs locally on CPU (no paid calls). Records for each parameter:
 phenotype/local-change label, values, vertex displacement stats, exact measurements,
 silhouette width (front x-width, side y-depth at chest/waist/hip), cross-effects,
 mesh integrity (watertight, degenerate faces, volume).
"""
import os, sys, json, time
import numpy as np
import torch
import common as C

OUT = os.path.join(C.OUT, 'params')
os.makedirs(OUT, exist_ok=True)

# Female adult adult baseline (Anny gender=1.0 is female per PHENOTYPE_VARIATIONS and geometry)
# race set 1/3 each = same as v9 default model. age 2/3 = 'young adult' anchor (~167 cm for asian)
BASE_PH = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5,
               proportions=0.5, cupsize=0.5, firmness=0.5,
               african=1/3, asian=1/3, caucasian=1/3)

def mesh_stats(v):
    import trimesh
    faces = C.topology()['body_f']
    tm = trimesh.Trimesh(vertices=v, faces=faces, process=False)
    return dict(watertight=bool(tm.is_watertight), euler=int(tm.euler_number),
                volume_m3=round(float(tm.volume), 5),
                degenerate_faces=int((tm.area_faces < 1e-10).sum()),
                finite=bool(np.isfinite(v).all()))

def run_one(ph_over=None, lc_over=None):
    ph = dict(BASE_PH); ph.update(ph_over or {})
    out, _, _ = C.forward(ph, lc_over or {})
    v = C.body_vertices(out).detach().cpu().numpy().astype(np.float64)
    ex = C.exact_measure(v, out)
    return v, ex, out

def main():
    t0 = time.time()
    v_base, ex_base, out_base = run_one()
    base_meas = {k: float(ex_base.get(k, float('nan'))) for k in C.EXACT_KEYS}
    base_stats = mesh_stats(v_base)
    report = {
        'base': {'phenotypes': BASE_PH, 'local_changes': {}, 'measurements': base_meas, 'mesh': base_stats},
        'phenotypes': {}, 'local_changes': {},
        'notes': [
            'Anny gender: 0=male, 1=female (PHENOTYPE_VARIATIONS gender=[male,female]; measured geometry/gluteal/bust protrusion confirms).',
            'cupsize/firmness only active when gender=female (gender=1); at male (gender=0) coefficients are zero in the model.',
            'asian/caucasian/african are normalized race weights; default model(=v9) collapses all three to 0.5/0.5/0 = effectively 1/3 each? v9 default model matched race 1/3 each to 6e-12 m; all-phenotype with .5/.5/0 differs 10.5 mm.',
            'No published calibration to Chinese/East Asian anthropometry; asian phenotype is a generic MPFB macro target, not a measurement calibration.',
        ],
    }

    # ---- phenotypes low/mid/high ----
    pheno_tests = {
        'gender': [0.0, 0.5, 1.0],
        'age': [0.55, 0.60, 2/3, 0.75],
        'muscle': [0.0, 0.5, 1.0],
        'weight': [0.0, 0.5, 1.0],
        'height': [0.25, 0.5, 0.75],
        'proportions': [0.0, 0.5, 1.0],
        'cupsize': [0.0, 0.5, 1.0],
        'firmness': [0.0, 0.5, 1.0],
        'asian': [0.0, 0.5, 1.0],
        'caucasian': [0.0, 0.5, 1.0],
        'african': [0.0, 0.5, 1.0],
    }
    for label, vals in pheno_tests.items():
        entries = []
        for val in vals:
            ph_over = {label: val}
            # for race weights: when varying one, keep others at base 1/3
            if label in ('asian', 'caucasian', 'african'):
                others = [k for k in ('asian', 'caucasian', 'african') if k != label]
                # test with others fixed at 0 and the varied one 1 vs 0 gives pure extreme blending
                pass
            v, ex, _ = run_one(ph_over)
            dv = np.linalg.norm(v - v_base, axis=1) * 1000.0
            entries.append({
                'value': val,
                'measurements': {k: float(ex.get(k, float('nan'))) for k in C.EXACT_KEYS},
                'vertex_rms_mm': float(np.sqrt((dv ** 2).mean())),
                'vertex_max_mm': float(dv.max()),
                'n_verts_moved_gt_1mm': int((dv > 1.0).sum()),
                'mesh': mesh_stats(v),
            })
        report['phenotypes'][label] = entries
        print('phenotype', label, [(e['value'], round(e['vertex_max_mm'], 1)) for e in entries], flush=True)

    # race pure blends with other races 0 (only for sensitivity of asian phenotype alone)
    report['phenotypes_pure_race'] = {}
    for label in ('asian', 'caucasian', 'african'):
        entries = []
        for val in (0.0, 1.0):
            ph_over = {'asian': 0.0, 'caucasian': 0.0, 'african': 0.0, label: val}
            v, ex, _ = run_one(ph_over)
            dv = np.linalg.norm(v - v_base, axis=1) * 1000.0
            entries.append({'value': val, 'measurements': {k: float(ex.get(k, float('nan'))) for k in C.EXACT_KEYS},
                            'vertex_rms_mm': float(np.sqrt((dv ** 2).mean())), 'vertex_max_mm': float(dv.max()),
                            'mesh': mesh_stats(v)})
        report['phenotypes_pure_race'][label] = entries
        print('pure race', label, [(e['value'], round(e['measurements']['height_cm'], 1), round(e['vertex_max_mm'], 1)) for e in entries], flush=True)

    # ---- local changes: all 254 label test at low/mid/high over small range ----
    m = C.get_model()
    # values are normalized offsets: typical range -1..1 with linear local delta
    lc_all = []
    labels = list(m.local_change_labels)
    for i, label in enumerate(labels):
        vals = [-0.3, 0.0, 0.3]
        entries = []
        moved = 0.0
        for val in vals:
            v, ex, _ = run_one({}, {label: val}) if val != 0.0 else (v_base, ex_base, None)
            dv = np.linalg.norm(v - v_base, axis=1) * 1000.0
            if val == 0.3: moved = float(dv.max())
            entries.append({'value': val,
                            'measurements': {k: float(ex.get(k, float('nan'))) for k in C.EXACT_KEYS},
                            'vertex_max_mm': float(dv.max()), 'vertex_rms_mm': float(np.sqrt((dv ** 2).mean())),
                            'mesh': mesh_stats(v) if val == 0.3 else None})
        d = entries[2]['measurements']; d0 = base_meas
        delta = {k: round(float(d[k] - d0[k]), 3) for k in C.EXACT_KEYS if np.isfinite(d[k]) and np.isfinite(d0[k]) and abs(d[k] - d0[k]) > 0.05}
        lc_all.append({'label': label, 'entries': entries, 'delta_at_plus0.3': delta,
                       'vertex_max_mm_at_plus0.3': moved})
        if (i + 1) % 40 == 0: print('lc', i + 1, '/', len(labels), flush=True)

    # detailed low/mid/high for key local changes (render-level info in assets later)
    key_lcs = [x for x in labels if x.startswith('measure-')] + [
        'torso-scale-vert-incr', 'torso-scale-horiz-incr', 'torso-scale-depth-incr',
        'hip-scale-horiz-incr', 'hip-scale-depth-incr', 'hip-scale-vert-incr',
        'upperlegs-height-incr', 'lowerlegs-height-incr', 'torso-vshape-incr',
        'breast-volume-vert-up', 'breast-point-incr', 'buttocks-volume-incr',
        'torso-muscle-pectoral-incr', 'torso-muscle-dorsi-incr',
        'l-upperleg-scale-horiz-incr', 'r-upperleg-scale-horiz-incr',
        'l-upperarm-scale-horiz-incr', 'r-upperarm-scale-horiz-incr',
        'stomach-pregnant-incr', 'neck-scale-horiz-incr',
        'hip-trans-out', 'hip-trans-forward', 'hip-waist-up',
    ]
    report['local_changes'] = {e['label']: e for e in lc_all}
    report['key_local_changes'] = key_lcs
    report['summary'] = {
        'active_local_changes_at_0.3_gt1mm': int(sum(1 for e in lc_all if e['vertex_max_mm_at_plus0.3'] > 1.0)),
        'n_local_changes': len(labels),
        'n_measure_local_changes': sum(1 for x in labels if x.startswith('measure-')),
        'elapsed_s': round(time.time() - t0, 1),
    }
    json.dump(report, open(os.path.join(OUT, 'anny_ability_tests.json'), 'w'), ensure_ascii=False, indent=1)
    print('done', report['summary'])

if __name__ == '__main__':
    main()
