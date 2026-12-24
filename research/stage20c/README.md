# Stage 20C deployment feasibility research (research only)

Research-only scripts and raw outputs from Stage 20C feasibility checks (2026-12-24):
- `scripts/bench_load.py` — Anny package/data size, cold load time and RSS.
- `scripts/bench_fit3.py` — 3 sequential real fits, single thread pinned to 1 CPU (same
  `fit('C', staged, 25/25/20/25)` as Stage 18/19; no precision reduction).
- `scripts/bench_combined.py` — Web (production venv) + Anny worker subprocess, sum RSS,
  `/api/health` latency during fitting.
- `scripts/research_worker.py` — research worker prototype using 008 `avatar_fit_jobs`
  (TEST database only).
- `scripts/worker_tests.py` — duplicate-claim race, crash after claim + stale reclaim,
  idempotency key tests (TEST database only).
- `out/*.json` — raw measured results (also in `project/docs/stage20b/`).

Run environment: existing research venv `~/workspace/ai-wardrobe/research/v6-direction/venv`
(no packages installed by Stage 20C; `PYTHONPATH` adds production venv site-packages for
psycopg only, test DB `ai_wardrobe_test`). Report: `project/docs/stage20b/STAGE20B_20C_VALIDATION.md`.
