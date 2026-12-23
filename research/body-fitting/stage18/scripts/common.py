"""Stage 17 (Asia body fitting) shared helpers.

Anny makehuman-topology all-phenotype model.
- exact_measure(): independent numpy/scipy measurement on the 3D body mesh
  (closed-section convex-hull contours + skeleton lengths). Used for final acceptance.
- proxy_measure(): fully differentiable torch implementation of the SAME
  definitions (edge-plane intersections + smooth support-function perimeter),
  used for optimization. Validated against exact_measure separately.
All internal units metres; reported measurements centimetres.
"""
import os, json, time
import numpy as np
import torch
from scipy.spatial import ConvexHull

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'out')
BODY_V = 13380  # makehuman base body vertex group; helper meshes >=13380 excluded

_MODEL = None
def get_model():
    global _MODEL
    if _MODEL is None:
        import anny
        _MODEL = anny.Anny(topology='makehuman', rig='makehuman',
                           local_changes='all', phenotypes='all')
    return _MODEL

NEUTRAL_PHENO = dict(gender=0.0, age=0.5, muscle=0.5, weight=0.5, height=0.5,
                     proportions=0.5, cupsize=0.5, firmness=0.5,
                     african=0.0, asian=0.5, caucasian=0.5)

def neutral(asian=0.5, caucasian=0.5, **kw):
    p = dict(NEUTRAL_PHENO); p.update(asian=asian, caucasian=caucasian); p.update(kw); return p

def ph_tensors(ph=None, grad_keys=()):
    m = get_model()
    p = dict(NEUTRAL_PHENO)
    if ph: p.update(ph)
    out = {}
    for k in m.phenotype_labels:
        t = torch.tensor([float(p.get(k, 0.5))], dtype=torch.float32)
        if k in grad_keys: t.requires_grad_(True)
        out[k] = t
    return out

def lc_tensors(lc=None, grad_keys=()):
    m = get_model()
    out = {}
    for k, v in (lc or {}).items():
        if k not in m.local_change_labels:
            raise KeyError('unknown local change ' + k)
        t = torch.tensor([float(v)], dtype=torch.float32)
        if k in grad_keys: t.requires_grad_(True)
        out[k] = t
    return out

def forward(ph=None, lc=None, grad_pheno=(), grad_lc=()):
    m = get_model()
    pk = ph_tensors(ph, grad_keys=grad_pheno)
    lk = lc_tensors(lc, grad_keys=grad_lc)
    out = m(pose_parameters=None, phenotype_kwargs=pk, local_changes_kwargs=lk)
    return out, pk, lk

def body_vertices(out):
    return out['vertices'][0, :BODY_V]

# ---- cached topology ----
_TOPO = {}
def topology():
    if _TOPO: return _TOPO
    m = get_model()
    faces = m.get_triangular_faces().detach().cpu().numpy().astype(np.int64)
    body_f = faces[(faces < BODY_V).all(axis=1)]
    vi = m.vertex_bone_indices.detach().cpu().numpy()
    vw = m.vertex_bone_weights.detach().cpu().numpy()
    bl = list(m.bone_labels)
    armidx = [i for i, b in enumerate(bl) if any(k in b for k in ['upperarm', 'lowerarm', 'wrist', 'finger', 'metacarpal'])]
    armw = np.zeros(len(vw), dtype=np.float32)
    for j in range(vw.shape[1]):
        armw += np.where(np.isin(vi[:, j], armidx), vw[:, j], 0.0)
    armw = armw[:BODY_V].astype(np.float32)
    leg_bones = [i for i, b in enumerate(bl) if any(k in b for k in ['upperleg', 'lowerleg', 'foot', 'toe'])]
    legw = np.zeros(len(vw), dtype=np.float32)
    for j in range(vw.shape[1]):
        legw += np.where(np.isin(vi[:, j], leg_bones), vw[:, j], 0.0)
    legw = legw[:BODY_V].astype(np.float32)
    def edges_of(fs):
        e = np.concatenate([fs[:, [0, 1]], fs[:, [1, 2]], fs[:, [2, 0]]], axis=0)
        e.sort(axis=1)
        return np.unique(e, axis=0)
    torso_f = body_f[(armw[body_f].max(axis=1) < 0.5)]
    _TOPO.update(body_f=body_f, torso_f=torso_f, armw=armw, legw=legw,
                 torso_edges=edges_of(torso_f), body_edges=edges_of(body_f))
    return _TOPO

