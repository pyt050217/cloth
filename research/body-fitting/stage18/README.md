# Stage 18 reproducible research code: photo-driven personalized avatar + unified asset

Research code only (NOT imported by production site/backend, no Dockerfile/CI, no production DB).
Reproduces section 18 (`reports/tryon-direction/index.html#section18`) results from the local
workspace `~/workspace/ai-wardrobe/research/v17-stage18/`. Large intermediate renders/meshes stay
in the WSL workspace; sanitized result JSON/JSONL are archived in
`reports/tryon-direction/cloud-data/s18_*`.

## Environment (reuse existing research venv; no new installs)
- Python 3.12.3, torch 2.16.0+cpu, anny 0.6.2, clad-body 0.6.1, numpy/scipy/Pillow/trimesh, scipy.ndimage
- Blender 4.5.9 `/home/pyt/work/avatar-param/blender-4.5.9-linux-x64/blender`
- Assets (external, already present locally, not copied here):
  - Anny 0.6.2 package + MPFB CC0 userdata (`/home/pyt/work/avatar-param/mpfb_userdata_root/data`)
  - Rocketbox female heads (MIT): `/mnt/e/ai-wardrobe-work/rocketbox/` and prepped `/mnt/e/ai-wardrobe-work/research/v7-head/scenes/head_rb_*`
  - CC0 clothing: `/home/pyt/workspace/ai-wardrobe/assets/clothing/` (joepal crude t-shirt CC0, toigo wool pants CC0)
  - toigo skin (CC0) `/mnt/e/ai-wardrobe-work/skins01/skins/`
  - eye texture `/home/pyt/workspace/ai-wardrobe/assets/processed/tex/eye_natural.png`
  - Stage 15 licensed real photos in `~/workspace/ai-wardrobe/research/v14-photo-avatar/out/source_photos/`

## Scripts (run from a writable workspace copy; scripts resolve root as parent of scripts/)
| Script | Purpose | Output |
|---|---|---|
| `common.py` | exact measurement with unified level grids (bust 0.670..0.775 step .005 etc.), closed contour perimeter + convex hull, differentiable proxy | library |
| `fit.py` | Baseline A v9 hand mapping + staged/joint Anny fitting (Method B/C) | library |
| `refine.py` | 18.1.1 bust proxy-exact diagnosis (22 configs) + exact-measurement coordinate pattern-search local fine-tune | `out/refine/*` |
| `mesh_integrity.py` | watertight/Euler/degenerate/normals/AABB-grid SAT triangle-triangle self-intersection/edge stretch/region bounds/basic-cloth penetration screen | `out/integrity/mesh_integrity.json` |
| `efficiency_check.py` | 18.1.3 direct joint vs staged over all 32 cases with identical targets/measurements/stopping | `out/efficiency/*` |
| `photo_quality.py` | photo quality check heuristics (no ML model; explicit not-detected items) | `out/photo/photo_quality_results.json` |
| `photo_constraints.py` | synthetic silhouette mask -> scale-free ratios -> Method A/B/C/C_side fit on 12 GT bodies | `out/photo/synthetic_photo_experiment_part*.jsonl` |
| `photo_real_demo.py` | qualitative real licensed photo check (marked unusable for constraints due pose/background) | `out/photo/real_photo_demo.json` |
| `build_appearance.py`, `build_look.py`, `build_s18_looks.py`, `render_appearance.py` | female Anny body + Rocketbox head or Anny head + MPFB hair/eyes/brows/lashes + CC0 tee/pants -> Blender EEVEE renders (variants, 12 shapes, 4 Rocketbox heads) | `out/appearance/` |
| `head_options.py`, `head_skin_check.py` | 4 Rocketbox heads render + neck/height/skin consistency numbers | `out/appearance/head_options*` |
| `stage18_server.py` + `web/` | local-only 127.0.0.1:8766 6-step avatar creation prototype (photo quality, manual 9-point landmark ratios, Method A/B/C fit, appearance config, confirm, versioned research avatar save) | `out/avatars/research/*.json` |

## Run
```bash
ROOT=~/workspace/ai-wardrobe/research/v17-stage18
cd "$ROOT"
PY=~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python
PYTHONPATH=scripts $PY scripts/refine.py 1          # ~4 min CPU
PYTHONPATH=scripts $PY scripts/mesh_integrity.py    # ~6 min CPU
OMP_NUM_THREADS=2 TORCH_THREADS=2 PYTHONPATH=scripts $PY scripts/efficiency_check.py 0 4  # x4 shards ~10 min
PYTHONPATH=scripts $PY scripts/photo_quality.py <photo paths>
PYTHONPATH=scripts $PY scripts/photo_constraints.py 0 4  # x4 shards (12 cases A/B/C/C_side)
PYTHONPATH=scripts $PY scripts/stage18_server.py 8766    # local prototype http://127.0.0.1:8766/
```
`web/vendor/three.module.min.js` & `OrbitControls.js` copied from project node_modules (MIT, license included).
No paid API calls, no real user private photos, no production DB/site changes.
