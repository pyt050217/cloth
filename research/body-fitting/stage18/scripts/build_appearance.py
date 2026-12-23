"""Stage 18.2: build complete female appearance scene (Anny female body + Rocketbox head +
MPFB skin/hair/eyes + CC0 basic clothing) in a scene directory for Blender EEVEE rendering.

Reuses v9 preprocessing/cut logic (no overwrite of v9 assets); all outputs in stage18 workspace.
"""
import os, sys, json, math
import numpy as np
import torch
import roma
from collections import defaultdict, Counter
import common as C

V9_SCRIPTS = '/mnt/e/ai-wardrobe-work/research/v9-fit/scripts'
sys.path.insert(0, V9_SCRIPTS)
import mhclo as v9_mhclo

HEAD_SRC = '/mnt/e/ai-wardrobe-work/research/v7-head/scenes'
MPFB = '/home/pyt/work/avatar-param/mpfb_userdata_root/data'
SKINS = '/mnt/e/ai-wardrobe-work/skins01/skins'
CLOTH = '/home/pyt/workspace/ai-wardrobe/assets/clothing'
HEAD_RB = {'rb01': 'f001', 'rb08': 'f008', 'rb13': 'f019', 'rb17': 'f006'}

# natural standing pose: arms lowered slightly from A-pose (from v9 build_hybrid / build_body_v9)
_TWIST = [0.284 * -0.6, -0.445 * -0.6, -0.849 * -0.6]
POSE_DELTAS = {
    'upperarm01.L': [0.30, 0.45, 0.15],
    'upperarm01.R': [0.30, -0.45, -0.15],
    'lowerarm01.L': _TWIST,
    'lowerarm01.R': [_TWIST[0], -_TWIST[1], -_TWIST[2]],
}

def parse_obj(path):
    verts = []; vts = []; faces = []
    for line in open(path, errors='ignore'):
        if line.startswith('v '): verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('vt '): vts.append([float(x) for x in line.split()[1:3]])
        elif line.startswith('f '):
            corners = []
            for tok in line.split()[1:]:
                p = tok.split('/')
                corners.append((int(p[0]) - 1, int(p[1]) - 1 if len(p) > 1 and p[1] else None))
            faces.append(corners)
    return np.array(verts), np.array(vts), faces

def write_single(path, verts, vts, faces):
    with open(path, 'w') as f:
        for x, y, z in verts: f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for u, v in vts: f.write(f"vt {u:.6f} {v:.6f}\n")
        for cs in faces:
            f.write("f " + " ".join((f"{vi+1}/{ti+1}" if ti is not None else f"{vi+1}") for vi, ti in cs) + "\n")

def build_head_with_stub(head_dir, out_dir, top_z, neck_y, stub_z, inflate=1.04):
    sv, st, sf = parse_obj(os.path.join(head_dir, 'head_skin.obj'))
    hv, ht, hf = parse_obj(os.path.join(head_dir, 'head_hair.obj'))
    meta = json.load(open(os.path.join(head_dir, 'head_meta.json')))
    loop = meta['loop_ids']
    tr0 = np.array(meta['translation'])
    sv = sv - tr0; hv = hv - tr0
    cur_cy = float(sv[loop][:, 1].mean())
    cur_top = float(sv[:, 2].max())
    dy = neck_y - cur_cy; dz = top_z - cur_top
    sv = sv + [0, dy, dz]; hv = hv + [0, dy, dz]
    lc = sv[loop]
    c = np.array([(lc[:, 0].min() + lc[:, 0].max()) / 2, (lc[:, 1].min() + lc[:, 1].max()) / 2])
    ec = Counter(); ekey = {}
    for cs in sf:
        for i in range(len(cs)):
            a, b = cs[i][0], cs[(i + 1) % len(cs)][0]
            k = tuple(sorted((a, b))); ec[k] += 1; ekey[k] = (a, b)
    be = set(tuple(sorted(e)) for e, c_ in ec.items() if c_ == 1)
    uvm = {}
    for cs in sf:
        for vi, ti in cs:
            if vi not in uvm and ti is not None:
                uvm[vi] = ti
    n = len(loop)
    base_t = len(st)
    new_v = list(sv); new_t = list(st); new_f = [cs for cs in sf]
    nbr = defaultdict(set)
    for cs in sf:
        ids = [vi for vi, _ in cs]
        for a in ids:
            for b in ids:
                if a != b: nbr[a].add(b)
    lo_ids = []; loop_set = set(loop)
    for k, vi in enumerate(loop):
        p = sv[vi]; dirs = []
        for w in nbr[vi]:
            if w in loop_set: continue
            d = p - sv[w]
            if d[2] < 0.0005: dirs.append(d)
        d = np.mean(dirs, axis=0) if dirs else np.array([0.0, 0.0, -1.0])
        if d[2] > -1e-4: d = np.array([0.0, 0.0, -1.0])
        t = (stub_z - p[2]) / d[2]
        h = np.hypot(d[0] * t, d[1] * t)
        if h > 0.03 and h > 1e-9: t *= 0.03 / h
        q = p + d * t
        q[0] = c[0] + (q[0] - c[0]) * inflate
        q[1] = c[1] + (q[1] - c[1]) * inflate
        q[2] = stub_z
        lo_ids.append(len(new_v)); new_v.append(q)
        new_t.append(st[uvm[vi]] if vi in uvm else np.array([0.5, 0.1]))
    edge_dir = {}
    for cs in sf:
        for i in range(len(cs)):
            a, b = cs[i][0], cs[(i + 1) % len(cs)][0]
            if tuple(sorted((a, b))) in be:
                edge_dir[tuple(sorted((a, b)))] = (a, b)
    for k in range(n):
        a = loop[k]; b = loop[(k + 1) % n]
        if tuple(sorted((a, b))) not in be: continue
        fa, fb = edge_dir[tuple(sorted((a, b)))]
        ka = loop.index(fa); kb = loop.index(fb)
        new_f.append([(fb, uvm.get(fb)), (fa, uvm.get(fa)), (lo_ids[ka], base_t + ka), (lo_ids[kb], base_t + kb)])
    write_single(os.path.join(out_dir, 'head_skin.obj'), np.array(new_v), np.array(new_t), new_f)
    write_single(os.path.join(out_dir, 'head_hair.obj'), hv, ht, hf)
    return {'head_dy': float(dy), 'head_dz': float(dz), 'head_top': float(top_z), 'stub_z': float(stub_z)}

