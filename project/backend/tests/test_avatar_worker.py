"""Stage 20C worker integration tests: real Anny fit through the DB queue.

Run with the research venv (which has anny/torch/numpy/scipy/trimesh/roma/safetensors)
plus the backend venv site-packages for FastAPI/pytest/psycopg:

  PYTHONPATH=src:.venv/lib/python3.12/site-packages \
    ~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python -m pytest \
    -q tests/test_avatar_worker.py

Skipped automatically in the lightweight production test environment (no Anny).
Real fits take ~15–25 s each on one CPU thread.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

HAS_ANNY = importlib.util.find_spec("anny") is not None and importlib.util.find_spec("torch") is not None

pytestmark = pytest.mark.skipif(not HAS_ANNY, reason="Anny/torch not installed in this interpreter")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SRC = BACKEND_ROOT / "src"


def _jpeg() -> bytes:
    im = Image.new("RGB", (600, 900), (190, 170, 160))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _sign_in(app, username: str):
    from fastapi.testclient import TestClient

    client = TestClient(app)
    client.__enter__()
    token = client.get("/api/auth/csrf").cookies.get("csrf_token")
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "correct-horse-9"},
        headers={"X-CSRF-Token": token},
    )
    assert resp.status_code == 201, resp.text
    return client, resp.json()["user"]


def _csrf(client) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def _create_and_queue(client, inputs: dict, key: str):
    photo = client.post(
        "/api/avatars/photos",
        data={"photo_kind": "front_full_body"},
        files={"image": ("front.jpg", _jpeg(), "image/jpeg")},
        headers=_csrf(client),
    ).json()["photo"]
    version = client.post(
        "/api/avatars/versions",
        json={
            "user_inputs": inputs,
            "photos": [{"role": "front_full_body", "photo_id": photo["id"]}],
            "appearance_config": {"skin_tone": "warm", "hair_style": "long", "hair_color": "black"},
        },
        headers=_csrf(client),
    ).json()["version"]
    job = client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": key},
        headers=_csrf(client),
    )
    assert job.status_code == 202, job.text
    return version, job.json()["job"]


def _worker_settings(dsn: str, upload_root: Path, *, worker_id: str, max_attempts: int = 3, stale: int = 180):
    from app.avatar_worker.settings import WorkerSettings

    return WorkerSettings(
        database_url=dsn,
        worker_id=worker_id,
        max_attempts=max_attempts,
        reclaim_stale_seconds=stale,
        poll_interval_seconds=0.2,
        heartbeat_seconds=1.0,
        torch_threads=1,
        cache_dir=os.environ.get("ANNY_CACHE_DIR"),
        anny_model_dir=os.environ.get("ANNY_MODEL_DIR"),
        upload_root=str(upload_root),
    )


@pytest.fixture()
def worker_env(api, monkeypatch):
    """Pin worker to the test DB's upload root and one thread."""
    from app.avatar_worker import runner
    from app.storage.photos import PhotoStorage

    dsn = api.app.state.dsn
    upload_root = api.app.state.upload_root
    monkeypatch.setenv("ANNY_CACHE_DIR", os.environ.get("ANNY_CACHE_DIR") or str(Path.home() / ".cache" / "anny"))
    return dsn, upload_root, PhotoStorage(root=upload_root), runner


