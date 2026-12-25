"""Anny fitting engine for the avatar worker (ported from Stage 17-19 research).

Differences from the research scripts (all documented in the Stage 20C report):
- Uses `skinning_method="lbs"` and only the 9 fitted local changes + the 4
  fitted phenotypes, avoiding the optional `warp-lang` dependency (verified
  numerically identical fit on the Stage 20 benchmark) and cutting peak RSS
  from ~930 MB to ~590 MB.
- No module-level output directories; deterministic pure functions.
- Measurement definitions are unchanged: exact numpy/scipy section contours
  for final acceptance, differentiable torch proxy for optimization.
"""

from __future__ import annotations

import os
import time
from typing import Any

BODY_V = 13380
MODEL_VERSION = "anny-0.6.2"

NEUTRAL_PHENO = dict(
    gender=0.0,
    age=0.5,
    muscle=0.5,
    weight=0.5,
    height=0.5,
    proportions=0.5,
    cupsize=0.5,
    firmness=0.5,
    african=0.0,
    asian=0.5,
    caucasian=0.5,
)

BASE_PH_C = dict(
    gender=1.0,
    age=2 / 3,
    muscle=0.5,
    weight=0.5,
    height=0.5,
    proportions=0.5,
    cupsize=0.5,
    firmness=0.5,
    african=0.0,
    asian=1.0,
    caucasian=0.0,
)

TARGET_KEYS = [
    "height_cm",
    "bust_cm",
    "waist_cm",
    "hip_cm",
    "shoulder_width_cm",
    "thigh_cm",
    "leg_length_cm",
    "torso_length_cm",
    "bust_depth_cm",
    "waist_depth_cm",
    "hip_depth_cm",
    "bust_width_cm",
    "waist_width_cm",
    "hip_width_cm",
    "pelvis_width_cm",
]
TOL = {
    "height_cm": 0.5,
    "bust_cm": 1.5,
    "waist_cm": 1.5,
    "hip_cm": 1.5,
    "shoulder_width_cm": 1.0,
    "thigh_cm": 1.5,
    "leg_length_cm": 1.5,
    "torso_length_cm": 1.5,
    "bust_depth_cm": 2.0,
    "waist_depth_cm": 2.0,
    "hip_depth_cm": 2.0,
    "bust_width_cm": 2.0,
    "waist_width_cm": 2.0,
    "hip_width_cm": 2.0,
    "pelvis_width_cm": 2.0,
}
PARAM_SPEC: dict[str, dict[str, tuple[float, float]]] = {
    "pheno": {
        "height": (0.05, 0.95),
        "weight": (0.05, 0.95),
        "muscle": (0.10, 0.90),
        "proportions": (0.20, 0.80),
    },
    "lc": {
        "measure-bust-circ-incr": (-0.8, 1.0),
        "measure-waist-circ-incr": (-0.8, 1.0),
        "measure-hips-circ-incr": (-0.8, 1.0),
        "measure-shoulder-dist-incr": (-0.8, 1.0),
        "measure-thigh-circ-incr": (-0.8, 1.0),
        "torso-scale-vert-incr": (-0.6, 0.9),
        "upperlegs-height-incr": (-0.6, 0.9),
        "torso-scale-depth-incr": (-0.8, 1.0),
        "hip-scale-depth-incr": (-0.8, 1.0),
    },
}
LC_KEYS = tuple(PARAM_SPEC["lc"].keys())
EXACT_KEYS = [
    "height_cm",
    "bust_cm",
    "waist_cm",
    "hip_cm",
    "shoulder_width_cm",
    "thigh_cm",
    "leg_length_cm",
    "bust_width_cm",
    "bust_depth_cm",
    "waist_width_cm",
    "waist_depth_cm",
    "hip_width_cm",
    "hip_depth_cm",
    "pelvis_width_cm",
]
PROXY_KEYS = [
    "height_cm",
    "bust_cm",
    "waist_cm",
    "hip_cm",
    "shoulder_width_cm",
    "thigh_cm",
    "leg_length_cm",
    "torso_length_cm",
]

BUST_LEVELS = [round(0.670 + 0.005 * i, 3) for i in range(22)]
WAIST_LEVELS = [round(0.570 + 0.005 * i, 3) for i in range(19)]
HIP_LEVELS = [round(0.470 + 0.005 * i, 3) for i in range(19)]


