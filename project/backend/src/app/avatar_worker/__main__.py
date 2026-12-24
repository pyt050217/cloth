"""Entry point: `python -m app.avatar_worker [--once] [--worker-id ID]`."""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    from app.avatar_worker.runner import cli_settings_from_env, run_worker
    from app.avatar_worker.settings import WorkerSettingsError

    parser = argparse.ArgumentParser(prog="python -m app.avatar_worker")
    parser.add_argument("--once", action="store_true", help="claim and run at most one job")
    parser.add_argument("--worker-id", default=None)
    args = parser.parse_args(argv)

    try:
        settings = cli_settings_from_env()
    except WorkerSettingsError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    if args.worker_id:
        from dataclasses import replace

        settings = replace(settings, worker_id=args.worker_id)

    outcomes = run_worker(settings, once=args.once)
    for outcome in outcomes:
        print(
            json.dumps(
                {
                    "job_id": outcome.job_id,
                    "version_id": outcome.version_id,
                    "status": outcome.status,
                    "error_code": outcome.error_code,
                    "elapsed_s": outcome.elapsed_s,
                },
                ensure_ascii=False,
            )
        )
    return 0 if all(o.status == "succeeded" for o in outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
