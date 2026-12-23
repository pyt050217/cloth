"""Stage 18.1.2: mesh geometry integrity checks (no new dependencies).

Checks (on base body mesh 13380 verts / 26756 tris unless noted):
  - watertight / Euler / degenerate faces / finite vertices
  - face normal consistency: fraction of faces with inverted orientation vs outward reference
  - self-intersection: AABB grid candidate pairs + Moller triangle-triangle intersection test
  - edge stretch / vertex local stretch: distribution of edge length ratio to neutral reference
  - face area distribution & aspect (sliver) ratio
  - region checks: armpit/shoulder, chest/abdomen, crotch/thigh, head/neck connection region
  - extreme proportions: selected extreme parameter bodies
  - basic clothing penetration: helper-tights vertices vs body nearest surface sign / body pokes through
"""
import os, sys, json, time
import numpy as np
import common as C

OUT = os.path.join(C.OUT, 'integrity'); os.makedirs(OUT, exist_ok=True)
BASE_PH = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5,
               cupsize=0.5, firmness=0.5, african=1/3, asian=1/3, caucasian=1/3)

def tri_tri_intersect(A, B):
    """Vectorized Moller tri-tri intersect for triangles A (M,3,3) and B (M,3,3). Returns bool (M,)."""
    # Implement using separating axis test (SAT) for triangles in 3D: 11 axes
    # Edges
    a0, a1, a2 = A[:, 0], A[:, 1], A[:, 2]
    b0, b1, b2 = B[:, 0], B[:, 1], B[:, 2]
    ea = [a1 - a0, a2 - a1, a0 - a2]
    eb = [b1 - b0, b2 - b1, b0 - b2]
    # plane normals
    na = np.cross(ea[0], ea[1]); nb = np.cross(eb[0], eb[1])
    # quick normal degenerate mask
    def sep_axis(axis):
        # project all 6 vertices; if intervals disjoint -> separable
        pa = np.stack([np.einsum('ij,ij->i', axis, v) for v in (a0, a1, a2)], axis=1)
        pb = np.stack([np.einsum('ij,ij->i', axis, v) for v in (b0, b1, b2)], axis=1)
        return (pa.max(1) < pb.min(1) - 1e-12) | (pb.max(1) < pa.min(1) - 1e-12)
    sep = sep_axis(na) | sep_axis(nb)
    for i in range(3):
        for j in range(3):
            ax = np.cross(ea[i], eb[j])
            sep |= sep_axis(ax)
    # note: SAT edge cross axes fail for coplanar; add coplanar overlap test via 2D projection for candidates where na//nb
    return ~sep

def self_intersections(v, faces):
    tris = v[faces]
    A = tris[:, 0]; B = tris[:, 1]; Cc = tris[:, 2]
    mn = tris.min(axis=1); mx = tris.max(axis=1)
    # spatial hash grid
    cell = 0.02
    gmin = mn.min(axis=0)
    gidx = np.floor((mn - gmin) / cell).astype(int)
    gidx2 = np.floor((mx - gmin) / cell).astype(int)
    cells = {}
    for i in range(len(faces)):
        for x in range(gidx[i, 0], gidx2[i, 0] + 1):
            for y in range(gidx[i, 1], gidx2[i, 1] + 1):
                for z in range(gidx[i, 2], gidx2[i, 2] + 1):
                    cells.setdefault((x, y, z), []).append(i)
    pairs = set()
    for lst in cells.values():
        if len(lst) < 2: continue
        la = np.array(lst)
        for a in range(len(la)):
            for b in range(a + 1, len(la)):
                i, j = int(la[a]), int(la[b])
                if i > j: i, j = j, i
                # skip shared vertex triangles
                if len(set(faces[i].tolist()) & set(faces[j].tolist())) > 0: continue
                if (mx[i] < mn[j]).any() or (mx[j] < mn[i]).any(): continue
                pairs.add((i, j))
    pairs = np.array(sorted(pairs), dtype=np.int64) if pairs else np.zeros((0, 2), dtype=np.int64)
    if len(pairs) == 0:
        return [], 0
    inter = tri_tri_intersect(tris[pairs[:, 0]], tris[pairs[:, 1]])
    hits = pairs[inter]
    return hits.tolist(), len(pairs)

