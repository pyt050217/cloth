"""Stage 20C-2 Phase 1: Web internal worker bridge tests (real test DB, no Anny needed).

Covers:
- bridge endpoints reject missing/wrong token (404, no existence leak) and are
  reachable without a browser session only with the service token;
- the regular CSRF rules still apply everywhere else;
- claim → heartbeat → GLB upload → complete writes the real private asset path
  chosen by the Web (worker cannot pick arbitrary paths) and the version becomes
  fit_ready;
- stale reclaim and cross-worker rejection;
- fail path.
"""

from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import avatar as repo
from app.db.connect import connect

TOKEN = "test-worker-bridge-token-0123456789"


def _jpeg() -> bytes:
    im = Image.new("RGB", (600, 900), (190, 170, 160))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _minimal_glb() -> bytes:
    """A tiny but valid GLB container with the glTF magic."""
    body = b'{"asset":{"version":"2.0"}}'
    padding = (4 - len(body) % 4) % 4
    body += b" " * padding
    total = 12 + 8 + len(body)
    import struct

    header = b"glTF" + struct.pack("<II", 2, total)
    chunk = struct.pack("<I", len(body)) + b"JSON" + body
    return header + chunk


def _sign_in(app, username: str):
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


@pytest.fixture()
def bridge(api, monkeypatch):
    monkeypatch.setenv("AVATAR_WORKER_TOKEN", TOKEN)
    return TestClient(api.app), {"X-Worker-Token": TOKEN}


def _make_job(api, client, user, inputs, key="bridge-1"):
    photo = client.post(
        "/api/avatars/photos",
        data={"photo_kind": "front_full_body"},
        files={"image": ("f.jpg", _jpeg(), "image/jpeg")},
        headers=_csrf(client),
    ).json()["photo"]
    version = client.post(
        "/api/avatars/versions",
        json={"user_inputs": inputs, "photos": [{"role": "front_full_body", "photo_id": photo["id"]}]},
        headers=_csrf(client),
    ).json()["version"]
    job = client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": key},
        headers=_csrf(client),
    ).json()["job"]
    return version, job


def test_bridge_requires_valid_token_and_is_hidden(api, monkeypatch):
    monkeypatch.setenv("AVATAR_WORKER_TOKEN", TOKEN)
    anon = TestClient(api.app)
    anon.__enter__()
    try:
        # no token, browser session or not
        assert anon.get("/api/internal/worker/health").status_code == 404
        assert anon.post("/api/internal/worker/jobs/claim").status_code in (403, 404)
        # wrong token
        assert anon.get(
            "/api/internal/worker/health", headers={"X-Worker-Token": "wrong-token-000000000"}
        ).status_code == 404
        # correct token
        ok = anon.get("/api/internal/worker/health", headers={"X-Worker-Token": TOKEN})
        assert ok.status_code == 200
        assert ok.json()["ok"] is True
        assert ok.json()["tryon_enabled"] is False
    finally:
        anon.__exit__(None, None, None)


def test_bridge_disabled_when_token_not_configured(api, monkeypatch):
    monkeypatch.delenv("AVATAR_WORKER_TOKEN", raising=False)
    anon = TestClient(api.app)
    anon.__enter__()
    try:
        assert anon.get(
            "/api/internal/worker/health", headers={"X-Worker-Token": TOKEN}
        ).status_code == 404
    finally:
        anon.__exit__(None, None, None)