class _State:
    model = None
    topo: dict[str, Any] | None = None
    dirs = None


def reset_model() -> None:
    """Drop the cached model (tests)."""
    _State.model = None
    _State.topo = None
    _State.dirs = None


def get_model():
    if _State.model is None:
        import anny

        cache_dir = os.environ.get("ANNY_CACHE_DIR")
        if cache_dir:
            anny.paths.set_anny_cache_path(cache_dir)
        model_dir = (os.environ.get("ANNY_MODEL_DIR") or "").strip()
        extra: dict[str, Any] = {}
        if model_dir:
            extra["root_dir"] = model_dir
        _State.model = anny.Anny(
            topology="makehuman",
            rig="makehuman",
            local_changes=list(LC_KEYS),
            phenotypes="all",
            skinning_method="lbs",
            **extra,
        )
    return _State.model


def configure_runtime(*, torch_threads: int = 1) -> None:
    import torch

    torch.set_num_threads(torch_threads)


def _bounds_vec():
    import numpy as np

    keys = list(PARAM_SPEC["pheno"].keys()) + list(PARAM_SPEC["lc"].keys())
    lo = np.array(
        [PARAM_SPEC["pheno"][k][0] for k in PARAM_SPEC["pheno"]]
        + [PARAM_SPEC["lc"][k][0] for k in PARAM_SPEC["lc"]],
        dtype=np.float64,
    )
    hi = np.array(
        [PARAM_SPEC["pheno"][k][1] for k in PARAM_SPEC["pheno"]]
        + [PARAM_SPEC["lc"][k][1] for k in PARAM_SPEC["lc"]],
        dtype=np.float64,
    )
    return keys, lo, hi


KEYS, LO, HI = _bounds_vec()


def vec_to_params(x):
    import numpy as np

    x = np.clip(x, LO, HI)
    ph_over: dict[str, float] = {}
    lc: dict[str, float] = {}
    for i, key in enumerate(KEYS):
        if i < 4:
            ph_over[key] = float(x[i])
        else:
            lc[key] = float(x[i])
    return ph_over, lc


def initial_x():
    import numpy as np

    base = BASE_PH_C
    ph0 = {k: base[k] for k in PARAM_SPEC["pheno"]}
    lc0 = {k: 0.02 for k in PARAM_SPEC["lc"]}
    x = np.array(
        [ph0[k] for k in PARAM_SPEC["pheno"]] + [lc0[k] for k in PARAM_SPEC["lc"]],
        dtype=np.float64,
    )
    return x, base


def ph_tensors(ph=None, grad_keys=()):
    import torch

    model = get_model()
    p = dict(NEUTRAL_PHENO)
    if ph:
        p.update(ph)
    out = {}
    for k in model.phenotype_labels:
        t = torch.tensor([float(p.get(k, 0.5))], dtype=torch.float32)
        if k in grad_keys:
            t.requires_grad_(True)
        out[k] = t
    return out


def lc_tensors(lc=None, grad_keys=()):
    import torch

    model = get_model()
    out = {}
    for k, v in (lc or {}).items():
        if k not in model.local_change_labels:
            raise KeyError("unknown local change " + k)
        t = torch.tensor([float(v)], dtype=torch.float32)
        if k in grad_keys:
            t.requires_grad_(True)
        out[k] = t
    return out


def forward(ph=None, lc=None, grad_pheno=(), grad_lc=()):
    model = get_model()
    pk = ph_tensors(ph, grad_keys=grad_pheno)
    lk = lc_tensors(lc, grad_keys=grad_lc)
    out = model(pose_parameters=None, phenotype_kwargs=pk, local_changes_kwargs=lk)
    return out, pk, lk


def body_vertices(out):
    return out["vertices"][0, :BODY_V]