# 1. a real fit job end-to-end: queue → worker → fit_ready + GLB asset + measurements
def test_one_real_fit_job_end_to_end(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, user = _sign_in(api.app, "worker_one")
    version, job = _create_and_queue(
        client,
        {"height_cm": 160, "bust_cm": 88, "waist_cm": 64, "hip_cm": 94, "shoulder_width_cm": 37},
        "real-1",
    )
    settings = _worker_settings(dsn, upload_root, worker_id="test-w1")
    from app.db.connect import connect

    with connect(dsn) as conn:
        outcome = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
    assert outcome is not None
    assert outcome.status == "succeeded", outcome
    assert outcome.job_id == job["id"]

    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"
    fitted = detail["version"]["fitted_dimensions_cm"]
    errors = detail["version"]["fitting_errors_cm"]
    assert abs(fitted["height_cm"] - 160.0) <= 0.5
    assert abs(fitted["bust_cm"] - 88.0) <= 1.5
    assert abs(fitted["waist_cm"] - 64.0) <= 1.5
    assert abs(fitted["hip_cm"] - 94.0) <= 1.5
    assert abs(fitted["shoulder_width_cm"] - 37.0) <= 1.0
    assert detail["version"]["anny_parameters"]["method"] == "C_staged"
    assert detail["version"]["anny_parameters"]["phenotypes"]["gender"] == 1.0
    assert detail["version"]["anny_parameters"]["phenotypes"]["asian"] == 1.0
    assert detail["version"]["measurement_caliber"]["primary"] == "true_section_contour"
    assert detail["version"]["parameter_sources"]["height_cm"] == "user_measured"
    assert detail["version"]["parameter_sources"]["thigh_cm"] == "model_estimated"

    assets = detail["assets"]
    assert [a["asset_kind"] for a in assets] == ["mesh_glb"]
    mesh = assets[0]
    assert mesh["mime_type"] == "model/gltf-binary"
    assert mesh["byte_size"] > 100_000
    assert mesh["url"] == f"/api/avatars/assets/{mesh['id']}"
    stored = upload_root / f"avatars/{user['id']}/{version['avatar_id']}/{version['version_no']}/mesh/mesh.glb"
    assert stored.exists()
    assert stored.read_bytes()[:4] == b"glTF"
    downloaded = client.get(mesh["url"])
    assert downloaded.status_code == 200
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert downloaded.content[:4] == b"glTF"

    got_job = client.get(f"/api/avatars/jobs/{job['id']}").json()["job"]
    assert got_job["status"] == "succeeded"
    assert got_job["attempts"] == 1
    assert got_job["result_summary"]["all_pass"] is True
    assert got_job["result_summary"]["geometry"]["watertight"] is True

    # the version is now confirmable, but not usable before confirmation
    assert client.get("/api/avatars/current").status_code == 409
    confirmed = client.post(f"/api/avatars/versions/{version['id']}/confirm", json={}, headers=_csrf(client))
    assert confirmed.status_code == 200
    current = client.get("/api/avatars/current").json()
    assert current["avatar_version_id"] == version["id"]
    assert current["person_reference"] is None  # realistic standard image not generated yet
    assert current["assets"][0]["asset_kind"] == "mesh_glb"
    assert current["assets"][0]["url"] == f"/api/avatars/assets/{mesh['id']}"


# 2. three different bodies in sequence, each accurate and unique
def test_three_different_fit_jobs_sequential(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, _ = _sign_in(api.app, "worker_three")
    cases = [
        ("H160-88-64-94", {"height_cm": 160, "bust_cm": 88, "waist_cm": 64, "hip_cm": 94, "shoulder_width_cm": 37}),
        ("H152-84-68-92", {"height_cm": 152, "bust_cm": 84, "waist_cm": 68, "hip_cm": 92}),
        ("H168-96-80-102", {"height_cm": 168, "bust_cm": 96, "waist_cm": 80, "hip_cm": 102}),
    ]
    settings = _worker_settings(dsn, upload_root, worker_id="test-w3")
    from app.db.connect import connect

    results = []
    for name, inputs in cases:
        version, job = _create_and_queue(client, inputs, f"three-{name}")
        with connect(dsn) as conn:
            outcome = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
        assert outcome is not None and outcome.status == "succeeded", (name, outcome)
        detail = client.get(f"/api/avatars/versions/{version['id']}").json()
        assert detail["version"]["status"] == "fit_ready"
        errors = detail["version"]["fitting_errors_cm"]
        assert all(abs(errors[k]) <= tol for k, tol in {
            "height_cm": 0.5, "bust_cm": 1.5, "waist_cm": 1.5, "hip_cm": 1.5
        }.items() if k in inputs)
        results.append((name, detail["version"]["version_no"], detail["version"]["anny_parameters"]["phenotypes"]["height"]))
    # different target heights produce different fitted phenotype vectors & versions
    assert [r[1] for r in results] == [1, 2, 3]
    assert len({round(r[2], 3) for r in results}) == 3


# 3. two workers concurrently claim separate jobs (FOR UPDATE SKIP LOCKED)
def test_two_workers_claim_concurrently_without_duplicates(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, _ = _sign_in(api.app, "worker_race")
    v1, j1 = _create_and_queue(client, {"height_cm": 158, "waist_cm": 66}, "race-a")
    v2, j2 = _create_and_queue(client, {"height_cm": 166, "waist_cm": 72}, "race-b")
    from app.db.connect import connect
    from app.db import avatar as repo

    # Hold row locks on both jobs in an outer transaction, then verify a second
    # session with SKIP LOCKED cannot claim them; releasing lets claims succeed.
    import threading

    claimed: list[tuple[str, str]] = []
    barrier = threading.Barrier(2)

    def worker(worker_id: str):
        with connect(dsn) as conn:
            barrier.wait(timeout=10)
            job = repo.claim_next_job(
                conn, worker_id=worker_id, max_attempts=3, reclaim_stale_seconds=60
            )
            if job is not None:
                claimed.append((worker_id, job.id))

    t1 = threading.Thread(target=worker, args=("race-1",))
    t2 = threading.Thread(target=worker, args=("race-2",))
    t1.start(); t2.start(); t1.join(timeout=15); t2.join(timeout=15)
    assert sorted(j for _w, j in claimed) == sorted([j1["id"], j2["id"]])
    assert len(claimed) == 2
    # a third claim finds nothing
    with connect(dsn) as conn:
        assert repo.claim_next_job(conn, worker_id="race-3", max_attempts=3, reclaim_stale_seconds=60) is None

    # now actually run both claimed jobs to succeeded using the worker
    settings1 = _worker_settings(dsn, upload_root, worker_id="race-1")
    # jobs are 'running' under race-1/race-2; simulate completing one via runner internals:
    # reset to queued then run sequentially to keep the test deterministic.
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set status='queued', started_at=null, heartbeat_at=null, "
            "worker_id=null, attempts=0 where id = any(%s::uuid[])",
            ([j1["id"], j2["id"]],),
        )
        conn.commit()
    settings = _worker_settings(dsn, upload_root, worker_id="race-final")
    with connect(dsn) as conn:
        first = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
        second = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
    assert first is not None and first.status == "succeeded"
    assert second is not None and second.status == "succeeded"
    assert {first.job_id, second.job_id} == {j1["id"], j2["id"]}


# 4. crash after claim → stale reclaim → completes; max attempts stops retries
def test_worker_crash_and_stale_reclaim(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, _ = _sign_in(api.app, "worker_crash")
    version, job = _create_and_queue(client, {"height_cm": 162, "bust_cm": 86, "waist_cm": 70}, "crash-1")
    from app.db.connect import connect
    from app.db import avatar as repo

    with connect(dsn) as conn:
        claimed = repo.claim_next_job(conn, worker_id="dead-worker", max_attempts=3, reclaim_stale_seconds=60)
    assert claimed is not None and claimed.id == job["id"]
    # worker dies without heartbeating; heartbeat ages beyond threshold
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() - interval '10 minutes' where id=%s",
            (job["id"],),
        )
        conn.commit()
    # a worker with normal threshold does not grab the running job
    with connect(dsn) as conn:
        assert repo.claim_next_job(conn, worker_id="w-impatient", max_attempts=3, reclaim_stale_seconds=3600) is None
    # recovery worker reclaims (attempt 2) and finishes the real fit
    settings = _worker_settings(dsn, upload_root, worker_id="recover-w", stale=60)
    with connect(dsn) as conn:
        outcome = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
    assert outcome is not None and outcome.status == "succeeded"
    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"
    got = client.get(f"/api/avatars/jobs/{job['id']}").json()["job"]
    assert got["status"] == "succeeded"
    assert got["attempts"] == 2

    # max attempts: a running job with attempts == max fails with worker_timeout
    version2, job2 = _create_and_queue(client, {"height_cm": 155}, "crash-2")
    with connect(dsn) as conn:
        claimed2 = repo.claim_next_job(conn, worker_id="w-attempts", max_attempts=1, reclaim_stale_seconds=60)
    assert claimed2 is not None and claimed2.id == job2["id"]
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() - interval '10 minutes' where id=%s",
            (job2["id"],),
        )
        conn.commit()
    with connect(dsn) as conn:
        assert repo.claim_next_job(conn, worker_id="w-next", max_attempts=1, reclaim_stale_seconds=60) is None
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select status, error_code from avatar_fit_jobs where id=%s", (job2["id"],))
        assert cur.fetchone() == ("failed", "worker_timeout")
        cur.execute("select status from avatar_versions where id=%s", (version2["id"],))
        assert cur.fetchone()[0] == "fit_failed"


# 5. same idempotency key submitted twice → one job and one computation
def test_same_idempotency_key_is_computed_once(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, _ = _sign_in(api.app, "worker_idem")
    version, job = _create_and_queue(client, {"height_cm": 164, "bust_cm": 88}, "same-key")
    again = client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": "same-key"},
        headers=_csrf(client),
    )
    assert again.status_code == 202
    assert again.json()["idempotent_replay"] is True
    assert again.json()["job"]["id"] == job["id"]

    settings = _worker_settings(dsn, upload_root, worker_id="idem-w")
    from app.db.connect import connect

    with connect(dsn) as conn:
        first = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
        second = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
    assert first is not None and first.status == "succeeded"
    assert second is None  # no second queued job existed
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select count(*) from avatar_fit_jobs where user_id = (select user_id from avatar_versions where id=%s)",
            (version["id"],),
        )
        assert cur.fetchone()[0] == 1


