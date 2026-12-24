"""Research-only worker prototype for Stage 20C feasibility checks.

Uses the approved 008 `avatar_fit_jobs` table in the TEST database only.
Does NOT touch production code/database. Runs real Anny fit from stage19 scripts.
Modes:
  --once                 claim and run one queued job (or stale running if --reclaim-stale)
  --crash-after-claim    claim a job then exit unexpectedly (simulates SIGKILL);
                         use with --crash-code (default exits with signal 9) to test recovery.
  --reclaim-stale SEC    requeue running jobs whose heartbeat is older than SEC before claiming
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

SCRIPTS_RESEARCH = Path(
    os.environ.get(
        "STAGE19_SCRIPTS",
        "/home/pyt/projects/cloth/research/body-fitting/stage19/scripts",
    )
)
sys.path.insert(0, str(SCRIPTS_RESEARCH))

import psycopg  # noqa: E402

import common as C  # noqa: E402
import fit as F  # noqa: E402
import input_guard as IG  # noqa: E402


def _connect(dsn: str):
    return psycopg.connect(dsn, connect_timeout=5)


def claim_job(conn, worker_id: str, reclaim_stale_s: int = 0):
    with conn.cursor() as cur:
        if reclaim_stale_s > 0:
            cur.execute(
                "update avatar_fit_jobs set status='queued', started_at=null, "
                "heartbeat_at=null, error_code=null, "
                "attempts=attempts+1 "
                "where status='running' and heartbeat_at is not null "
                "and heartbeat_at < now() - (%s * interval '1 second')",
                (reclaim_stale_s,),
            )
        cur.execute(
            "select id, user_id, avatar_version_id, input_payload, attempts "
            "from avatar_fit_jobs where status='queued' "
            "order by created_at, id limit 1 for update skip locked"
        )
        row = cur.fetchone()
        if row is None:
            conn.commit()
            return None
        job_id, user_id, version_id, payload, attempts = row
        cur.execute(
            "update avatar_fit_jobs set status='running', started_at=now(), "
            "heartbeat_at=now(), worker_id=%s, attempts=attempts+1 "
            "where id=%s returning id",
            (worker_id, job_id),
        )
        conn.commit()
    return {
        "id": str(job_id),
        "user_id": str(user_id),
        "avatar_version_id": str(version_id),
        "input_payload": payload,
        "attempts": attempts + 1,
    }


def heartbeat(conn, job_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at=now() where id=%s and status='running'",
            (job_id,),
        )
    conn.commit()


def run_job(conn, job: dict) -> dict:
    payload = job["input_payload"] or {}
    targets = payload.get("targets") or {}
    guard = IG.check_targets(targets)
    if guard["status"] != "ok":
        with conn.cursor() as cur:
            cur.execute(
                "update avatar_fit_jobs set status='failed', error_code='out_of_range', "
                "finished_at=now(), result_summary=%s where id=%s",
                (json.dumps({"guard": guard}, ensure_ascii=False), job["id"]),
            )
        conn.commit()
        return {"status": "failed", "error_code": "out_of_range"}

    t0 = time.time()
    r, v, ph, lc, out = F.fit("C", targets, staged=True, max_stage_iters=(25, 25, 20, 25))
    elapsed = time.time() - t0
    summary = {
        "iterations": r.get("iterations"),
        "all_pass": bool(r.get("all_pass")),
        "errors_cm": r.get("errors_cm"),
        "elapsed_s": round(elapsed, 2),
    }
    exact = r.get("exact_measurements_cm", {})
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_versions set status='fit_ready', "
            "fitted_dimensions_cm=%s::jsonb, fitting_errors_cm=%s::jsonb, "
            "anny_parameters=%s::jsonb, updated_at=now() "
            "where id=%s",
            (
                json.dumps(exact),
                json.dumps(r.get("errors_cm", {})),
                json.dumps(
                    {
                        "model": "anny-0.6.2",
                        "method": "C_staged",
                        "phenotypes": r.get("final_params", {}).get("phenotypes", {}),
                        "local_changes": r.get("final_params", {}).get("local_changes", {}),
                    }
                ),
                job["avatar_version_id"],
            ),
        )
        cur.execute(
            "update avatar_fit_jobs set status='succeeded', finished_at=now(), "
            "heartbeat_at=now(), result_summary=%s::jsonb where id=%s",
            (json.dumps(summary, ensure_ascii=False), job["id"]),
        )
    conn.commit()
    return {"status": "succeeded", "summary": summary}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--worker-id", default=f"worker-{os.getpid()}")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--reclaim-stale", type=int, default=0)
    ap.add_argument("--crash-after-claim", action="store_true")
    ap.add_argument("--load-model", action="store_true", default=True)
    args = ap.parse_args()

    conn = _connect(args.dsn)
    try:
        job = claim_job(conn, args.worker_id, args.reclaim_stale)
        if job is None:
            print(json.dumps({"worker": args.worker_id, "claimed": None}))
            return 0
        print(json.dumps({"worker": args.worker_id, "claimed": job["id"], "attempt": job["attempts"]}), flush=True)
        if args.crash_after_claim:
            os.kill(os.getpid(), signal.SIGKILL)
        C.get_model()
        res = run_job(conn, job)
        print(json.dumps({"worker": args.worker_id, "job": job["id"], **res}, ensure_ascii=False))
        return 0 if res["status"] == "succeeded" else 2
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