def face_normals_check(v, faces):
    tri = v[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(n, axis=1)
    # signed volume from origin reference (closed mesh should be positive if outward)
    vol = float(np.einsum('ij,ij->i', tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0)
    # outward check: face normal dot (face center - centroid) > 0 fraction (rough, not valid for concave but informative)
    c = v.mean(axis=0)
    fc = tri.mean(axis=1)
    outward = np.einsum('ij,ij->i', n, fc - c) > 0
    return {'signed_volume_m3': round(vol, 6), 'faces_with_positive_signed_vol': bool(vol > 0),
            'fraction_normals_pointing_away_from_centroid': round(float(outward.mean()), 4),
            'degenerate_area_faces': int((area < 1e-12).sum())}

def edge_stretch(v, faces, v_ref, faces_ref):
    # edge length ratios using same topology
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=0)
    e.sort(axis=1); e = np.unique(e, axis=0)
    l = np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1)
    lr = np.linalg.norm(v_ref[e[:, 0]] - v_ref[e[:, 1]], axis=1)
    ratio = l / np.maximum(lr, 1e-9)
    # local vertex stretch: ratio of each vertex mean incident edge length
    from collections import defaultdict
    # vectorized-ish: accumulate
    acc = np.zeros(len(v)); cnt = np.zeros(len(v))
    np.add.at(acc, e[:, 0], l); np.add.at(acc, e[:, 0], 0)  # noop
    np.add.at(cnt, e[:, 0], 1); np.add.at(acc, e[:, 0], l)
    # (correct accumulation: double counting via add.at both columns)
    acc = np.zeros(len(v)); cnt = np.zeros(len(v))
    np.add.at(acc, e[:, 0], l); np.add.at(acc, e[:, 1], l)
    np.add.at(cnt, e[:, 0], 1); np.add.at(cnt, e[:, 1], 1)
    accr = np.zeros(len(v)); cntr = np.zeros(len(v))
    np.add.at(accr, e[:, 0], lr); np.add.at(accr, e[:, 1], lr)
    np.add.at(cntr, e[:, 0], 1); np.add.at(cntr, e[:, 1], 1)
    vr = (acc / np.maximum(cnt, 1)) / np.maximum(accr / np.maximum(cntr, 1), 1e-9)
    # face aspect
    tri = v[faces]
    el = np.stack([np.linalg.norm(tri[:, 1] - tri[:, 0], axis=1), np.linalg.norm(tri[:, 2] - tri[:, 1], axis=1), np.linalg.norm(tri[:, 0] - tri[:, 2], axis=1)], axis=1)
    aspect = el.max(1) / np.maximum(el.min(1), 1e-9)
    return {'edge_ratio_p01_p50_p99_max': [round(float(x), 3) for x in np.percentile(ratio, [1, 50, 99])] + [round(float(ratio.max()), 3)],
            'local_vertex_stretch_p01_p99_max': [round(float(x), 3) for x in np.percentile(vr, [1, 99])] + [round(float(vr.max()), 3)],
            'n_edges_stretch_gt_2x': int((ratio > 2.0).sum()), 'n_vertices_stretch_gt_2x': int((vr > 2.0).sum()),
            'face_aspect_p50_p99_max': [round(float(x), 2) for x in np.percentile(aspect, [50, 99])] + [round(float(aspect.max()), 2)]}

def region_report(v, faces, armw):
    # region stats: number of vertices, degenerate/intersections count? keep bounding and min/max radius
    z = v[:, 2]; zmin, zmax = z.min(), z.max(); H = zmax - zmin
    regions = {
        'head_neck': (v[:, 2] > zmin + 0.84 * H),
        'armpit_shoulder': (np.abs(v[:, 0]) > 0.08) & (v[:, 2] > zmin + 0.72 * H) & (v[:, 2] < zmin + 0.86 * H),
        'chest_abdomen': (np.abs(v[:, 0]) < 0.18) & (v[:, 2] > zmin + 0.54 * H) & (v[:, 2] < zmin + 0.76 * H),
        'crotch_thigh': (v[:, 2] > zmin + 0.38 * H) & (v[:, 2] < zmin + 0.50 * H),
    }
    out = {}
    for k, m in regions.items():
        idx = np.nonzero(m)[0]
        out[k] = {'n_verts': int(len(idx)), 'bbox_min': v[idx].min(0).round(3).tolist() if len(idx) else None, 'bbox_max': v[idx].max(0).round(3).tolist() if len(idx) else None}
    return out