# 6. user isolation: worker processes only the owning job and cannot touch another user
def test_worker_isolation_between_users(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    alice, alice_user = _sign_in(api.app, "worker_iso_a")
    bob, bob_user = _sign_in(api.app, "worker_iso_b")
    va, ja = _create_and_queue(alice, {"height_cm": 158, "waist_cm": 66}, "iso-a")
    vb, jb = _create_and_queue(bob, {"height_cm": 168, "waist_cm": 74}, "iso-b")
    from app.db.connect import connect

    settings = _worker_settings(dsn, upload_root, worker_id="iso-w")
    with connect(dsn) as conn:
        o1 = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
        o2 = runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage)
    assert {o1.job_id, o2.job_id} == {ja["id"], jb["id"]}
    # each version got its own measurements/mesh
    da = alice.get(f"/api/avatars/versions/{va['id']}").json()
    db_ = bob.get(f"/api/avatars/versions/{vb['id']}").json()
    assert abs(da["version"]["fitted_dimensions_cm"]["height_cm"] - 158.0) <= 0.5
    assert abs(db_["version"]["fitted_dimensions_cm"]["height_cm"] - 168.0) <= 0.5
    assert da["assets"][0]["url"].startswith("/api/avatars/assets/")
    assert db_["assets"][0]["url"].startswith("/api/avatars/assets/")
    # cross-user reads are 404
    assert alice.get(da["assets"][0]["url"]).status_code == 200
    assert bob.get(da["assets"][0]["url"]).status_code == 404
    assert alice.get(f"/api/avatars/jobs/{jb['id']}").status_code == 404


