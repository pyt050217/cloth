# Stage 17 reproducible research code (Anny body fitting / measurements / matrix / local research page)

Tracked copy of the Stage 17 research code that produced report section 17
(`reports/tryon-direction/index.html#section17`) and the sanitized outputs in
`reports/tryon-direction/cloud-data/s17_*`. Research code only: NOT imported by, or part of,
the production website/backend (`project/`).

## Why this copy exists

Stage 17 report commit `fec590a` was `docs(reports)` only: it committed the report HTML/Markdown,
sanitized JSON/JSONL results and selected s17 images, while the fitting algorithms, measurement
module, research server, tests and interactive page stayed in the local WSL workspace
`~/workspace/ai-wardrobe/research/v16-asia-body-fitting/`. This directory puts that code under
version control without large model weights, generated renders, caches, secrets or private photos.

## Environment (reuse existing research venv, no new installs)

- Python 3.12.3 (WSL), CPU-only torch 2.16.0+cpu, anny 0.6.2, clad-body 0.6.1, numpy/scipy/Pillow/trimesh.
- Existing research venv: `~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python`
- Blender 4.5.9 for workbench renders: `/home/pyt/work/avatar-param/blender-4.5.9-linux-x64/blender`
- Exact versions in `requirements.lock`.

## Scripts

| Script | Purpose | Output (research workspace `out/`) |
|---|---|---|
| `common.py` | Anny loading, exact topology-aware mesh-section measurement, differentiable proxy measurement | shared library |
| `build_data.py` | acquired AIST 1991-92 marginal stats + field dictionary + not-acquired access log | `out/data/*.json` |
| `test_params.py` | phenotype / local-change low-mid-high ability scan | `out/params/anny_ability_tests.json` |
| `validate_measurement.py` | repeatability / resolution / pose / units / proxy-vs-exact / gradient / clad-body cross-check | `out/measurement/measurement_validation.json` |
| `fit.py` | Baseline A (v9 hand mapping) + differentiable staged/joint fitting (Method B/C) | library |
| `run_matrix.py` | 32-case M1–M9/R matrix | `out/matrix/matrix_results.jsonl`, `out/matrix/meshes/*.npy` |
| `render_blender.py` | Blender workbench orthographic 4-view renders | `out/matrix/renders/*.png` |
| `build_assets.py`, `append_section17.py` | compose report images and generate section 17 HTML/Markdown from data | `assets/s17_*.webp`, `out/section17.{html,md}` |
| `research_server.py` + `web/` | local-only (127.0.0.1) research page with real 3D three.js preview and `POST /api/fit` | `http://127.0.0.1:8765/` |
| `test_all.py` | 5 minimal reproducibility tests | `out/test_results.json` |

## Run (in a writable research workspace, because scripts write to `out/`)

```bash
ROOT=~/workspace/ai-wardrobe/research/v16-asia-body-fitting
cd "$ROOT"
PY=~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python
PYTHONPATH=scripts $PY scripts/test_all.py
PYTHONPATH=scripts $PY scripts/validate_measurement.py
PYTHONPATH=scripts $PY scripts/run_matrix.py            # ~30 min CPU, 32 cases x 3 methods
PYTHONPATH=scripts $PY scripts/research_server.py 8765  # local research page
```

`web/vendor/three.module.min.js` and `web/vendor/OrbitControls.js` are copied from the project's
existing `project/frontend/node_modules/three` (MIT, see `web/vendor/THREE_LICENSE.txt`) so the
research page runs offline without adding npm dependencies. `web/data/sample_fit.json` (the
precomputed example payload, ~0.8 MB) and the Stage 17 matrix result files are archived under
`reports/tryon-direction/cloud-data/s17_*` and the local workspace, not duplicated here.