# ---------------- exact measurement (numpy) ----------------
def _section_points_np(verts, edges, z):
    za = verts[edges[:, 0], 2]; zb = verts[edges[:, 1], 2]
    mask = ((za - z) * (zb - z) < 0) | ((za == z) | (zb == z))
    if not mask.any(): return None
    e = edges[mask]
    za = verts[e[:, 0], 2]; zb = verts[e[:, 1], 2]
    denom = (zb - za)
    t = np.where(np.abs(denom) > 1e-12, (z - za) / np.where(np.abs(denom) > 1e-12, denom, 1.0), 0.0)
    p = verts[e[:, 0], :2] + t[:, None] * (verts[e[:, 1], :2] - verts[e[:, 0], :2])
    # drop edges lying exactly in plane duplicate endpoints not needed
    return p

def _section_loops_np(verts, faces, z):
    """Connected 2D contour loops of the mesh at plane z (numpy, exact topologically).

    Each crossing triangle has 1 or 2 vertices above the plane and yields 2 edge
    crossing points on its crossing edges. Crossing points are deduplicated by mesh
    edge key and loops are the connected components of the edge-adjacency graph.
    Returns list of dicts {pts (N,2), perim_m (convex hull perimeter), contour_m
    (true closed polyline length), x_ext, x_ctr, y_min, y_max, depth}.
    """
    vz = verts[:, 2]
    fz = vz[faces]
    fmin = fz.min(axis=1); fmax = fz.max(axis=1)
    fids = np.nonzero(((fmin < z) & (fmax > z)) | ((fmin == z) & (fmax > z)) | ((fmin < z) & (fmax == z)))[0]
    if len(fids) == 0:
        return []
    tri = faces[fids]
    zs = fz[fids]
    above = (zs > z) | (zs == z)
    n_above = above.sum(axis=1)
    ok = (n_above == 1) | (n_above == 2)
    tri = tri[ok]; above = above[ok]; n_above = n_above[ok]
    if len(tri) == 0:
        return []
    order = np.argsort(~above, axis=1, kind='stable')  # rows with above vertices first
    tri_s = np.take_along_axis(tri, order, axis=1)     # (M,3)
    s0 = tri_s[:, 0]; s1 = tri_s[:, 1]; s2 = tri_s[:, 2]
    k1 = n_above == 1
    a1 = np.where(k1, s0, s0); b1 = np.where(k1, s1, s2)
    a2 = np.where(k1, s0, s1); b2 = np.where(k1, s2, s2)
    NF = 4000000
    def ekey(a, b):
        return np.minimum(a, b).astype(np.int64) * NF + np.maximum(a, b).astype(np.int64)
    keys = np.concatenate([ekey(a1, b1), ekey(a2, b2)])
    uniq, inv = np.unique(keys, return_inverse=True)
    ua = (uniq // NF).astype(np.int64); ub = (uniq % NF).astype(np.int64)
    za = vz[ua].astype(np.float64); zb = vz[ub].astype(np.float64)
    den = zb - za
    t = np.where(np.abs(den) > 1e-15, (z - za) / np.where(np.abs(den) > 1e-15, den, 1.0), 0.0)
    pts_xy = verts[ua, :2].astype(np.float64) + t[:, None] * (verts[ub, :2].astype(np.float64) - verts[ua, :2].astype(np.float64))
    M = len(tri)
    s_first = inv[:M].tolist(); s_second = inv[M:].tolist()
    parent = list(range(len(uniq)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for a, b in zip(s_first, s_second):
        ra, rb = find(a), find(b)
        if ra != rb: parent[max(ra, rb)] = min(ra, rb)
    adj = [[] for _ in range(len(uniq))]
    for a, b in zip(s_first, s_second):
        adj[a].append(b); adj[b].append(a)
    comps = {}
    for i in range(len(uniq)):
        comps.setdefault(find(i), []).append(i)
    out = []
    for keys_c in comps.values():
        if len(keys_c) < 3:
            continue
        p = pts_xy[keys_c]
        per = _hull_perim(p)
        start = keys_c[0]; prev = -1; cur = start; walk = [start]
        for _ in range(len(keys_c) + 2):
            nx = [w for w in adj[cur] if w != prev]
            if not nx:
                break
            n = nx[0]
            if n == start:
                break
            walk.append(n); prev, cur = cur, n
        contour = float('nan')
        if len(walk) >= 3:
            q = pts_xy[walk]
            contour = float(np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1).sum())
        out.append(dict(pts=p, perim_m=per, contour_m=contour,
                        x_ext=float(p[:,0].max()-p[:,0].min()),
                        x_ctr=float((p[:,0].max()+p[:,0].min())/2),
                        y_min=float(p[:,1].min()), y_max=float(p[:,1].max()),
                        depth=float(p[:,1].max()-p[:,1].min())))
    return out


def _hull_points(p):
    # p: (N,2) points on a section. Keep single largest connected contour? Edges include all components.
    if p is None or len(p) < 3: return None
    # torso contour only: keep points near torso (|x|<0.24) and central y
    # caller filters
    try:
        h = ConvexHull(p)
    except Exception:
        return None
    q = p[h.vertices]
    return q

def _hull_perim(p):
    q = _hull_points(p)
    if q is None: return float('nan')
    return float(np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1).sum())

def _torso_points(p, xlo=0.15, xhi=0.42):
    if p is None: return None
    # centered combined left/right halves at crotch levels where legs separate:
    # keep points that belong to torso contour (|x| < 0.24) and either single loop
    if np.abs(p[:, 0]).max() > 0.30:  # hands/arms present
        sel = np.abs(p[:, 0]) < 0.26
        p = p[sel]
    if len(p) < 3: return None
    xext = p[:, 0].max() - p[:, 0].min()
    if xext < xlo or xext > xhi: return None
    return p

def landmarks_np(out):
    bl = list(get_model().bone_labels)
    heads = out['rest_bone_heads'][0].detach().cpu().numpy()
    tails = out['rest_bone_tails'][0].detach().cpu().numpy()
    return dict(
        crotch_z=float(0.5 * (tails[bl.index('upperleg01.L'), 2] + tails[bl.index('upperleg01.R'), 2])),
        neck_z=float(heads[bl.index('neck01'), 2]),
        shoulder_joint_z=float(0.5 * (heads[bl.index('upperarm01.L'), 2] + heads[bl.index('upperarm01.R'), 2])),
        head_top=float(tails[bl.index('head'), 2]),
    )

def _edges_of_faces(faces):
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=0)
    e.sort(axis=1)
    return np.unique(e, axis=0)