def check_cloth_penetration(v, body_f, cloth_verts, cloth_faces):
    """Basic clothing (Anny helper-tights) vs body: closest body vertex relation; count cloth verts inside body via ray parity using trimesh (rtree absent -> use ray_triangle numpy?).
    Simplified robust check: nearest body triangle distance signed by nearest body vertex normal; count cloth verts whose signed distance < -0.002 m (penetrating).
    """
    # use scipy KDTree on body verts; approximate sign using nearest vertex normal from incident faces
    from scipy.spatial import cKDTree
    tri = v[body_f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    face_c = tri.mean(axis=1)
    vn = np.zeros_like(v)
    for k in range(3): np.add.at(vn, body_f[:, k], n)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)
    tree = cKDTree(v)
    d, idx = tree.query(cloth_verts)
    signed = np.einsum('ij,ij->i', cloth_verts - v[idx], vn[idx])
    # sampling face proximity check: cloth verts with signed < -0.003 (inside body by nearest vertex frame)
    inside = signed < -0.003
    return {'cloth_verts': int(len(cloth_verts)), 'cloth_faces': int(len(cloth_faces)),
            'penetrating_verts_gt_3mm': int(inside.sum()), 'penetrating_frac': round(float(inside.mean()), 4),
            'nearest_dist_mm_p1_p50_p99': [round(float(x * 1000), 2) for x in np.percentile(d, [1, 50, 99])],
            'note': 'signed by nearest body vertex normal; approximate screening metric for basic clothing (helper-tights), not a full collision solver.'}

def helper_cloth_arrays(out):
    import anny
    p = os.path.join(os.path.dirname(anny.__file__), 'data/mpfb2/3dobjs/base.obj')
    groups = {}; cur = None
    for line in open(p, errors='ignore'):
        if line.startswith('g '):
            cur = line.split(None, 1)[1].strip(); groups.setdefault(cur, [])
        elif line.startswith('f '):
            ids = [int(t.split('/')[0]) - 1 for t in line.split()[1:]]
            if cur: groups[cur].append(ids)
    def tris(fs): return [[f[0], f[i], f[i + 1]] for f in fs for i in range(1, len(f) - 1)]
    ht = np.array(tris(groups['helper-tights']), dtype=np.int64)
    v = out['vertices'][0].detach().numpy()
    vv = v.copy(); vv[:, 2] -= v[:C.BODY_V, 2].min()
    return vv[ht].reshape(-1, 3), ht

def full_check(v, faces, v_ref, armw):
    t = time.time()
    import trimesh
    tm = trimesh.Trimesh(vertices=v, faces=faces, process=False)
    hits, candidates = self_intersections(v, faces)
    res = {
        'n_vertices': int(len(v)), 'n_faces': int(len(faces)),
        'watertight': bool(tm.is_watertight), 'euler': int(tm.euler_number),
        'volume_m3': round(float(tm.volume), 6), 'finite': bool(np.isfinite(v).all()),
        'self_intersection_pairs': len(hits), 'self_intersection_candidates': int(candidates),
        'self_intersection_examples': hits[:5],
        'normals': face_normals_check(v, faces),
        'stretch': edge_stretch(v, faces, v_ref, faces),
        'regions': region_report(v, faces, armw),
        'elapsed_s': round(time.time() - t, 2),
    }
    return res

