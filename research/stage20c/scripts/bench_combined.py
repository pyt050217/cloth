"""Combined Web + Worker RSS / responsiveness measurement (research only).

Starts:
  - an existing FastAPI app (production code unchanged) with its own venv (no Anny),
    using a temp UPLOAD_ROOT and no DB dependency for /api/health;
  - a research worker process that loads Anny (research venv) and runs one fit
    from the test DB queue, then stays resident (idle).
Measures Sum RSS of both processes, web /api/health latency during the fit, and
verifies whether the combined footprint fits inside 1 GB.

Run with OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 and taskset -c 0 to simulate 1 vCPU.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "out"
OUT.mkdir(parents=True, exist_ok=True)
PROJECT_BACKEND = Path("/home/pyt/projects/cloth/project/backend")
PROD_PY = PROJECT_BACKEND / ".venv/bin/python"
RESEARCH_PY = Path("/home/pyt/workspace/ai-wardrobe/research/v6-direction/venv/bin/python")
WORKER = HERE / "research_worker.py"
TEST_DB = "postgresql://ai_wardrobe@127.0.0.1:5432/ai_wardrobe_test"


def rss_mb(pid: int) -> dict:
    try:
        text = Path(f"/proc/{pid}/status").read_text()
    except FileNotFoundError:
        return {}
    out = {}
    for line in text.splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            k, v = line.split(":", 1)
            out[k] = round(int(v.strip().split()[0]) / 1024, 1)
    return out


def main() -> None:
    env = os.environ.copy()
    env.update(
        {
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )
    # Start web app on a private port (no DB needed for /api/health).
    web_port = 8791
    web_code = (
        "from fastapi import FastAPI; import uvicorn; "
        "from app.main import create_app; "
        "app = create_app(weather_provider=lambda _l: None); "
        f"uvicorn.run(app, host='127.0.0.1', port={web_port}, log_level='warning')"
    )
    web = subprocess.Popen(
        [str(PROD_PY), "-c", web_code],
        cwd=str(PROJECT_BACKEND),
        env={**env, "UPLOAD_ROOT": "/tmp/aiw_stage20c_web_uploads"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        # wait for web health
        t0 = time.time()
        while time.time() - t0 < 20:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("web did not start")
        web_idle = rss_mb(web.pid)
        print("web_idle", web_idle, flush=True)

        # insert a job into the test DB using psycopg from research venv (PYTHONPATH adds prod site-packages)
        prod_sp = str(PROJECT_BACKEND / ".venv/lib/python3.12/site-packages")
        env_worker = {**env, "PYTHONPATH": prod_sp}
        enqueue_code = r"""
import json, psycopg, uuid
dsn = 'postgresql://ai_wardrobe@127.0.0.1:5432/ai_wardrobe_test'
with psycopg.connect(dsn) as conn, conn.cursor() as cur:
    cur.execute("insert into users (username,password_hash,salt,iterations) values ('bench_web_user', %s, %s, 1) returning id", (b'\x00', b'\x01'))
    uid = cur.fetchone()[0]
    cur.execute("insert into avatars (user_id) values (%s) on conflict (user_id) do update set updated_at=now() returning id", (uid,))
    aid = cur.fetchone()[0]
    cur.execute("select coalesce(max(version_no),0)+1 from avatar_versions where avatar_id=%s", (aid,))
    vno = cur.fetchone()[0]
    cur.execute("insert into avatar_versions (user_id, avatar_id, version_no, status, model_version, calibration_version, user_inputs) values (%s,%s,%s,'fitting','anny-0.6.2','aist1991-92-female-marginal-prior-v0', %s::jsonb) returning id", (uid, aid, vno, json.dumps({'height_cm':160,'bust_cm':88,'waist_cm':64,'hip_cm':94,'shoulder_width_cm':37})))
    vid = cur.fetchone()[0]
    cur.execute("insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, input_payload, model_version, calibration_version) values (%s,%s,%s,%s::jsonb,'anny-0.6.2','calib') returning id", (uid, vid, 'web-worker-bench-'+str(uuid.uuid4()), json.dumps({'targets': {'height_cm': 160.0, 'bust_cm': 88.0, 'waist_cm': 64.0, 'hip_cm': 94.0, 'shoulder_width_cm': 37.0}})))
    print(cur.fetchone()[0])
    conn.commit()
"""
        enq = subprocess.run(
            [str(RESEARCH_PY), "-c", enqueue_code],
            env=env_worker,
            capture_output=True,
            text=True,
        )
        if enq.returncode != 0:
            raise RuntimeError(enq.stderr[-800:])

        # start worker in background (claims the queued job)
        worker = subprocess.Popen(
            [
                str(RESEARCH_PY),
                str(WORKER),
                "--dsn",
                TEST_DB,
                "--worker-id",
                "bench-combined",
                "--once",
            ],
            env=env_worker,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        samples = []
        latencies = []
        while worker.poll() is None:
            time.sleep(0.5)
            ws = rss_mb(worker.pid)
            wb = rss_mb(web.pid)
            if ws:
                t = time.time()
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{web_port}/api/health", timeout=2
                    ) as r:
                        ok = r.status == 200
                except Exception:
                    ok = False
                lat = round((time.time() - t) * 1000, 1)
                latencies.append({"ok": ok, "ms": lat})
                samples.append(
                    {
                        "t": round(time.time(), 1),
                        "web_rss": wb.get("VmRSS"),
                        "worker_rss": ws.get("VmRSS"),
                        "worker_hwm": ws.get("VmHWM"),
                        "sum_rss": round((wb.get("VmRSS", 0) + ws.get("VmRSS", 0)), 1),
                    }
                )
        out, err = worker.communicate()
        print("worker_exit", worker.returncode, out[-500:], err[-300:], flush=True)
        peak_sum = max((s["sum_rss"] for s in samples), default=0)
        peak_worker = max((s["worker_hwm"] or 0 for s in samples), default=0)
        res = {
            "web_idle_rss": web_idle,
            "worker_samples": len(samples),
            "web_worker_sum_rss_peak_mb": peak_sum,
            "worker_peak_hwm_mb": peak_worker,
            "web_sum_with_worker_hwm_mb": round(
                (web_idle.get("VmRSS", 0) or 0) + peak_worker, 1
            ),
            "health_latency_ms": {
                "count": len(latencies),
                "max": max((l["ms"] for l in latencies), default=0),
                "median": sorted(l["ms"] for l in latencies)[len(latencies) // 2]
                if latencies
                else 0,
                "failures": sum(1 for l in latencies if not l["ok"]),
            },
            "samples_tail": samples[-5:],
            "fits_in_1gb": peak_sum < 1024,
        }
        (OUT / "bench_combined_web_worker.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        web.terminate()
        try:
            web.wait(timeout=5)
        except Exception:
            web.kill()


if __name__ == "__main__":
    main()