# 7. photo deletion keeps fitted mesh asset; discarded asset is cleaned via queue
def test_photo_delete_and_asset_lifecycle(api, worker_env):
    dsn, upload_root, storage, runner = worker_env
    client, user = _sign_in(api.app, "worker_life")
    version, job = _create_and_queue(client, {"height_cm": 160, "bust_cm": 85}, "life-1")
    settings = _worker_settings(dsn, upload_root, worker_id="life-w")
    from app.db.connect import connect

    with connect(dsn) as conn:
        assert runner.run_one_job(conn, dsn=dsn, settings=settings, storage=storage).status == "succeeded"
    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    asset = detail["assets"][0]
    from app.db.connect import connect as _connect
    with _connect(dsn) as _c, _c.cursor() as _cur:
        _cur.execute("select storage_path from avatar_assets where id=%s", (asset["id"],))
        asset_rel = _cur.fetchone()[0]
    mesh_path = upload_root / asset_rel
    assert mesh_path.exists()

    # delete the source photo → version and mesh asset remain
    photo_id = detail["version"]["photo_reference_id"]
    assert client.delete(f"/api/avatars/photos/{photo_id}", headers=_csrf(client)).status_code == 200
    assert client.get(f"/api/avatars/versions/{version['id']}").json()["assets"][0]["id"] == asset["id"]
    assert mesh_path.exists()

    # run cleanup: photo file is removed, mesh is NOT
    from app.maintenance.cleanup import run_cleanup

    with connect(dsn) as conn:
        report = run_cleanup(conn, storage)
    assert report.files_deleted >= 1
    assert not (upload_root / f"avatars/{user['id']}/photos/{photo_id}.jpg").exists()
    assert mesh_path.exists()

    # discard the fit_ready draft → asset queued and cleanup deletes only the mesh
    resp = client.post(f"/api/avatars/versions/{version['id']}/discard", json={}, headers=_csrf(client))
    assert resp.status_code == 200
    assert resp.json()["version"]["status"] == "discarded"
    with connect(dsn) as conn:
        report2 = run_cleanup(conn, storage)
    assert report2.files_deleted >= 1
    assert not mesh_path.exists()
    assert client.get(asset["url"]).status_code == 404