def topology() -> dict[str, Any]:
    if _State.topo is not None:
        return _State.topo
    import numpy as np

    model = get_model()
    faces = model.get_triangular_faces().detach().cpu().numpy().astype(np.int64)
    body_f = faces[(faces < BODY_V).all(axis=1)]
    vi = model.vertex_bone_indices.detach().cpu().numpy()
    vw = model.vertex_bone_weights.detach().cpu().numpy()
    bl = list(model.bone_labels)
    armidx = [
        i
        for i, b in enumerate(bl)
        if any(k in b for k in ["upperarm", "lowerarm", "wrist", "finger", "metacarpal"])
    ]
    armw = np.zeros(len(vw), dtype=np.float32)
    for j in range(vw.shape[1]):
        armw += np.where(np.isin(vi[:, j], armidx), vw[:, j], 0.0)
    armw = armw[:BODY_V].astype(np.float32)
    leg_bones = [
        i
        for i, b in enumerate(bl)
        if any(k in b for k in ["upperleg", "lowerleg", "foot", "toe"])
    ]
    legw = np.zeros(len(vw), dtype=np.float32)
    for j in range(vw.shape[1]):
        legw += np.where(np.isin(vi[:, j], leg_bones), vw[:, j], 0.0)
    legw = legw[:BODY_V].astype(np.float32)

    def edges_of(fs):
        e = np.concatenate([fs[:, [0, 1]], fs[:, [1, 2]], fs[:, [2, 0]]], axis=0)
        e.sort(axis=1)
        return np.unique(e, axis=0)

    torso_f = body_f[(armw[body_f].max(axis=1) < 0.5)]
    _State.topo = dict(
        body_f=body_f,
        torso_f=torso_f,
        armw=armw,
        legw=legw,
        torso_edges=edges_of(torso_f),
        body_edges=edges_of(body_f),
    )
    return _State.topo


# ---------------- exact measurement (numpy) ----------------


def _hull_perim(p):
    import numpy as np
    from scipy.spatial import ConvexHull

    if p is None or len(p) < 3:
        return float("nan")
    try:
        h = ConvexHull(p)
    except Exception:
        return float("nan")
    q = p[h.vertices]
    return float(np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1).sum())