def exact_measure(verts, out=None, faces=None):
    """Independent exact measurement (numpy, topologically separated closed-section contours).

    Definitions:
      height: body mesh z extent (soles to vertex).
      bust: torso contour convex-hull perimeter at height of maximum anterior chest
            protrusion (min y) within 0.68-0.735 H.
      waist: minimum torso convex-hull perimeter within 0.57-0.66 H.
      hip: maximum torso convex-hull perimeter within 0.47-0.56 H.
      shoulder_width: x-extent of full-body section at 0.82 H (surface breadth proxy).
      thigh: left-leg convex-hull perimeter at 0.43 H (fixed fraction; see report).
      leg_length: crotch skeleton z - mesh floor (mesh fallback if out absent).
      torso_length: neck01 head z - crotch skeleton z.
      depth/width: y-extent / x-extent of contour at that level.
    """
    if isinstance(verts, torch.Tensor):
        verts = verts.detach().cpu().numpy()
    verts = np.asarray(verts, dtype=np.float64)
    if faces is not None:
        faces = np.asarray(faces)
        T = {'body_f': faces}
    else:
        T = topology()
        faces = T['body_f']
    z = verts[:, 2]
    z0, z1 = float(z.min()), float(z.max()); H = z1 - z0
    res = {'height_cm': H * 100.0}

    def torso_loop_at(frac):
        loops = _section_loops_np(verts, faces, z0 + frac * H)
        cand = [l for l in loops if abs(l['x_ctr']) < 0.04 and 0.15 < l['x_ext'] < 0.50]
        if not cand: return None
        return max(cand, key=lambda l: l['perim_m'])

    best = None
    for f in BUST_LEVELS:
        tl = torso_loop_at(f)
        if tl is None: continue
        if best is None or tl['y_min'] < best[0]['y_min']:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(bust_cm=tl['perim_m']*100, bust_contour_cm=tl.get('contour_m', float('nan'))*100,
                   bust_width_cm=tl['x_ext']*100, bust_depth_cm=tl['depth']*100, _bust_frac=float(f))
    else:
        res.update(bust_cm=float('nan'), bust_width_cm=float('nan'), bust_depth_cm=float('nan'))
    best = None
    for f in WAIST_LEVELS:
        tl = torso_loop_at(f)
        if tl is None: continue
        if best is None or tl['perim_m'] < best[0]['perim_m']:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(waist_cm=tl['perim_m']*100, waist_contour_cm=tl.get('contour_m', float('nan'))*100,
                   waist_width_cm=tl['x_ext']*100, waist_depth_cm=tl['depth']*100, _waist_frac=float(f))
    else:
        res.update(waist_cm=float('nan'), waist_width_cm=float('nan'), waist_depth_cm=float('nan'))
    best = None
    for f in HIP_LEVELS:
        tl = torso_loop_at(f)
        if tl is None: continue
        if best is None or tl['perim_m'] > best[0]['perim_m']:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(hip_cm=tl['perim_m']*100, hip_contour_cm=tl.get('contour_m', float('nan'))*100,
                   hip_width_cm=tl['x_ext']*100, hip_depth_cm=tl['depth']*100, pelvis_width_cm=tl['x_ext']*100,
                   _hip_frac=float(f))
    else:
        res.update(hip_cm=float('nan'), hip_width_cm=float('nan'), hip_depth_cm=float('nan'), pelvis_width_cm=float('nan'))
    # shoulder: full body section x extent at 0.82 H
    loops = _section_loops_np(verts, faces, z0 + 0.82 * H)
    if loops:
        xmin = min(l['x_ctr'] - l['x_ext'] / 2 for l in loops)
        xmax = max(l['x_ctr'] + l['x_ext'] / 2 for l in loops)
        res['shoulder_width_cm'] = float((xmax - xmin) * 100)
    else:
        res['shoulder_width_cm'] = float('nan')
    # lengths
    if out is not None:
        lm = landmarks_np(out)
        crotch_z = lm['crotch_z']; neck_z = lm['neck_z']
    else:
        crotch_z = _crotch_mesh(verts, T, z0, H); neck_z = None
    res['leg_length_cm'] = (crotch_z - z0) * 100
    if neck_z is not None:
        res['torso_length_cm'] = (neck_z - crotch_z) * 100
        res['neck_height_cm'] = (neck_z - z0) * 100
    # thigh: left leg contour at 0.43 H
    loops = _section_loops_np(verts, faces, z0 + 0.43 * H)
    leg = [l for l in loops if l['x_ctr'] > 0.02 and l['x_ext'] < 0.25]
    if leg:
        res['thigh_cm'] = max(l['perim_m'] for l in leg) * 100
    else:
        res['thigh_cm'] = float('nan')
    return res