def fit_hair_mhclo(name, body_verts):
    """Fit an MPFB CC0 hair mhclo to the Anny makehuman-topology body vertices. Return pos, faces."""
    path = os.path.join(MPFB, 'hair', name, name + '.mhclo')
    mh = v9_mhclo.Mhclo(path)
    pos = mh.fit(body_verts).astype(np.float64)
    vs, vts, fs = parse_obj(mh.obj_file)
    faces = []
    for cs in fs:
        faces.append([(c[0], c[1]) for c in cs])
    return pos, np.array(vts), faces

def fit_cloth_mhclo(mhclo_path, body_verts, offset=0.0):
    mh = v9_mhclo.Mhclo(mhclo_path)
    pos = mh.fit(body_verts).astype(np.float64)
    vs, vts, fs = parse_obj(mh.obj_file)
    return pos, np.array(vts), fs

def build_body_obj(out_dir, ph, lc, rb_id='rb01', pose='natural'):
    """Generate female Anny body with natural pose, cut at neck, write body_full.obj + head + info."""
    m = C.get_model()
    pk = C.ph_tensors(ph)
    lk = C.lc_tensors(lc)
    labels = list(m.bone_labels)
    pose_t = torch.eye(4)[None, None].repeat(1, m.bone_count, 1, 1)
    if pose == 'natural':
        for bn, rv in POSE_DELTAS.items():
            i = labels.index(bn)
            pose_t[0, i, :3, :3] = roma.rotvec_to_rotmat(torch.tensor(rv, dtype=torch.float32))
    out = m(pose_parameters=pose_t, phenotype_kwargs=pk, local_changes_kwargs=lk)
    v = out['vertices'][0].detach().cpu().numpy().astype(np.float32).copy()
    zmin = v[:C.BODY_V, 2].min(); v[:, 2] -= zmin
    body_top = float(v[:C.BODY_V, 2].max())
    top_z = body_top
    cut_z = float(os.environ.get('CUT_Z', body_top - 0.286)) if False else body_top - 0.286
    sl = v[:C.BODY_V]
    sel = sl[(sl[:, 2] > cut_z - 0.02) & (sl[:, 2] <= cut_z) & (np.abs(sl[:, 0]) < 0.08)]
    neck_y = float((sel[:, 1].min() + sel[:, 1].max()) / 2)
    stub_z = cut_z - 0.06
    faces = m.faces.detach().cpu().numpy().astype(np.int32)   # quads
    uv = m.texture_coordinates.detach().cpu().numpy().astype(np.float32)
    fti = m.face_texture_coordinate_indices.detach().cpu().numpy().astype(np.int32)
    # cut body faces at z < cut_z
    nv = [list(x) for x in v]
    nt = [list(x) for x in uv]
    edge_cache = {}
    def cut_vertex(a, b, ta, tb, za, zb):
        key = tuple(sorted((a, b)))
        if key in edge_cache: return edge_cache[key]
        t = (cut_z - za) / (zb - za) if abs(zb - za) > 1e-9 else 0.0
        p = np.array(v[a]) + t * (np.array(v[b]) - np.array(v[a])); p[2] = cut_z
        vi = len(nv); nv.append(list(p))
        if ta is not None and tb is not None:
            u2 = np.array(uv[ta]) + t * (np.array(uv[tb]) - np.array(uv[ta]))
            ti = len(nt); nt.append(list(u2))
        else: ti = None
        edge_cache[key] = (vi, ti); return vi, ti
    body_f = []
    for fi, face in enumerate(faces):
        if any(int(i) >= C.BODY_V for i in face): continue
        poly = [(int(face[k]), int(fti[fi][k])) for k in range(len(face))]
        zs = [nv[vi][2] for vi, _ in poly]
        if max(zs) <= cut_z: body_f.append(poly); continue
        if min(zs) >= cut_z: continue
        res = []; n = len(poly)
        for k in range(n):
            a, ta = poly[k]; b, tb = poly[(k + 1) % n]
            za, zb = nv[a][2], nv[b][2]
            ina = za <= cut_z; inb = zb <= cut_z
            if ina:
                res.append((a, ta))
                if not inb: res.append(cut_vertex(a, b, ta, tb, za, zb))
            elif inb:
                res.append(cut_vertex(a, b, ta, tb, za, zb))
        if len(res) >= 3: body_f.append(res)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'body_full.obj'), 'w') as f:
        for x, y, z in nv: f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for u, vv in nt: f.write(f"vt {u:.6f} {vv:.6f}\n")
        for cs in body_f:
            f.write("f " + " ".join(f"{vi+1}/{ti+1}" if ti is not None else f"{vi+1}" for vi, ti in cs) + "\n")
    # also write uncut Anny body with head (makehuman head, own skin texture + MPFB eyes/brows/lashes/hair works)
    with open(os.path.join(out_dir, 'body_uncut.obj'), 'w') as f:
        for x, y, z in v: f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for u, vv in uv: f.write(f"vt {u:.6f} {vv:.6f}\n")
        for fi, face in enumerate(faces):
            if any(int(i) >= C.BODY_V for i in face): continue
            f.write("f " + " ".join(f"{int(face[k])+1}/{int(fti[fi][k])+1}" for k in range(len(face))) + "\n")
    extra = build_head_with_stub(os.path.join(HEAD_SRC, f'head_rb_{rb_id}'), out_dir, top_z, neck_y, stub_z)
    info = {'height': body_top, 'rb_id': rb_id, 'cut_z': cut_z, 'neck_y': neck_y, **extra,
            'phenotypes': {k: round(float(x), 4) for k, x in ph.items()},
            'local_changes': {k: round(float(x), 4) for k, x in lc.items()}, 'pose': pose}
    # full Anny vertex array (body + helper), z-shifted to ground, for mhclo fitting of clothes/hair/eyes
    body_full = v.astype(np.float32)
    json.dump(info, open(os.path.join(out_dir, 'info.json'), 'w'), indent=1)
    return info, body_full