def test_bridge_claim_heartbeat_glb_complete_flow(api, bridge):
    http, headers = bridge
    client, user = _sign_in(api.app, "bridge_alice")
    version, job = _make_job(api, client, user, {"height_cm": 160, "bust_cm": 86})

    claim = http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w1", "max_attempts": 3, "reclaim_stale_seconds": 60},
        headers=headers,
    )
    assert claim.status_code == 200, claim.text
    claimed = claim.json()["job"]
    assert claimed["id"] == job["id"]
    assert claimed["avatar_version_id"] == version["id"]
    assert claimed["version"]["version_no"] == 1
    assert claimed["attempts"] == 1
    assert claimed["input_payload"]["targets"]["height_cm"] == 160.0

    # queue now empty for a second worker
    assert http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w2", "max_attempts": 3, "reclaim_stale_seconds": 60},
        headers=headers,
    ).json()["job"] is None

    hb = http.post(
        f"/api/internal/worker/jobs/{job['id']}/heartbeat",
        json={"worker_id": "w1"},
        headers=headers,
    )
    assert hb.status_code == 200 and hb.json()["ok"] is True
    # wrong worker cannot heartbeat
    assert http.post(
        f"/api/internal/worker/jobs/{job['id']}/heartbeat",
        json={"worker_id": "w-other"},
        headers=headers,
    ).json()["ok"] is False

    glb = _minimal_glb()
    up = http.post(
        f"/api/internal/worker/jobs/{job['id']}/glb",
        params={"worker_id": "w1"},
        content=glb,
        headers=headers,
    )
    assert up.status_code == 200, up.text
    asset = up.json()["asset"]
    assert asset["asset_kind"] == "mesh_glb"
    assert asset["byte_size"] == len(glb)
    # server chose the storage path — verify on disk
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select storage_path from avatar_assets where id=%s", (asset["id"],))
        rel = cur.fetchone()[0]
    assert rel == f"avatars/{user['id']}/{version['avatar_id']}/1/mesh/mesh.glb"
    stored = api.app.state.upload_root / rel
    assert stored.exists() and stored.read_bytes() == glb

    # non-GLB bytes rejected
    bad = http.post(
        f"/api/internal/worker/jobs/{job['id']}/glb",
        params={"worker_id": "w1"},
        content=b"not a glb",
        headers=headers,
    )
    assert bad.status_code == 400

    fitted = {"height_cm": 160.1, "bust_cm": 86.2, "waist_cm": 68.0, "hip_cm": 92.0}
    errors = {"height_cm": 0.1, "bust_cm": 0.2}
    done = http.post(
        f"/api/internal/worker/jobs/{job['id']}/complete",
        json={
            "worker_id": "w1",
            "fitted_dimensions_cm": fitted,
            "fitting_errors_cm": errors,
            "anny_parameters": {"phenotypes": {"gender": 1.0, "asian": 1.0}},
            "result_summary": {"all_pass": True, "geometry": {"watertight": True}},
        },
        headers=headers,
    )
    assert done.status_code == 200, done.text

    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_ready"
    assert detail["version"]["fitted_dimensions_cm"] == fitted
    assert detail["version"]["fitting_errors_cm"] == errors
    assert detail["assets"][0]["id"] == asset["id"]
    # the owner can download the uploaded GLB through the authenticated asset URL
    download = client.get(detail["assets"][0]["url"])
    assert download.status_code == 200 and download.content == glb
    # another user cannot
    bob, _ = _sign_in(api.app, "bridge_bob")
    assert bob.get(detail["assets"][0]["url"]).status_code == 404

    # completing a second time is rejected (no longer running)
    again = http.post(
        f"/api/internal/worker/jobs/{job['id']}/complete",
        json={
            "worker_id": "w1",
            "fitted_dimensions_cm": fitted,
            "fitting_errors_cm": errors,
            "anny_parameters": {},
            "result_summary": {},
        },
        headers=headers,
    )
    assert again.status_code == 404