def _crotch_mesh(verts, T, z0, H):
    faces = T.get('body_f')
    lo, hi = z0 + 0.36 * H, z0 + 0.55 * H
    for _ in range(20):
        mid = (lo + hi) / 2
        loops = _section_loops_np(verts, faces, mid) if faces is not None else []
        cand = [l for l in loops if abs(l['x_ctr']) < 0.04 and 0.15 < l['x_ext'] < 0.42]
        if cand:
            hi = mid
        else:
            lo = mid
    return hi

BUST_LEVELS = [round(0.670 + 0.005 * i, 3) for i in range(22)]  # 0.670..0.775
WAIST_LEVELS = [round(0.570 + 0.005 * i, 3) for i in range(19)]  # 0.570..0.660
HIP_LEVELS = [round(0.470 + 0.005 * i, 3) for i in range(19)]    # 0.470..0.560

EXACT_KEYS = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm',
              'thigh_cm', 'leg_length_cm',
              'bust_width_cm', 'bust_depth_cm', 'waist_width_cm', 'waist_depth_cm',
              'hip_width_cm', 'hip_depth_cm', 'pelvis_width_cm']

def _fill_leg_length_not_usable(verts, T, z0, H):
    return _crotch_mesh(verts, T, z0, H)

# ---------------- differentiable proxy (torch) ----------------
_DIRS = None
def _dirs(K=48):
    global _DIRS
    if _DIRS is None:
        th = torch.linspace(0, 2*np.pi, K+1)[:-1]
        _DIRS = torch.stack([torch.cos(th), torch.sin(th)], dim=1)  # (K,2)
    return _DIRS