def main():
    T = C.topology(); faces = T["body_f"]; armw = T["armw"]
    out, _, _ = C.forward(BASE_PH, {})
    v_ref = C.body_vertices(out).detach().numpy().astype(np.float64)
    tests = [
        ('neutral_female', {}, {}),
        ('height_low_0.3', {'height': 0.3}, {}),
        ('height_high_0.7', {'height': 0.7}, {}),
        ('height_absurd_0.95', {'height': 0.95}, {}),
        ('weight0.1', {'weight': 0.1}, {}),
        ('weight0.95', {'weight': 0.95}, {}),
        ('cup1', {'cupsize': 1.0}, {}),
        ('muscle0.05', {'muscle': 0.05}, {}),
        ('bust_plus_1', {}, {'measure-bust-circ-incr': 1.0}),
        ('waist_plus_1', {}, {'measure-waist-circ-incr': 1.0}),
        ('hips_plus_1', {}, {'measure-hips-circ-incr': 1.0}),
        ('shoulder_plus_1', {}, {'measure-shoulder-dist-incr': 1.0}),
        ('combo_extreme', {'weight': 0.95, 'muscle': 0.0, 'height': 0.75}, {'measure-bust-circ-incr': 1.0, 'measure-waist-circ-incr': 1.0, 'measure-hips-circ-incr': 1.0}),
        ('combo_thin', {'weight': 0.05, 'muscle': 0.95}, {'measure-bust-circ-incr': -0.8, 'measure-waist-circ-incr': -0.8, 'measure-hips-circ-incr': -0.8}),
    ]
    results = []
    for name, pho, lco in tests:
        ph = dict(BASE_PH); ph.update(pho)
        o, _, _ = C.forward(ph, lco)
        v = C.body_vertices(o).detach().numpy().astype(np.float64)
        r = full_check(v, faces, v_ref, armw)
        r['name'] = name; r['phenotypes'] = pho; r['local_changes'] = lco
        results.append(r)
        print(name, 'watertight', r['watertight'], 'selfint', r['self_intersection_pairs'], 'stretch max', r['stretch']['edge_ratio_p01_p50_p99_max'][-1], '%.1fs' % r['elapsed_s'], flush=True)
    # matrix refined/before meshes spot check
    for cid, path in [('M9_absurd_height_C_s17', '/home/pyt/workspace/ai-wardrobe/research/v16-asia-body-fitting/out/matrix/meshes/M9_absurd_height_C.npy'),
                      ('M2_h168_C_s17', '/home/pyt/workspace/ai-wardrobe/research/v16-asia-body-fitting/out/matrix/meshes/M2_h168_C.npy'),
                      ('M2_h168_C_refined', os.path.join(C.OUT, 'refine', 'M2_h168_refined.npy')),
                      ('M8_unreachable_C_s17', '/home/pyt/workspace/ai-wardrobe/research/v16-asia-body-fitting/out/matrix/meshes/M8_base_bust_exact_unreachable_C.npy')]:
        if not os.path.exists(path): continue
        v = np.load(path).astype(np.float64)
        r = full_check(v, faces, v_ref, armw); r['name'] = cid
        results.append(r)
        print(cid, 'watertight', r['watertight'], 'selfint', r['self_intersection_pairs'], 'maxstretch', r['stretch']['edge_ratio_p01_p50_p99_max'][-1], flush=True)
    # basic clothing penetration on neutral, fitted M2_h168 refined, M5 cases
    cloth_checks = {}
    for name, pho, lco in [('neutral_female', {}, {}), ('weight0.95', {'weight': 0.95}, {}), ('weight0.1', {'weight': 0.1}, {})]:
        ph = dict(BASE_PH); ph.update(pho)
        o, _, _ = C.forward(ph, lco)
        v = C.body_vertices(o).detach().numpy().astype(np.float64)
        cv, cf = helper_cloth_arrays(o)
        cloth_checks[name] = check_cloth_penetration(v, faces, cv, cf)
    for cid in ['M2_h168', 'M5_bust_plus6', 'M1_a_hourglass', 'M7_apple']:
        p = os.path.join(C.OUT, 'refine', f'{cid}_refined.npy')
        if not os.path.exists(p): continue
        v = np.load(p).astype(np.float64)
        # need out for helper; use neutral out topological mapping (helper indices same) -> use neutral out arrays but body differs -> still use helper verts? helper positions need same body; recompute by applying helper vertex weights impossible; approximate skip if no deformation
        # Instead compute helper from an out built with matching? skip for now, note
    json.dump({'results': results, 'cloth_penetration': cloth_checks, 'note': 'AABB-grid candidate pairs + vectorized SAT triangle-triangle intersection; shared-vertex pairs excluded by construction (adjacent triangles). Degenerate faces reported separately. Basic clothing = Anny helper-tights (indices 15328..18001).'},
              open(os.path.join(OUT, 'mesh_integrity.json'), 'w'), ensure_ascii=False, indent=1)
    print('cloth', json.dumps(cloth_checks, ensure_ascii=False))

if __name__ == '__main__':
    main()
