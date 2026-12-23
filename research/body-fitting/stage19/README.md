# Stage 19 reproducible research code: identity-fusion readiness + local avatar/try-on prototypes

Research code only. Nothing here is imported by the production site/backend; no Dockerfile/CI;
no production database or paid API calls. Working workspace:
`~/workspace/ai-wardrobe/research/v18-stage19/`. Sanitized results:
`reports/tryon-direction/cloud-data/s19_*`; report section 19:
`reports/tryon-direction/index.html#section19`.

## What Stage 19 found and did

- `scripts/input_guard.py`: explicit supported-range guard (height 140–190 cm etc.).
  Reclassifies old synthetic `M9_absurd_height` (230 cm) as `rejected_out_of_range`; raw input is
  never modified/clipped; in-range unreachable `M8` stays `valid_in_range_fit_fail`.
- `scripts/measure_definition.py`: convex-hull envelope vs true section contour; confirms true
  contour is closer to tape measurement; discloses hip hull-vs-contour gaps up to 18.83 cm
  (muscle 0.9) and bust up to 6.27 cm (cup 1.0) instead of hiding them in averages.
- `scripts/ordinary_appearance_check.py`: ordinary-range mesh integrity/stretch/view checks.
- `scripts/stage19_server.py` (127.0.0.1:8767): extends Stage 18 server with input guard, unique
  avatar versioning, try-on contract (avatar_id/version/person-ref hash/garment sha256/view/
  model/prompt versions, cache key with version, idempotent repeats, stale-version rejection,
  chained previous-try-on input rejection), garment list from legal test images and legacy mock
  history. No paid calls.
- `web/avatar.html + avatar.js + tryon.html + tryon.js + style.css + index.html`: two-mode avatar
  page (我的个人形象 / 三维身材编辑 with real client-side 3D material/hair mesh switch) and shared
  avatar try-on page (mock/tryon contract, no paid image generation).
- `scripts/cross_person_preview_panel.py`: composes the local-only technical preview input panel
  for two East Asian photo candidates (NOT consent-cleared; estimated placeholder targets; no paid
  fusion called).
- `scripts/refine.py`, `mesh_integrity.py`, `photo_*.py`, `build_*.py`, `render_appearance.py`,
  `head_skin_check.py`, `common.py`, `fit.py`, `append_section19.py`: reused from Stage 18 with the
  same measurement/Anny engine (`model_version=anny-0.6.2`,
  `calibration_version=aist1991-92-female-marginal-prior-v0`).

## Why 0 paid calls

Stage 19 approved up to 4 Nano Banana 2.1 calls ($0.12 total) for E1–E4 only if materials were
consent-cleared. No user-consent photos exist; Commons candidates are CC-licensed but have no
portrait/third-party-AI-processing consent (and several are not single full-body). The server was
stopped before any paid call (PiAPI balance $3.171 unchanged).

## Run locally

```bash
ROOT=~/workspace/ai-wardrobe/research/v18-stage19
cd "$ROOT"
PY=~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python
PYTHONPATH=scripts $PY scripts/input_guard.py
PYTHONPATH=scripts $PY scripts/measure_definition.py
PYTHONPATH=scripts $PY scripts/ordinary_appearance_check.py
PYTHONPATH=scripts $PY scripts/stage19_server.py 8767   # http://127.0.0.1:8767/avatar.html / tryon.html
```

`web/vendor/three.module.min.js` & `OrbitControls.js` (MIT — see `web/vendor/THREE_LICENSE.txt`) and
`web/data/{previews,hair,demo,legacy_demo,sample_fit.json}` are local research assets copied from
Stage 17/18 outputs; no private photos, no large weights, no secrets.