def _edges_tensor(edges):
    if not hasattr(_edges_tensor, 'cache'): _edges_tensor.cache = {}
    k = id(edges)
    if k not in _edges_tensor.cache:
        _edges_tensor.cache[k] = torch.as_tensor(edges, dtype=torch.long)
    return _edges_tensor.cache[k]

def _slice_torch(verts, edges, zt):
    """Differentiable edge-plane intersection points (x,y) at plane z=zt (scalar tensor)."""
    edges = _edges_tensor(edges)
    va = verts[edges[:, 0]]; vb = verts[edges[:, 1]]
    za = va[:, 2]; zb = vb[:, 2] if False else vb[:, 2]
    # crossing mask (detached): choose edges strictly straddling or touching
    mask = ((za - zt) * (zb - zt) <= 0) & (torch.abs(za - zb) > 1e-9)
    e = edges[mask]
    if e.numel() == 0: return None
    va = verts[e[:, 0]]; vb = verts[e[:, 1]]
    za = va[:, 2]; zb = vb[:, 2]
    t = ((zt - za) / (zb - za)).unsqueeze(1).to(va.dtype)
    return va[:, :2] + t * (vb[:, :2] - va[:, :2])

def _support_perim(pts, beta=1500.0, dirs=None):
    """Smooth convex-hull perimeter via support function integral.
    pts: (N,2) tensor. Returns scalar tensor in metres (approximates hull perimeter)."""
    d = (_dirs() if dirs is None else dirs).to(pts.dtype)
    s = pts @ d.T           # (N,K)
    m = s.max(dim=0, keepdim=True).values
    h = (torch.logsumexp(beta * (s - m), dim=0) / beta + m.squeeze(0))
    return h.mean() * 2 * np.pi