def write_fitted_mesh(out_path, pos, vts, faces):
    with open(out_path, 'w') as f:
        for x, y, z in pos: f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for u, v in vts: f.write(f"vt {u:.6f} {v:.6f}\n")
        for cs in faces:
            f.write("f " + " ".join((f"{vi+1}/{ti+1}" if ti is not None else f"{vi+1}") for vi, ti in cs) + "\n")

if __name__ == '__main__':
    ph = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5, cupsize=0.5, firmness=0.5, african=0.0, asian=1.0, caucasian=0.0)
    outd = os.path.join(C.OUT, 'appearance', 'test_scene')
    info, body_hm = build_body_obj(outd, ph, {}, 'rb01')
    print(info)
    # MPFB parts fitted onto full Anny vertex array (mesh indices refer to the full hm08 basemesh)
    for part, rel in [('eyes','eyes/high-poly/high-poly.mhclo'),('brows','eyebrows/eyebrow001/eyebrow001.mhclo'),('lashes','eyelashes/eyelashes01/eyelashes01.mhclo')]:
        pos, vts, fs = fit_cloth_mhclo(os.path.join(MPFB, rel), body_hm)
        write_fitted_mesh(os.path.join(outd, f'{part}.obj'), pos, vts, fs)
    # hair test
    for hn in ['short01', 'short02', 'bob02', 'bob01', 'long01']:
        pos, vts, fs = fit_hair_mhclo(hn, body_hm)
        print(hn, pos.shape, 'bbox', pos.min(0).round(3), pos.max(0).round(3))
        write_fitted_mesh(os.path.join(outd, f'hair_{hn}.obj'), pos, vts, fs)
    # tee/pants test using v9 assets
    tee = f'{CLOTH}/shirts01/clothes/joepal_crude_t-shirt_female/joepal_crude_t-shirt_female.mhclo'
    pants = f'{CLOTH}/pants01/clothes/toigo_wool_pants/toigo_wool_pants.mhclo'
    for nm, mp in [('tee', tee), ('pants', pants)]:
        pos, vts, fs = fit_cloth_mhclo(mp, body_hm)
        print(nm, pos.shape, 'bbox', pos.min(0).round(3), pos.max(0).round(3))
        write_fitted_mesh(os.path.join(outd, f'{nm}.obj'), pos, vts, fs)
