"""Worker crash / restart / duplicate-claim / idempotency recovery tests (research only).

Uses 008 tables in the TEST database only; no production DB/code touched.
Runs research_worker.py in subprocesses (real Anny fit).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "out"
OUT.mkdir(parents=True, exist_ok=True)
RESEARCH_PY = Path("/home/pyt/workspace/ai-wardrobe/research/v6-direction/venv/bin/python")
WORKER = HERE / "research_worker.py"
TEST_DB = "postgresql://ai_wardrobe@127.0.0.1:5432/ai_wardrobe_test"
PROD_SP = "/home/pyt/projects/cloth/project/backend/.venv/lib/python3.12/site-packages"

ENV = {
    **os.environ,
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "PYTHONPATH": PROD_SP,
    "PYTHONUNBUFFERED": "1",
}

sys.path.insert(0, "/home/pyt/projects/cloth/project/backend/.venv/lib/python3.12/site-packages")
import psycopg  # noqa: E402


def _conn():
    return psycopg.connect(TEST_DB)


def _setup_job(targets: dict, label: str, idem: str | None = None):
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username,password_hash,salt,iterations) "
            "values (%s,%s,%s,1) returning id",
            (f"wt_{label}_{uuid.uuid4().hex[:6]}", b"\x00", b"\x01"),
        )
        uid = cur.fetchone()[0]
        cur.execute(
            "insert into avatars (user_id) values (%s) returning id", (uid,)
        )
        aid = cur.fetchone()[0]
        cur.execute(
            "insert into avatar_versions (user_id, avatar_id, version_no, status, "
            "model_version, calibration_version, user_inputs) "
            "values (%s,%s,1,'fitting','anny-0.6.2','aist1991-92-female-marginal-prior-v0', "
            "%s::jsonb) returning id",
            (uid, aid, json.dumps(targets)),
        )
        vid = cur.fetchone()[0]
        key = idem or f"wt-{label}-{uuid.uuid4()}"
        cur.execute(
            "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
            "input_payload, model_version, calibration_version) "
            "values (%s,%s,%s,%s::jsonb,'anny-0.6.2','aist1991-92-female-marginal-prior-v0') "
            "returning id",
            (uid, vid, key, json.dumps({"targets": targets})),
        )
        jid = cur.fetchone()[0]
        conn.commit()
    return str(uid), str(aid), str(vid), str(jid), key


def _job(jid: str) -> dict:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "select status, attempts, worker_id, error_code, result_summary, started_at, "
            "finished_at, heartbeat_at from avatar_fit_jobs where id=%s",
            (jid,),
        )
        row = cur.fetchone()
    return {
        "status": row[0],
        "attempts": row[1],
        "worker_id": row[2],
        "error_code": row[3],
        "result_summary": row[4],
        "started_at": str(row[5]),
        "finished_at": str(row[6]),
        "heartbeat_at": str(row[7]),
    }


def _run_worker(worker_id: str, extra: list[str] | None = None):
    cmd = [str(RESEARCH_PY), str(WORKER), "--dsn", TEST_DB, "--worker-id", worker_id]
    if extra:
        cmd += extra
    return subprocess.run(cmd, env=ENV, capture_output=True, text=True, timeout=180)


def main() -> None:
    report = {}
    targets = {"height_cm": 160.0, "bust_cm": 88.0, "waist_cm": 64.0, "hip_cm": 94.0, "shoulder_width_cm": 37.0}

    # 1. duplicate claim: two workers race for two jobs; each job claimed exactly once
    uid1, aid1, vid1, jid1, _ = _setup_job(targets, "race1")
    uid2, aid2, vid2, jid2, _ = _setup_job(targets, "race2")
    # clear any leftover queued jobs from previous experiments to avoid interference
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set status='cancelled', started_at=coalesce(started_at,now()), "
            "finished_at=now(), error_code=null where status='queued' and id not in (%s,%s)",
            (jid1, jid2),
        )
        conn.commit()

    p1 = subprocess.Popen(
        [str(RESEARCH_PY), str(WORKER), "--dsn", TEST_DB, "--worker-id", "race-A", "--once"],
        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    p2 = subprocess.Popen(
        [str(RESEARCH_PY), str(WORKER), "--dsn", TEST_DB, "--worker-id", "race-B", "--once"],
        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    o1, e1 = p1.communicate(timeout=180)
    o2, e2 = p2.communicate(timeout=180)
    report["race"] = {
        "exit": [p1.returncode, p2.returncode],
        "stdout": [o1.strip().splitlines()[:3], o2.strip().splitlines()[:3]],
        "jobs": {"j1": _job(jid1), "j2": _job(jid2)},
    }
    claimed = []
    for o in (o1, o2):
        for line in o.strip().splitlines():
            if line.startswith("{") and '"claimed":' in line:
                claimed.append(json.loads(line).get("claimed"))
    report["race"]["claimed_ids"] = claimed
    # 3rd worker should find nothing
    p3 = _run_worker("race-C", ["--once"])
    report["race"]["third_worker_stdout"] = p3.stdout.strip().splitlines()[:2]

    # 2. crash after claim: job stays running; reclaim stale recovers and completes
    uid3, aid3, vid3, jid3, _ = _setup_job(targets, "crash")
    # clear other queued
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set status='cancelled', started_at=coalesce(started_at,now()), "
            "finished_at=now() where status='queued' and id <> %s",
            (jid3,),
        )
        conn.commit()
    crash = _run_worker("crash-worker", ["--once", "--crash-after-claim"])
    job_after_crash = _job(jid3)
    # mark heartbeat stale (simulate > threshold elapsed) then recover with --reclaim-stale 60
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() - interval '5 minutes' where id=%s",
            (jid3,),
        )
        conn.commit()
    # worker without reclaim must not pick the running job
    no_reclaim = _run_worker("no-reclaim", ["--once"])
    recovered = _run_worker("recover-worker", ["--once", "--reclaim-stale", "60"])
    report["crash_recovery"] = {
        "crash_exit": crash.returncode,
        "after_crash": job_after_crash,
        "no_reclaim_stdout": no_reclaim.stdout.strip().splitlines()[:2],
        "recover_exit": recovered.returncode,
        "recover_stdout": recovered.stdout.strip().splitlines()[:3],
        "after_recovery": _job(jid3),
    }

    # 3. idempotency: same (user, idempotency_key) duplicate insert rejected; existing job reused
    uid4, aid4, vid4, jid4, key4 = _setup_job(targets, "idem")
    with _conn() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
                "input_payload, model_version, calibration_version) "
                "values (%s,%s,%s,'{}'::jsonb,'anny-0.6.2','c')",
                (uid4, vid4, key4),
            )
            idem_blocked = False
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            idem_blocked = True
        cur.execute(
            "select id from avatar_fit_jobs where user_id=%s and idempotency_key=%s",
            (uid4, key4),
        )
        rows = cur.fetchall()
    report["idempotency"] = {
        "duplicate_raise": idem_blocked,
        "matching_job_count": len(rows),
        "job_id": jid4,
    }

    (OUT / "worker_tests.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str)[:4000])


if __name__ == "__main__":
    main()
