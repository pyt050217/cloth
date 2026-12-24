"""Benchmark 3 sequential Anny fits in a single worker process (CPU, 1 thread).

No production code / DB touched; uses existing research venv and stage19 scripts.
Records per-fit elapsed, iterations, pass status, RSS/HWM after each fit.
Run:
  OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 taskset -c 0 \
    ~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python scripts/bench_fit3.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "out"
OUT.mkdir(parents=True, exist_ok=True)
SCRIPTS = Path(os.environ.get("STAGE19_SCRIPTS", "/home/pyt/projects/cloth/research/body-fitting/stage19/scripts"))
sys.path.insert(0, str(SCRIPTS))

import torch  # noqa: E402

torch.set_num_threads(int(os.environ.get("TORCH_THREADS", "1")))

import common as C  # noqa: E402
import fit as F  # noqa: E402
import input_guard as IG  # noqa: E402

TARGETS = [
    ("M1_a_hourglass", {"height_cm": 160.0, "bust_cm": 88.0, "waist_cm": 64.0, "hip_cm": 94.0, "shoulder_width_cm": 37.0}),
    ("M2_h152", {"height_cm": 152.0, "bust_cm": 84.0, "waist_cm": 68.0, "hip_cm": 92.0}),
    ("M5_waist_plus6", {"height_cm": 160.0, "bust_cm": 87.0, "waist_cm": 75.0, "hip_cm": 93.0}),
]


def rss() -> dict:
    out = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            k, v = line.split(":", 1)
            out[k] = round(int(v.strip().split()[0]) / 1024, 1)
    return out


def main() -> None:
    t0 = time.time()
    C.get_model()
    load_s = time.time() - t0
    results = []
    for name, tgt in TARGETS:
        guard = IG.check_targets(tgt)
        ts = time.time()
        r, v, ph, lc, out = F.fit(
            "C", tgt, staged=True, max_stage_iters=(25, 25, 20, 25)
        )
        elapsed = time.time() - ts
        results.append(
            {
                "case": name,
                "targets": tgt,
                "guard": guard["status"],
                "elapsed_s": round(elapsed, 2),
                "iterations": r.get("iterations"),
                "all_pass": bool(r.get("all_pass")),
                "errors_cm": r.get("errors_cm"),
                "exact_measurements_cm": {
                    k: r.get("exact_measurements_cm", {}).get(k) for k in tgt
                },
                "geometry": {
                    k: r.get("geometry", {}).get(k)
                    for k in ("watertight", "euler", "degenerate_faces", "finite")
                },
                "rss_mb": rss(),
                "process_elapsed_s": round(time.time() - t0, 2),
            }
        )
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)

    summary = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "torch_threads": torch.get_num_threads(),
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "model_load_s": round(load_s, 2),
        "fits": results,
        "total_elapsed_s": round(time.time() - t0, 2),
        "final_rss": rss(),
    }
    (OUT / "bench_fit3.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("TOTAL", summary["total_elapsed_s"], "ls", summary["final_rss"])


if __name__ == "__main__":
    main()