def _section_loops_np(verts, faces, z):
    import numpy as np

    vz = verts[:, 2]
    fz = vz[faces]
    fmin = fz.min(axis=1)
    fmax = fz.max(axis=1)
    fids = np.nonzero(
        ((fmin < z) & (fmax > z)) | ((fmin == z) & (fmax > z)) | ((fmin < z) & (fmax == z))
    )[0]
    if len(fids) == 0:
        return []
    tri = faces[fids]
    zs = fz[fids]
    above = (zs > z) | (zs == z)
    n_above = above.sum(axis=1)
    ok = (n_above == 1) | (n_above == 2)
    tri = tri[ok]
    above = above[ok]
    n_above = n_above[ok]
    if len(tri) == 0:
        return []
    order = np.argsort(~above, axis=1, kind="stable")
    tri_s = np.take_along_axis(tri, order, axis=1)
    s0 = tri_s[:, 0]
    s1 = tri_s[:, 1]
    s2 = tri_s[:, 2]
    k1 = n_above == 1
    a1 = np.where(k1, s0, s0)
    b1 = np.where(k1, s1, s2)
    a2 = np.where(k1, s0, s1)
    b2 = np.where(k1, s2, s2)
    NF = 4000000

    def ekey(a, b):
        return np.minimum(a, b).astype(np.int64) * NF + np.maximum(a, b).astype(np.int64)

    keys = np.concatenate([ekey(a1, b1), ekey(a2, b2)])
    uniq, inv = np.unique(keys, return_inverse=True)
    ua = (uniq // NF).astype(np.int64)
    ub = (uniq % NF).astype(np.int64)
    za = vz[ua].astype(np.float64)
    zb = vz[ub].astype(np.float64)
    den = zb - za
    t = np.where(
        np.abs(den) > 1e-15,
        (z - za) / np.where(np.abs(den) > 1e-15, den, 1.0),
        0.0,
    )
    pts_xy = verts[ua, :2].astype(np.float64) + t[:, None] * (
        verts[ub, :2].astype(np.float64) - verts[ua, :2].astype(np.float64)
    )
    M = len(tri)
    s_first = inv[:M].tolist()
    s_second = inv[M:].tolist()
    parent = list(range(len(uniq)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in zip(s_first, s_second):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    adj: list[list[int]] = [[] for _ in range(len(uniq))]
    for a, b in zip(s_first, s_second):
        adj[a].append(b)
        adj[b].append(a)
    comps: dict[int, list[int]] = {}
    for i in range(len(uniq)):
        comps.setdefault(find(i), []).append(i)
    out = []
    for keys_c in comps.values():
        if len(keys_c) < 3:
            continue
        p = pts_xy[keys_c]
        per = _hull_perim(p)
        start = keys_c[0]
        prev = -1
        cur = start
        walk = [start]
        for _ in range(len(keys_c) + 2):
            nx = [w for w in adj[cur] if w != prev]
            if not nx:
                break
            n = nx[0]
            if n == start:
                break
            walk.append(n)
            prev, cur = cur, n
        contour = float("nan")
        if len(walk) >= 3:
            q = pts_xy[walk]
            contour = float(
                np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1).sum()
            )
        out.append(
            dict(
                pts=p,
                perim_m=per,
                contour_m=contour,
                x_ext=float(p[:, 0].max() - p[:, 0].min()),
                x_ctr=float((p[:, 0].max() + p[:, 0].min()) / 2),
                y_min=float(p[:, 1].min()),
                y_max=float(p[:, 1].max()),
                depth=float(p[:, 1].max() - p[:, 1].min()),
            )
        )
    return out


def landmarks_np(out) -> dict[str, float]:
    bl = list(get_model().bone_labels)
    heads = out["rest_bone_heads"][0].detach().cpu().numpy()
    tails = out["rest_bone_tails"][0].detach().cpu().numpy()
    return dict(
        crotch_z=float(
            0.5 * (tails[bl.index("upperleg01.L"), 2] + tails[bl.index("upperleg01.R"), 2])
        ),
        neck_z=float(heads[bl.index("neck01"), 2]),
        shoulder_joint_z=float(
            0.5 * (heads[bl.index("upperarm01.L"), 2] + heads[bl.index("upperarm01.R"), 2])
        ),
        head_top=float(tails[bl.index("head"), 2]),
    )


def _crotch_mesh(verts, T, z0, H):
    faces = T.get("body_f")
    lo, hi = z0 + 0.36 * H, z0 + 0.55 * H
    for _ in range(20):
        mid = (lo + hi) / 2
        loops = _section_loops_np(verts, faces, mid) if faces is not None else []
        cand = [l for l in loops if abs(l["x_ctr"]) < 0.04 and 0.15 < l["x_ext"] < 0.42]
        if cand:
            hi = mid
        else:
            lo = mid
    return hi


def exact_measure(verts, out=None, faces=None) -> dict[str, float]:
    """Independent exact measurement on the body mesh (metres in, cm out)."""
    import numpy as np

    if hasattr(verts, "detach"):
        verts = verts.detach().cpu().numpy()
    verts = np.asarray(verts, dtype=np.float64)
    if faces is not None:
        faces = np.asarray(faces)
        T = {"body_f": faces}
    else:
        T = topology()
        faces = T["body_f"]
    z = verts[:, 2]
    z0, z1 = float(z.min()), float(z.max())
    H = z1 - z0
    res: dict[str, float] = {"height_cm": H * 100.0}

    def torso_loop_at(frac):
        loops = _section_loops_np(verts, faces, z0 + frac * H)
        cand = [l for l in loops if abs(l["x_ctr"]) < 0.04 and 0.15 < l["x_ext"] < 0.50]
        if not cand:
            return None
        return max(cand, key=lambda l: l["perim_m"])

    best = None
    for f in BUST_LEVELS:
        tl = torso_loop_at(f)
        if tl is None:
            continue
        if best is None or tl["y_min"] < best[0]["y_min"]:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(
            bust_cm=tl["perim_m"] * 100,
            bust_contour_cm=tl.get("contour_m", float("nan")) * 100,
            bust_width_cm=tl["x_ext"] * 100,
            bust_depth_cm=tl["depth"] * 100,
            _bust_frac=float(f),
        )
    else:
        res.update(
            bust_cm=float("nan"),
            bust_width_cm=float("nan"),
            bust_depth_cm=float("nan"),
        )
    best = None
    for f in WAIST_LEVELS:
        tl = torso_loop_at(f)
        if tl is None:
            continue
        if best is None or tl["perim_m"] < best[0]["perim_m"]:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(
            waist_cm=tl["perim_m"] * 100,
            waist_contour_cm=tl.get("contour_m", float("nan")) * 100,
            waist_width_cm=tl["x_ext"] * 100,
            waist_depth_cm=tl["depth"] * 100,
            _waist_frac=float(f),
        )
    else:
        res.update(
            waist_cm=float("nan"),
            waist_width_cm=float("nan"),
            waist_depth_cm=float("nan"),
        )
    best = None
    for f in HIP_LEVELS:
        tl = torso_loop_at(f)
        if tl is None:
            continue
        if best is None or tl["perim_m"] > best[0]["perim_m"]:
            best = (tl, f)
    if best:
        tl, f = best
        res.update(
            hip_cm=tl["perim_m"] * 100,
            hip_contour_cm=tl.get("contour_m", float("nan")) * 100,
            hip_width_cm=tl["x_ext"] * 100,
            hip_depth_cm=tl["depth"] * 100,
            pelvis_width_cm=tl["x_ext"] * 100,
            _hip_frac=float(f),
        )
    else:
        res.update(
            hip_cm=float("nan"),
            hip_width_cm=float("nan"),
            hip_depth_cm=float("nan"),
            pelvis_width_cm=float("nan"),
        )
    loops = _section_loops_np(verts, faces, z0 + 0.82 * H)
    if loops:
        xmin = min(l["x_ctr"] - l["x_ext"] / 2 for l in loops)
        xmax = max(l["x_ctr"] + l["x_ext"] / 2 for l in loops)
        res["shoulder_width_cm"] = float((xmax - xmin) * 100)
    else:
        res["shoulder_width_cm"] = float("nan")
    if out is not None:
        lm = landmarks_np(out)
        crotch_z = lm["crotch_z"]
        neck_z = lm["neck_z"]
    else:
        crotch_z = _crotch_mesh(verts, T, z0, H)
        neck_z = None
    res["leg_length_cm"] = (crotch_z - z0) * 100
    if neck_z is not None:
        res["torso_length_cm"] = (neck_z - crotch_z) * 100
        res["neck_height_cm"] = (neck_z - z0) * 100
    loops = _section_loops_np(verts, faces, z0 + 0.43 * H)
    leg = [l for l in loops if l["x_ctr"] > 0.02 and l["x_ext"] < 0.25]
    if leg:
        res["thigh_cm"] = max(l["perim_m"] for l in leg) * 100
    else:
        res["thigh_cm"] = float("nan")
    return res


# ---------------- differentiable proxy (torch) ----------------


def _dirs(K=48):
    import numpy as np
    import torch

    if _State.dirs is None:
        th = torch.linspace(0, 2 * np.pi, K + 1)[:-1]
        _State.dirs = torch.stack([torch.cos(th), torch.sin(th)], dim=1)
    return _State.dirs


def _edges_tensor(edges, key):
    import torch

    cache = getattr(_edges_tensor, "cache", None)
    if cache is None:
        cache = {}
        _edges_tensor.cache = cache  # type: ignore[attr-defined]
    if key not in cache:
        cache[key] = torch.as_tensor(edges, dtype=torch.long)
    return cache[key]


def _slice_torch(verts, edges, zt, cache_key):
    import torch

    edges_t = _edges_tensor(edges, cache_key)
    va = verts[edges_t[:, 0]]
    vb = verts[edges_t[:, 1]]
    za = va[:, 2]
    zb = vb[:, 2]
    mask = ((za - zt) * (zb - zt) <= 0) & (torch.abs(za - zb) > 1e-9)
    e = edges_t[mask]
    if e.numel() == 0:
        return None
    va = verts[e[:, 0]]
    vb = verts[e[:, 1]]
    za = va[:, 2]
    zb = vb[:, 2]
    t = ((zt - za) / (zb - za)).unsqueeze(1).to(va.dtype)
    return va[:, :2] + t * (vb[:, :2] - va[:, :2])


def _support_perim(pts, beta=1500.0):
    import numpy as np
    import torch

    d = _dirs().to(pts.dtype)
    s = pts @ d.T
    m = s.max(dim=0, keepdim=True).values
    h = torch.logsumexp(beta * (s - m), dim=0) / beta + m.squeeze(0)
    return h.mean() * 2 * np.pi


def _support_extent(pts, beta=2500.0):
    import torch

    d = _dirs().to(pts.dtype)
    s = pts @ d.T
    m = s.max(dim=0, keepdim=True).values
    h = torch.logsumexp(beta * (s - m), dim=0) / beta + m.squeeze(0)
    K = d.shape[0]
    width = h[0] + h[K // 2]
    depth = h[K // 4] + h[3 * K // 4]
    return width, depth


def _torso_slice_torch(verts, T, z0, H, frac, xtrue=0.25):
    import torch

    zt = z0 + frac * H
    pts = _slice_torch(verts, T["torso_edges"], zt, "torso")
    if pts is None:
        return None
    mask = torch.abs(pts[:, 0]) < xtrue
    pts = pts[mask]
    if pts.shape[0] < 3:
        return None
    w = float((pts[:, 0].max() - pts[:, 0].min()).detach())
    if w < 0.15:
        return None
    return pts


def proxy_measure(out_or_verts, out=None, beta=1500.0):
    """Differentiable approximation of exact_measure (cm-scaled tensors)."""
    if isinstance(out_or_verts, dict):
        out = out_or_verts
        verts = out["vertices"][0, :BODY_V]
    else:
        verts = out_or_verts
    T = topology()
    z = verts[:, 2]
    z0 = z.min()
    z1 = z.max()
    H = z1 - z0
    res: dict[str, Any] = {"height_cm": H * 100.0}
    miny = None
    for f in BUST_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8:
            continue
        ymin = pts[:, 1].min()
        if miny is None or bool((ymin < miny[0]).detach()):
            miny = (ymin, pts)
    if miny is not None:
        res["bust_cm"] = _support_perim(miny[1], beta=beta) * 100.0
        res["bust_width_cm"], res["bust_depth_cm"] = [
            v * 100.0 for v in _support_extent(miny[1], beta=beta * 1.5)
        ]
    per_min = None
    for f in WAIST_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8:
            continue
        per = _support_perim(pts, beta=beta)
        if per_min is None or bool((per < per_min[0]).detach()):
            per_min = (per, pts)
    if per_min is not None:
        res["waist_cm"] = per_min[0] * 100.0
        res["waist_width_cm"], res["waist_depth_cm"] = [
            v * 100.0 for v in _support_extent(per_min[1], beta=beta * 1.5)
        ]
    per_max = None
    for f in HIP_LEVELS:
        pts = _torso_slice_torch(verts, T, z0, H, f)
        if pts is None or pts.shape[0] < 8:
            continue
        per = _support_perim(pts, beta=beta)
        if per_max is None or bool((per > per_max[0]).detach()):
            per_max = (per, pts)
    if per_max is not None:
        res["hip_cm"] = per_max[0] * 100.0
        res["hip_width_cm"], res["hip_depth_cm"] = [
            v * 100.0 for v in _support_extent(per_max[1], beta=beta * 1.5)
        ]
        res["pelvis_width_cm"] = res["hip_width_cm"]
    psh = _slice_torch(verts, T["body_edges"], z0 + 0.82 * H, "body")
    if psh is not None and psh.shape[0] >= 3:
        w, _ = _support_extent(psh, beta=2500.0)
        res["shoulder_width_cm"] = w * 100.0
    bl = list(get_model().bone_labels)
    if out is not None:
        crotch_z = 0.5 * (
            out["rest_bone_tails"][0, bl.index("upperleg01.L"), 2]
            + out["rest_bone_tails"][0, bl.index("upperleg01.R"), 2]
        )
        neck_z = out["rest_bone_heads"][0, bl.index("neck01"), 2]
        res["leg_length_cm"] = (crotch_z - z0) * 100.0
        res["torso_length_cm"] = (neck_z - crotch_z) * 100.0
    pt = _slice_torch(verts, T["body_edges"], z0 + 0.43 * H, "body")
    if pt is not None:
        pt = pt[(pt[:, 0] > 0.012) & (pt[:, 0] < 0.30)]
    if pt is not None and pt.shape[0] >= 3:
        res["thigh_cm"] = _support_perim(pt, beta=beta) * 100.0
    return res


def _loss_terms_proxy(proxy, targets, weights):
    loss = 0.0
    for k, tgt in targets.items():
        if k not in proxy:
            continue
        w = weights.get(k, 1.0) / (TOL[k] ** 2)
        loss = loss + ((proxy[k] - tgt) ** 2) * w
    return loss


def fit(
    targets: dict[str, float],
    *,
    staged: bool = True,
    max_stage_iters=(45, 45, 40, 45),
    lr: float = 0.035,
    prior_weight: float = 0.0,
    early_tol_factor: float = 0.35,
):
    """Fit a female Anny body to target dimensions (Method C, staged Adam)."""
    import numpy as np
    import torch

    t_start = time.time()
    x0, base = initial_x()
    x = x0.copy()
    if "height_cm" in targets:
        x[0] = float(np.clip(0.5 + (targets["height_cm"] - 167.3) / 220.0, 0.05, 0.95))
    prior_weight = prior_weight if prior_weight > 0 else 0.015
    prior_center = x0.copy()
    prior_center[0] = x[0]
    weights = {k: 1.0 for k in targets}

    idx = {k: i for i, k in enumerate(KEYS)}
    stage_pheno_h = [idx["height"]]
    stage_girths = [
        idx["measure-bust-circ-incr"],
        idx["measure-waist-circ-incr"],
        idx["measure-hips-circ-incr"],
        idx["measure-shoulder-dist-incr"],
        idx["weight"],
        idx["muscle"],
        idx["measure-thigh-circ-incr"],
    ]
    stage_lengths = [
        idx["torso-scale-vert-incr"],
        idx["upperlegs-height-incr"],
        idx["torso-scale-depth-incr"],
        idx["hip-scale-depth-incr"],
        idx["proportions"],
    ]
    stages = [stage_pheno_h, stage_girths, stage_lengths, list(range(len(KEYS)))]

    converged = False
    best_loss = float("inf")
    best_x = x.copy()
    best_iter = 0
    iters_total = 0
    stages_used = stages if staged else [list(range(len(KEYS)))]
    iters_list = max_stage_iters if staged else (sum(max_stage_iters),)
    lo_t = torch.tensor(LO, dtype=torch.float64)
    hi_t = torch.tensor(HI, dtype=torch.float64)

    for si, (_stage_idx, n_it) in enumerate(zip(stages_used, iters_list)):
        x_t = torch.tensor(x, dtype=torch.float64, requires_grad=True)
        opt = torch.optim.Adam([x_t], lr=lr * (0.65 if si > 0 else 1.0))
        for it in range(n_it):
            opt.zero_grad()
            xx = torch.clamp(x_t, lo_t, hi_t)
            x_np = xx.detach().numpy()
            ph_over, lc = vec_to_params(x_np)
            ph = dict(base)
            ph.update(ph_over)
            pk = ph_tensors(ph)
            lk = lc_tensors(lc)
            for i, k in enumerate(KEYS):
                if i < 4:
                    pk[k] = xx[i].reshape(1).to(torch.float32)
                else:
                    lk[k] = xx[i].reshape(1).to(torch.float32)
            out = get_model()(pose_parameters=None, phenotype_kwargs=pk, local_changes_kwargs=lk)
            proxy = proxy_measure(out)
            loss = _loss_terms_proxy(proxy, targets, weights)
            reg = 0.0
            for i in range(len(KEYS)):
                if i >= 4:
                    reg = reg + 0.004 * (xx[i] - 0.0) ** 2
                else:
                    reg = reg + 0.002 * (xx[i] - prior_center[i]) ** 2
            reg = reg + 0.002 * (xx[1] - 0.5) ** 2
            total = loss + reg
            total.backward()
            torch.nn.utils.clip_grad_norm_([x_t], 5.0)
            opt.step()
            iters_total += 1
            lval = float(total.detach())
            if lval < best_loss - 1e-6:
                best_loss = lval
                best_x = xx.detach().numpy().copy()
                best_iter = iters_total
            if it >= 8 and it % 4 == 0:
                errs = {
                    k: abs(float(proxy[k].detach()) - tgt)
                    for k, tgt in targets.items()
                    if k in proxy
                }
                if errs and all(errs[k] <= early_tol_factor * TOL[k] for k in errs):
                    converged = True
                    if lval <= best_loss + 1e-6:
                        best_loss = lval
                        best_x = xx.detach().numpy().copy()
                        best_iter = iters_total
                    break
        x = best_x.copy()

    x_final = best_x.copy()
    ph_over, lc = vec_to_params(x_final)
    ph = dict(base)
    ph.update(ph_over)
    out, _, _ = forward(ph, lc)
    v = body_vertices(out).detach().cpu().numpy().astype(np.float64)
    exact = exact_measure(v, out)
    proxy_final = proxy_measure(out)
    exact_cm = {
        k: float(exact.get(k, float("nan"))) if k in exact else float("nan")
        for k in TARGET_KEYS
    }
    proxy_cm = {k: float(proxy_final[k]) for k in TARGET_KEYS if k in proxy_final}
    errors: dict[str, float | None] = {}
    passed: dict[str, bool] = {}
    for k, tgt in targets.items():
        e = exact_cm.get(k, float("nan")) - tgt
        errors[k] = None if not np.isfinite(e) else round(float(e), 3)
        passed[k] = bool(np.isfinite(e) and abs(e) <= TOL[k])
    all_pass = all(passed.values()) if passed else False
    conv_proxy = all(
        abs(proxy_cm.get(k, float("nan")) - tgt) <= 0.4 * TOL[k]
        for k, tgt in targets.items()
    )
    geom = geometry_summary(v)
    elapsed = time.time() - t_start
    result = {
        "method": "C",
        "staged": staged,
        "targets": {k: float(val) for k, val in targets.items()},
        "initial_x": [round(float(a), 4) for a in x0],
        "final_x": [round(float(a), 4) for a in x_final],
        "final_params": {
            "phenotypes": {k: round(float(val), 4) for k, val in ph.items()},
            "local_changes": {k: round(float(val), 4) for k, val in lc.items()},
        },
        "proxy_measurements_cm": {k: round(float(val), 2) for k, val in proxy_cm.items()},
        "exact_measurements_cm": {
            k: None if not np.isfinite(val) else round(float(val), 2)
            for k, val in exact_cm.items()
        },
        "exact_all_fields": {
            k: (None if not np.isfinite(float(exact.get(k, float("nan")))) else round(float(exact[k]), 2))
            for k in EXACT_KEYS
            if k in exact
        },
        "contour_measurements_cm": {
            "bust_contour_cm": _round_or_none(exact.get("bust_contour_cm")),
            "waist_contour_cm": _round_or_none(exact.get("waist_contour_cm")),
            "hip_contour_cm": _round_or_none(exact.get("hip_contour_cm")),
        },
        "errors_cm": errors,
        "passed": passed,
        "all_pass": bool(all_pass),
        "proxy_converged_criterion": bool(conv_proxy),
        "iterations": iters_total,
        "best_iteration": best_iter,
        "final_loss": round(float(best_loss), 5),
        "elapsed_s": round(elapsed, 2),
        "geometry": geom,
    }
    return result, v, ph, lc, out


def _round_or_none(value) -> float | None:
    import math

    if value is None:
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    return round(value, 2)


def geometry_summary(v) -> dict[str, Any]:
    import numpy as np
    import trimesh

    faces = topology()["body_f"]
    tm = trimesh.Trimesh(vertices=v, faces=faces, process=False)
    return {
        "watertight": bool(tm.is_watertight),
        "euler": int(tm.euler_number),
        "volume_m3": round(float(tm.volume), 5),
        "degenerate_faces": int((tm.area_faces < 1e-10).sum()),
        "finite": bool(np.isfinite(v).all()),
        "bbox_min": v.min(0).round(4).tolist(),
        "bbox_max": v.max(0).round(4).tolist(),
        "mass_volume_980_kg_m3": round(float(tm.volume * 980), 2),
        "note": "volume*980 is a reference only; not a real body-weight fit",
    }


def export_glb_bytes(v) -> tuple[bytes, dict[str, Any]]:
    """Return the fitted body mesh as GLB bytes (metres, glTF Y-up for three.js)."""
    import trimesh

    faces = topology()["body_f"]
    # Convert Anny Z-up to glTF Y-up: (x, y, z) -> (x, z, -y).
    verts = v[:, [0, 2, 1]].copy()
    verts[:, 2] *= -1.0
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    data = tm.export(file_type="glb")
    if not isinstance(data, (bytes, bytearray)) or bytes(data[:4]) != b"glTF":
        raise RuntimeError("GLB export produced invalid bytes")
    return bytes(data), {"vertex_count": int(len(verts)), "face_count": int(len(faces))}


def export_glb(v, path: str) -> dict[str, Any]:
    """Write the fitted body mesh as GLB to a local file."""
    data, info = export_glb_bytes(v)
    with open(path, "wb") as handle:
        handle.write(data)
    return info


__all__ = [
    "EXACT_KEYS",
    "TARGET_KEYS",
    "TOL",
    "configure_runtime",
    "exact_measure",
    "export_glb",
    "export_glb_bytes",
    "fit",
    "geometry_summary",
    "get_model",
    "reset_model",
    "topology",
]