def test_bridge_fail_marks_version_fit_failed_and_keeps_error(api, bridge):
    http, headers = bridge
    client, user = _sign_in(api.app, "bridge_fail")
    version, job = _make_job(api, client, user, {"height_cm": 160}, key="bridge-fail")
    claim = http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w-fail", "max_attempts": 3, "reclaim_stale_seconds": 60},
        headers=headers,
    ).json()["job"]
    assert claim["id"] == job["id"]
    resp = http.post(
        f"/api/internal/worker/jobs/{job['id']}/fail",
        json={"worker_id": "w-fail", "error_code": "internal_error", "result_summary": {}},
        headers=headers,
    )
    assert resp.status_code == 200
    detail = client.get(f"/api/avatars/versions/{version['id']}").json()
    assert detail["version"]["status"] == "fit_failed"
    assert detail["jobs"][0]["status"] == "failed"
    assert detail["jobs"][0]["error_code"] == "internal_error"


def test_bridge_stale_reclaim_through_claim_endpoint(api, bridge):
    http, headers = bridge
    client, user = _sign_in(api.app, "bridge_stale")
    version, job = _make_job(api, client, user, {"height_cm": 160}, key="bridge-stale")
    first = http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w-dead", "max_attempts": 2, "reclaim_stale_seconds": 60},
        headers=headers,
    ).json()["job"]
    assert first["id"] == job["id"]
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() - interval '5 minutes' where id=%s",
            (job["id"],),
        )
        conn.commit()
    # normal threshold doesn't grab it
    assert http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w-impatient", "max_attempts": 2, "reclaim_stale_seconds": 3600},
        headers=headers,
    ).json()["job"] is None
    reclaimed = http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "w-recover", "max_attempts": 2, "reclaim_stale_seconds": 60},
        headers=headers,
    ).json()["job"]
    assert reclaimed["id"] == job["id"]
    assert reclaimed["attempts"] == 2


def test_bridge_does_not_change_normal_csrf_rules(api, bridge):
    http, headers = bridge
    client, _ = _sign_in(api.app, "bridge_csrf")
    # browser endpoint still requires CSRF even with worker token header
    resp = client.post(
        "/api/avatars/versions",
        json={"user_inputs": {"height_cm": 160}},
        headers=headers,
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_bridge_rejects_path_injection_and_foreign_job_tampering(api, bridge):
    http, headers = bridge
    alice, _a = _sign_in(api.app, "bridge_inject_a")
    bob, _b = _sign_in(api.app, "bridge_inject_b")
    va, ja = _make_job(api, alice, _a, {"height_cm": 160}, key="inj-a")
    vb, jb = _make_job(api, bob, _b, {"height_cm": 165}, key="inj-b")
    claim = http.post(
        "/api/internal/worker/jobs/claim",
        params={"worker_id": "inj-w", "max_attempts": 2, "reclaim_stale_seconds": 60},
        headers=headers,
    )
    assert claim.status_code == 200
    # client cannot supply storage paths: extra query/body path hints are ignored
    first = claim.json()["job"]
    job_id = first["id"]
    up = http.post(
        f"/api/internal/worker/jobs/{job_id}/glb",
        params={"worker_id": "inj-w", "path": "../../frontend/public/pwn.glb"},
        content=_minimal_glb(),
        headers=headers,
    )
    assert up.status_code == 200
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select storage_path from avatar_assets where id=%s", (up.json()["asset"]["id"],))
        rel = cur.fetchone()[0]
    assert rel.startswith("avatars/") and "/photos/" not in rel and ".." not in rel
    assert not (api.app.state.upload_root.parent / "pwn.glb").exists()
    # wrong worker_id cannot complete/upload for this job
    assert http.post(
        f"/api/internal/worker/jobs/{job_id}/complete",
        json={
            "worker_id": "someone-else",
            "fitted_dimensions_cm": {},
            "fitting_errors_cm": {},
            "anny_parameters": {},
            "result_summary": {},
        },
        headers=headers,
    ).status_code == 404
    # reject oversized body (content-length guard)
    big = b"glTF" + b"\x00" * (4 * 1024 * 1024 + 10)
    too_big = http.post(
        f"/api/internal/worker/jobs/{job_id}/glb",
        params={"worker_id": "inj-w"},
        content=big,
        headers=headers,
    )
    assert too_big.status_code in (400, 413)
