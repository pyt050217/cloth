"""Measure Anny data assets size and model load time in a fresh process.

Research-only (WSL workspace); uses existing research venv; no dependency installation.
Run:
  PYTHONPATH=/home/pyt/projects/cloth/research/body-fitting/stage19/scripts \
    ~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python scripts/bench_load.py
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


def rss_mb() -> dict:
    status = Path("/proc/self/status").read_text()
    out = {}
    for line in status.splitlines():
        if line.startswith(("VmRSS:", "VmHWM:", "VmSize:")):
            k, v = line.split(":", 1)
            out[k] = round(int(v.strip().split()[0]) / 1024, 1)
    return out


def dir_size_mb(path: Path) -> float:
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            total += p.stat().st_size
    return round(total / (1024 * 1024), 2)


def pkg_root() -> Path:
    import anny

    return Path(anny.__file__).resolve().parent


def main() -> None:
    t_proc = time.time()
    before = rss_mb()
    import anny  # noqa: F401
    import torch  # noqa: F401

    after_import = rss_mb()
    t_import = time.time() - t_proc

    root = pkg_root()
    data_dir = root / "data"
    assets = {
        str(p.relative_to(root)): dir_size_mb(p)
        for p in sorted(data_dir.iterdir())
        if p.is_dir() or p.is_file()
    }
    anny_total = dir_size_mb(root)

    t0 = time.time()
    import common as C

    model = C.get_model()
    t_load = time.time() - t0
    after_load = rss_mb()

    # warm second call (timing only)
    t1 = time.time()
    out, _, _ = C.forward(C.BASE_PH_C if hasattr(C, "BASE_PH_C") else None, {})
    t_forward = time.time() - t1
    after_forward = rss_mb()

    result = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "anny": getattr(anny, "__version__", "0.6.2"),
        "import_anny_torch_s": round(t_import, 2),
        "model_load_s": round(t_load, 2),
        "first_forward_s": round(t_forward, 3),
        "rss_mb": {"start": before, "after_import": after_import, "after_load": after_load, "after_forward": after_forward},
        "anny_package_total_mb": anny_total,
        "anny_data_assets_mb": assets,
        "retained_model_labels": {
            "phenotypes": len(model.phenotype_labels),
            "local_changes": len(model.local_change_labels),
        },
        "torch_num_threads": torch.get_num_threads(),
        "anny_cache_env": os.environ.get("ANNY_CACHE_DIR", ""),
    }
    (OUT / "bench_load.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