# 8. Web and worker run as separate processes (web venv has no Anny)
def test_worker_cli_runs_as_separate_process(api, worker_env):
    dsn, upload_root, storage, _runner = worker_env
    client, _ = _sign_in(api.app, "worker_cli")
    version, job = _create_and_queue(client, {"height_cm": 161, "waist_cm": 67}, "cli-1")

    env = os.environ.copy()
    # The research interpreter lacks psycopg (installed in the production venv);
    # the worker image will have its own complete dependency set.
    prod_sp = str(BACKEND_ROOT / ".venv/lib/python3.12/site-packages")
    existing_pp = env.get("PYTHONPATH", "")
    env.update(
        {
            "DATABASE_URL": dsn,
            "UPLOAD_ROOT": str(upload_root),
            "AVATAR_WORKER_ID": "cli-w",
            "AVATAR_WORKER_TORCH_THREADS": "1",
            "PYTHONPATH": os.pathsep.join(x for x in [str(SRC), prod_sp, existing_pp] if x),
        }
    )
    proc = subprocess.run(
        [sys.executable, "-m", "app.avatar_worker", "--once", "--worker-id", "cli-w"],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-1000:]
    lines = [l for l in proc.stdout.splitlines() if l.startswith("{")]
    assert lines and json.loads(lines[-1])["status"] == "succeeded"
    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"

    # Web process (production venv) can import the app without Anny/torch installed.
    web_venv = BACKEND_ROOT / ".venv/bin/python"
    if web_venv.exists() and Path(sys.executable) != web_venv:
        probe = subprocess.run(
            [str(web_venv), "-c", "import importlib.util,sys; import app.main; "
             "print(importlib.util.find_spec('anny') is None, importlib.util.find_spec('torch') is None)"],
            cwd=str(BACKEND_ROOT),
            capture_output=True,
            text=True,
        )
        assert probe.returncode == 0, probe.stderr[-500:]
        assert probe.stdout.strip() == "True True"


# ---- Stage 20C-2 Phase 1: HTTP bridge mode (worker without shared DB/files) ----