def _support_extent(pts, beta=2500.0):
    d = _dirs().to(pts.dtype)
    s = pts @ d.T
    m = s.max(dim=0, keepdim=True).values
    h = torch.logsumexp(beta * (s - m), dim=0) / beta + m.squeeze(0)
    # h[0] = +x support, h[K/2] = -x support
    K = d.shape[0]
    width = h[0] + h[K // 2]
    depth = h[K // 4] + h[3 * K // 4]
    return width, depth

def _torso_slice_torch(verts, T, z0, H, frac, xtrue=0.25):
    zt = z0 + frac * H
    pts = _slice_torch(verts, T['torso_edges'], zt)
    if pts is None: return None
    # mask by current x width (detached selection is okay)
    mask = torch.abs(pts[:, 0]) < xtrue
    pts = pts[mask]
    if pts.shape[0] < 3: return None
    w = float((pts[:, 0].max() - pts[:, 0].min()).detach())
    if w < 0.15: return None
    return pts

def proxy_measure(out_or_verts, out=None, beta=1500.0):
    """Differentiable approximation of exact_measure (returns cm-scaled tensors).

    Uses the same definitions: bust=min-y level in band, waist=min perimeter,
    hip=max perimeter, shoulder=0.82H full-body x extent, lengths from skeleton,
    thigh=left leg at crotch-0.04H. Sections are exact edge-plane intersections;
    perimeter uses smooth support function (validated vs scipy ConvexHull).
    """
    if isinstance(out_or_verts, dict):
        out = out_or_verts
        verts = out['vertices'][0, :BODY_V]
    else:
        verts = out_or_verts
    T = topology()
    z = verts[:, 2]
    z0 = z.min(); z1 = z.max(); H = z1 - z0
    res = {'height_cm': H * 100.0}
    miny = None
    for f in BUST_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8: continue
        ymin = pts[:, 1].min()
        if miny is None or bool((ymin < miny[0]).detach()):
            miny = (ymin, pts)
    if miny is not None:
        res['bust_cm'] = _support_perim(miny[1], beta=beta) * 100.0
        res['bust_width_cm'], res['bust_depth_cm'] = [v * 100.0 for v in _support_extent(miny[1], beta=beta * 1.5)]
    # waist min over levels
    per_min = None
    for f in WAIST_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8: continue
        per = _support_perim(pts, beta=beta)
        if per_min is None or bool((per < per_min[0]).detach()):
            per_min = (per, pts)
    if per_min is not None:
        res['waist_cm'] = per_min[0] * 100.0
        res['waist_width_cm'], res['waist_depth_cm'] = [v * 100.0 for v in _support_extent(per_min[1], beta=beta * 1.5)]
    per_max = None
    for f in HIP_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8: continue
        per = _support_perim(pts, beta=beta)
        if per_max is None or bool((per > per_max[0]).detach()):
            per_max = (per, pts)
    if per_max is not None:
        res['hip_cm'] = per_max[0] * 100.0
        res['hip_width_cm'], res['hip_depth_cm'] = [v * 100.0 for v in _support_extent(per_max[1], beta=beta * 1.5)]
        res['pelvis_width_cm'] = res['hip_width_cm']
    # shoulder 0.82H full body x extent
    psh = _slice_torch(verts, T['body_edges'], z0 + 0.82 * H)
    if psh is not None and psh.shape[0] >= 3:
        w, _ = _support_extent(psh, beta=2500.0)
        res['shoulder_width_cm'] = w * 100.0
    # lengths from skeleton
    bl = list(get_model().bone_labels)
    if out is not None:
        crotch_z = 0.5 * (out['rest_bone_tails'][0, bl.index('upperleg01.L'), 2] +
                          out['rest_bone_tails'][0, bl.index('upperleg01.R'), 2])
        neck_z = out['rest_bone_heads'][0, bl.index('neck01'), 2]
        res['leg_length_cm'] = (crotch_z - z0) * 100.0
        res['torso_length_cm'] = (neck_z - crotch_z) * 100.0
    else:
        crotch_z = None
    pt = _slice_torch(verts, T['body_edges'], z0 + 0.43 * H)
    if pt is not None:
        pt = pt[(pt[:, 0] > 0.012) & (pt[:, 0] < 0.30)]
    if pt is not None and pt.shape[0] >= 3:
        res['thigh_cm'] = _support_perim(pt, beta=beta) * 100.0
    return res

PROXY_KEYS = ['height_cm', 'bust_cm', 'waist_cm', 'hip_cm', 'shoulder_width_cm',
              'thigh_cm', 'leg_length_cm', 'torso_length_cm']