class _InProcessBridge:
    """Adapter over FastAPI TestClient to mimic HttpBridge (same API surface)."""

    def __init__(self, client, token):
        self._client = client
        self._headers = {"X-Worker-Token": token}

    def health(self):
        return self._client.get("/api/internal/worker/health", headers=self._headers).json()

    def claim(self, *, worker_id, max_attempts, reclaim_stale_seconds):
        resp = self._client.post(
            "/api/internal/worker/jobs/claim",
            params={
                "worker_id": worker_id,
                "max_attempts": max_attempts,
                "reclaim_stale_seconds": reclaim_stale_seconds,
            },
            headers=self._headers,
        )
        return resp.json().get("job")

    def heartbeat(self, *, job_id, worker_id):
        resp = self._client.post(
            f"/api/internal/worker/jobs/{job_id}/heartbeat",
            json={"worker_id": worker_id},
            headers=self._headers,
        )
        return bool(resp.json().get("ok"))

    def upload_glb(self, *, job_id, worker_id, glb):
        resp = self._client.post(
            f"/api/internal/worker/jobs/{job_id}/glb",
            params={"worker_id": worker_id},
            content=glb,
            headers=self._headers,
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def complete(self, *, job_id, worker_id, payload):
        resp = self._client.post(
            f"/api/internal/worker/jobs/{job_id}/complete",
            json={"worker_id": worker_id, **payload},
            headers=self._headers,
        )
        assert resp.status_code == 200, resp.text

    def fail(self, *, job_id, worker_id, error_code, result_summary=None):
        self._client.post(
            f"/api/internal/worker/jobs/{job_id}/fail",
            json={"worker_id": worker_id, "error_code": error_code, "result_summary": result_summary or {}},
            headers=self._headers,
        )


def test_http_bridge_real_fit_without_db_access(api, monkeypatch):
    """Worker in HTTP mode (no DB conn, no shared UPLOAD_ROOT) fits via Web bridge."""
    from fastapi.testclient import TestClient

    from app.avatar_worker import runner
    from app.avatar_worker.settings import WorkerSettings

    token = "bridge-test-token-0123456789abcdef"
    monkeypatch.setenv("AVATAR_WORKER_TOKEN", token)
    client, user = _sign_in(api.app, "worker_http_bridge")
    version, job = _create_and_queue(
        client, {"height_cm": 160, "bust_cm": 88, "waist_cm": 64, "hip_cm": 94, "shoulder_width_cm": 37}, "http-1"
    )
    settings = WorkerSettings(
        database_url="",  # no DB in HTTP mode
        worker_id="http-w",
        max_attempts=3,
        reclaim_stale_seconds=180,
        poll_interval_seconds=0.1,
        heartbeat_seconds=2.0,
        torch_threads=1,
        cache_dir=os.environ.get("ANNY_CACHE_DIR"),
        anny_model_dir=None,
        upload_root="/nonexistent-must-not-be-used",
        web_base_url="http://testserver",
        worker_token=token,
    )
    assert settings.transport == "http"
    raw_client = TestClient(api.app)
    raw_client.__enter__()
    try:
        bridge = _InProcessBridge(raw_client, token)
        outcomes = runner.run_worker(settings, once=True, bridge=bridge)
    finally:
        raw_client.__exit__(None, None, None)
    assert len(outcomes) == 1 and outcomes[0].status == "succeeded", outcomes
    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"
    assert abs(detail["version"]["fitted_dimensions_cm"]["height_cm"] - 160.0) <= 0.5
    assert detail["version"]["fitting_errors_cm"]["bust_cm"] is not None
    assert detail["version"]["anny_parameters"]["phenotypes"]["gender"] == 1.0
    assets = detail["assets"]
    assert [a["asset_kind"] for a in assets] == ["mesh_glb"]
    glb = client.get(assets[0]["url"])
    assert glb.status_code == 200
    assert glb.content[:4] == b"glTF"
    assert len(glb.content) > 100_000
    # the worker's configured (nonexistent) upload root was never touched
    assert not os.path.exists("/nonexistent-must-not-be-used")


def test_http_bridge_worker_health_endpoint(monkeypatch):
    from urllib.request import urlopen
    import json as _json
    import socket

    from app.avatar_worker.health import start_health_server

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = start_health_server(port)
    try:
        with urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
            assert resp.status == 200
            assert _json.loads(resp.read())["role"] == "avatar-worker"
    finally:
        server.shutdown()
        server.server_close()


def test_http_bridge_real_network_worker_process(api, monkeypatch):
    """Real HTTP transport: a separate process with only the bridge URL + token
    (no DATABASE_URL, no UPLOAD_ROOT) fits a job through a live Web server."""
    import socket

    import uvicorn

    from app.avatar_worker.http_transport import HttpBridge

    token = "bridge-net-token-0123456789abcdef"
    monkeypatch.setenv("AVATAR_WORKER_TOKEN", token)
    client, _user = _sign_in(api.app, "worker_http_net")
    version, job = _create_and_queue(client, {"height_cm": 162, "waist_cm": 68}, "http-net-1")

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config = uvicorn.Config(api.app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    import threading

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    import time

    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started

    env = os.environ.copy()
    prod_sp = str(BACKEND_ROOT / ".venv/lib/python3.12/site-packages")
    env.update(
        {
            "PYTHONPATH": os.pathsep.join([str(SRC), prod_sp, env.get("PYTHONPATH", "")]),
            "AVATAR_WEB_BASE_URL": f"http://127.0.0.1:{port}",
            "AVATAR_WORKER_TOKEN": token,
            "AVATAR_WORKER_ID": "net-w",
            "AVATAR_WORKER_TORCH_THREADS": "1",
            "AVATAR_WORKER_HEALTH": "0",
        }
    )
    env.pop("DATABASE_URL", None)
    env.pop("UPLOAD_ROOT", None)
    proc = subprocess.run(
        [sys.executable, "-m", "app.avatar_worker", "--once"],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    try:
        assert proc.returncode == 0, proc.stderr[-1200:]
        lines = [l for l in proc.stdout.splitlines() if l.startswith("{")]
        assert lines and json.loads(lines[-1])["status"] == "succeeded"
        bridge = HttpBridge(f"http://127.0.0.1:{port}", token)
        assert bridge.health()["ok"] is True
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"
    assert detail["assets"][0]["asset_kind"] == "mesh_glb"
    glb = client.get(detail["assets"][0]["url"])
    assert glb.status_code == 200 and glb.content[:4] == b"glTF"
