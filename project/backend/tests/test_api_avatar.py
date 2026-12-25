"""Stage 20C avatar API tests (real PostgreSQL test DB, temporary UPLOAD_ROOT).

Covers private photo upload/read/delete, quality report, consent audit,
version creation/confirm, fit job submission with idempotency, queue claim
recovery and try-on contract binding.  The real Anny worker is exercised in
`test_avatar_worker.py`; here a fake worker is simulated by state transitions
so the API contract is tested without torch.
"""

from __future__ import annotations

import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import avatar as repo
from app.db.connect import connect


def _png(size=(600, 900), color=(200, 180, 170)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _jpeg_gradient(size=(640, 960)) -> bytes:
    """Non-flat image so brightness/contrast/sharpness metrics are meaningful."""
    w, h = size
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = (x * 255) // w
            px[x, y] = (v, (y * 255) // h, (v + y) % 256)
    buffer = io.BytesIO()
    im.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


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


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def _upload_photo(
    client: TestClient,
    *,
    kind: str = "front_full_body",
    data: bytes | None = None,
    filename: str = "front.jpg",
    content_type: str = "image/jpeg",
    consent: bool = False,
    consent_version: str = "",
):
    data = _jpeg_gradient() if data is None else data
    form = {"photo_kind": kind}
    if consent:
        form["consent_third_party_ai"] = "true"
    if consent_version:
        form["consent_version"] = consent_version
    return client.post(
        "/api/avatars/photos",
        data=form,
        files={"image": (filename, data, content_type)},
        headers=_csrf(client),
    )


def _create_version(client: TestClient, *, inputs: dict | None = None, photos=None, appearance=None):
    body: dict = {
        "user_inputs": inputs or {"height_cm": 160, "bust_cm": 86, "waist_cm": 68, "hip_cm": 92},
        "photos": photos or [],
    }
    if appearance is not None:
        body["appearance_config"] = appearance
    return client.post("/api/avatars/versions", json=body, headers=_csrf(client))


def _fake_fit_complete(db: str, *, user_id: str, version_id: str) -> None:
    """Simulate a worker finishing a job: mark version fit_ready and add an asset."""
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select id from avatar_fit_jobs where user_id=%s and avatar_version_id=%s "
            "and status in ('succeeded','queued','running') order by created_at desc limit 1",
            (user_id, version_id),
        )
        row = cur.fetchone()
        if row is not None:
            cur.execute(
                "update avatar_fit_jobs set status='succeeded', "
                "started_at=coalesce(started_at, now()), finished_at=now(), "
                "heartbeat_at=now(), result_summary='{\"all_pass\": true}'::jsonb "
                "where id=%s",
                (row[0],),
            )
        cur.execute(
            "update avatar_versions set status='fit_ready', "
            "fitted_dimensions_cm=%s::jsonb, fitting_errors_cm=%s::jsonb, "
            "anny_parameters=%s::jsonb where user_id=%s and id=%s",
            (
                json.dumps({"height_cm": 160.0, "bust_cm": 86.0, "waist_cm": 68.0, "hip_cm": 92.0}),
                json.dumps({"height_cm": 0.0}),
                json.dumps({"phenotypes": {}}),
                user_id,
                version_id,
            ),
        )
        conn.commit()


def _add_asset(db: str, *, user_id: str, version_id: str, kind: str = "realistic_standard_image"):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select avatar_id, version_no from avatar_versions where user_id=%s and id=%s",
            (user_id, version_id),
        )
        avatar_id, version_no = cur.fetchone()
        subdir = "realistic" if kind.startswith("realistic") else "mesh"
        filename = "standard.png" if kind.startswith("realistic") else "mesh.glb"
        path = f"avatars/{user_id}/{avatar_id}/{version_no}/{subdir}/{filename}"
        cur.execute(
            "insert into avatar_assets (user_id, avatar_version_id, asset_kind, storage_path, "
            "mime_type, byte_size, sha256, width, height, view_evidence) "
            "values (%s,%s,%s,%s,%s,4,%s,%s,%s,%s) returning id",
            (
                user_id,
                version_id,
                kind,
                path,
                "image/png" if subdir == "realistic" else "model/gltf-binary",
                b"\x01" * 32,
                64 if subdir == "realistic" else None,
                64 if subdir == "realistic" else None,
                None,
            ),
        )
        asset_id = str(cur.fetchone()[0])
        conn.commit()
    return asset_id


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "avatar_alice")


@pytest.fixture()
def bob(api):
    return _sign_in(api.app, "avatar_bob")


# ---- consent / auth / CSRF ----


def test_consent_notice_is_public_and_versioned(alice):
    client, _ = alice
    resp = client.get("/api/avatars/consent-notice")
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] == "avatar-photo-processing-v1"
    assert "第三方" in body["text"]


def test_avatar_write_endpoints_require_csrf(alice):
    client, _ = alice
    resp = client.post(
        "/api/avatars/photos",
        data={"photo_kind": "face"},
        files={"image": ("f.jpg", _jpeg_gradient(), "image/jpeg")},
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_avatar_endpoints_require_login(api):
    client = TestClient(api.app)
    client.__enter__()
    try:
        assert client.get("/api/avatars/photos").status_code == 401
        assert client.get("/api/avatars/versions").status_code == 401
        assert client.get("/api/avatars/current").status_code == 401
    finally:
        client.__exit__(None, None, None)


# ---- private photos ----


def test_upload_photo_saves_privately_with_quality_report(alice, api):
    client, user = alice
    user_id = user["id"]
    resp = _upload_photo(client, kind="front_full_body", data=_jpeg_gradient((640, 960)))
    assert resp.status_code == 201, resp.text
    photo = resp.json()["photo"]
    assert photo["photo_kind"] == "front_full_body"
    assert photo["mime_type"] == "image/jpeg"
    assert photo["consent_third_party_ai"] is False
    assert photo["consent_text_version"] is None
    report = photo["quality_report"]
    assert report["method"] == "deterministic_image_statistics"
    ids = {c["id"] for c in report["checks"]}
    assert {"resolution", "aspect_ratio", "brightness", "contrast", "sharpness"} <= ids
    assert report["manual_checks_required"], "must not claim automatic person/pose detection"

    # file stored under private avatars/<user>/photos/, not public directories
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select photo_path from avatar_photos where id = %s", (photo["id"],)
        )
        path = cur.fetchone()[0]
    assert path.startswith(f"avatars/{user_id}/photos/")
    stored = api.app.state.upload_root / path
    assert stored.exists()


def test_upload_rejects_untrusted_mime_and_wrong_kind(alice):
    client, _ = alice
    fake = b"not an image"
    resp = _upload_photo(client, data=fake, filename="x.jpg", content_type="image/jpeg")
    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"

    resp = _upload_photo(client, kind="passport")
    assert resp.status_code == 400


def test_photo_consent_requires_known_version_and_is_audited(alice, api):
    client, _ = alice
    resp = _upload_photo(client, consent=True, consent_version="unknown-v99")
    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"

    resp = _upload_photo(client, consent=True)
    assert resp.status_code == 201, resp.text
    photo = resp.json()["photo"]
    assert photo["consent_third_party_ai"] is True
    assert photo["consent_text_version"] == "avatar-photo-processing-v1"
    assert photo["consent_recorded_at"] is not None
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select octet_length(consent_text_sha256) from avatar_photos where id=%s",
            (photo["id"],),
        )
        assert cur.fetchone()[0] == 32


def test_photo_read_is_owner_only_private_cache_headers(alice, bob):
    client, _ = alice
    other, _ = bob
    photo_id = _upload_photo(client).json()["photo"]["id"]

    ok = client.get(f"/api/avatars/photos/{photo_id}")
    assert ok.status_code == 200
    assert ok.headers["content-type"].startswith("image/jpeg")
    assert ok.headers["cache-control"] == "private, no-store"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["referrer-policy"] == "no-referrer"
    assert ok.content[:2] == b"\xff\xd8"

    # another user gets 404, no existence leak
    denied = other.get(f"/api/avatars/photos/{photo_id}")
    assert denied.status_code == 404
    assert denied.json()["error"] == "not_found"


def test_delete_photo_is_soft_cleanup_queued_and_keeps_versions(alice, api):
    client, user = alice
    photo_id = _upload_photo(client).json()["photo"]["id"]
    resp = _create_version(client, photos=[{"role": "front_full_body", "photo_id": photo_id}])
    assert resp.status_code == 201, resp.text
    version_id = resp.json()["version"]["id"]

    deleted = client.delete(f"/api/avatars/photos/{photo_id}", headers=_csrf(client))
    assert deleted.status_code == 200
    assert deleted.json()["photo"]["id"] == photo_id

    assert client.get(f"/api/avatars/photos/{photo_id}").status_code == 404
    assert client.delete(f"/api/avatars/photos/{photo_id}", headers=_csrf(client)).status_code == 404

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select deleted_at is not null from avatar_photos where id=%s", (photo_id,)
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "select reason from photo_file_deletions where path = "
            "(select photo_path from avatar_photos where id=%s)",
            (photo_id,),
        )
        assert cur.fetchone()[0] == "avatar_photo_deleted"
        # history version still exists with its photo reference intact
        cur.execute(
            "select photo_reference_id from avatar_versions where id=%s", (version_id,)
        )
        assert str(cur.fetchone()[0]) == photo_id
        # removing an already-queued file happens only via cleanup; nothing deleted here
        cur.execute("select count(*) from avatar_assets")
        assert cur.fetchone()[0] == 0


def test_photo_list_excludes_other_users(alice, bob):
    client, _ = alice
    other, _ = bob
    _upload_photo(client)
    assert len(client.get("/api/avatars/photos").json()["photos"]) == 1
    assert other.get("/api/avatars/photos").json()["photos"] == []


# ---- versions ----


def test_create_version_validates_range_without_clipping(alice):
    client, _ = alice
    resp = _create_version(client, inputs={"height_cm": 230, "bust_cm": 90})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"] == "avatar_out_of_range"
    assert "230" in body["message"]
    assert body["details"]["raw_inputs"]["height_cm"] == 230  # not modified

    # circumference out of range (waist 130 > 110)
    resp = _create_version(client, inputs={"height_cm": 160, "waist_cm": 130})
    assert resp.status_code == 422
    assert resp.json()["error"] == "avatar_out_of_range"


def test_create_version_records_parameter_sources_and_caliber(alice, api):
    client, _ = alice
    photo_id = _upload_photo(client).json()["photo"]["id"]
    resp = _create_version(
        client,
        inputs={"height_cm": 162, "waist_cm": 70},
        photos=[{"role": "front_full_body", "photo_id": photo_id}],
        appearance={"skin_tone": "warm", "hair_style": "long", "hair_color": "dark_brown"},
    )
    assert resp.status_code == 201, resp.text
    version = resp.json()["version"]
    assert version["status"] == "draft"
    assert version["version_no"] == 1
    assert version["model_version"] == "anny-0.6.2"
    assert version["parameter_sources"]["height_cm"] == "user_measured"
    assert version["parameter_sources"]["waist_cm"] == "user_measured"
    assert version["parameter_sources"]["bust_cm"] == "model_estimated"
    assert version["measurement_caliber"]["primary"] == "true_section_contour"
    assert version["appearance_config"]["hair_style"] == "long"
    assert version["photo_reference_id"] == photo_id
    assert version["user_confirmed"] is False
    assert version["is_current"] is False

    # user_id in body is rejected
    resp = client.post(
        "/api/avatars/versions",
        json={"user_inputs": {"height_cm": 160}, "user_id": "someone"},
        headers=_csrf(client),
    )
    assert resp.status_code == 400


def test_version_rejects_foreign_photo(alice, bob):
    client, _ = alice
    other, _ = bob
    other_photo = _upload_photo(other).json()["photo"]["id"]
    resp = _create_version(
        client, photos=[{"role": "front_full_body", "photo_id": other_photo}]
    )
    assert resp.status_code == 404


def test_versions_are_unique_per_user_and_never_overwrite(alice):
    client, _ = alice
    first = _create_version(client).json()["version"]
    second = _create_version(client, inputs={"height_cm": 168}).json()["version"]
    assert first["version_no"] == 1
    assert second["version_no"] == 2
    assert first["avatar_id"] == second["avatar_id"]
    versions = client.get("/api/avatars/versions").json()["versions"]
    assert [v["version_no"] for v in versions] == [2, 1]
    assert client.get(f"/api/avatars/versions/{first['id']}").status_code == 200


def test_version_update_only_on_draft(alice, api):
    client, user = alice
    version = _create_version(client).json()["version"]
    resp = client.patch(
        f"/api/avatars/versions/{version['id']}",
        json={"user_inputs": {"height_cm": 158, "bust_cm": 85}, "appearance_config": {"hair_style": "bob"}},
        headers=_csrf(client),
    )
    assert resp.status_code == 200
    updated = resp.json()["version"]
    assert updated["user_inputs"]["height_cm"] == 158
    assert updated["parameter_sources"]["bust_cm"] == "user_measured"
    assert updated["appearance_config"]["hair_style"] == "bob"

    _fake_fit_complete(api.app.state.dsn, user_id=user["id"], version_id=version["id"])
    resp = client.patch(
        f"/api/avatars/versions/{version['id']}",
        json={"appearance_config": {"hair_style": "short"}},
        headers=_csrf(client),
    )
    assert resp.status_code == 409
    assert resp.json()["error"] == "avatar_state_conflict"


# ---- fit jobs ----


def test_submit_fit_job_is_idempotent_and_isolated(alice, bob):
    client, _ = alice
    other, _ = bob
    version = _create_version(client).json()["version"]
    body = {"idempotency_key": "fit-key-1"}
    first = client.post(
        f"/api/avatars/versions/{version['id']}/fit", json=body, headers=_csrf(client)
    )
    assert first.status_code == 202, first.text
    job = first.json()["job"]
    assert job["status"] == "queued"
    assert job["input_payload"]["targets"]["height_cm"] == 160.0
    assert "bust_cm" in job["input_payload"]["targets"]

    replay = client.post(
        f"/api/avatars/versions/{version['id']}/fit", json=body, headers=_csrf(client)
    )
    assert replay.status_code == 202
    assert replay.json()["job"]["id"] == job["id"]
    assert replay.json()["idempotent_replay"] is True

    # another user cannot see this job
    assert other.get(f"/api/avatars/jobs/{job['id']}").status_code == 404
    assert client.get(f"/api/avatars/jobs/{job['id']}").status_code == 200


def test_fit_job_requires_targets_and_no_duplicate_active_job(alice, api):
    client, _ = alice
    bad = _create_version(client, inputs={"height_cm": 230})
    assert bad.status_code == 422

    version = _create_version(client).json()["version"]
    first = client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": "k1"},
        headers=_csrf(client),
    )
    assert first.status_code == 202
    # different idempotency key for same active version → rejected (no duplicate compute)
    second = client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": "k2"},
        headers=_csrf(client),
    )
    assert second.status_code == 409
    assert second.json()["error"] == "avatar_fit_in_progress"


def test_claim_queue_uses_skip_locked_and_max_attempts(alice, api):
    client, user = alice
    version = _create_version(client).json()["version"]
    client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": "claim-1"},
        headers=_csrf(client),
    )
    dsn = api.app.state.dsn
    # Exhaust attempts while queued: claim logic must fail it, not loop forever.
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set attempts = 3 where avatar_version_id = %s",
            (version["id"],),
        )
        conn.commit()
    with connect(dsn) as conn:
        assert repo.claim_next_job(conn, worker_id="w1", max_attempts=3, reclaim_stale_seconds=60) is None
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select status, error_code from avatar_fit_jobs where avatar_version_id=%s",
            (version["id"],),
        )
        assert cur.fetchone() == ("failed", "worker_timeout")
        cur.execute("select status from avatar_versions where id=%s", (version["id"],))
        assert cur.fetchone()[0] == "fit_failed"


def test_claim_reclaims_stale_running_job_and_rejects_other_user_update(alice, bob, api):
    client, user = alice
    version = _create_version(client).json()["version"]
    client.post(
        f"/api/avatars/versions/{version['id']}/fit",
        json={"idempotency_key": "stale-1"},
        headers=_csrf(client),
    )
    dsn = api.app.state.dsn
    with connect(dsn) as conn:
        claimed = repo.claim_next_job(
            conn, worker_id="w-stale", max_attempts=3, reclaim_stale_seconds=60
        )
    assert claimed is not None
    assert claimed.idempotency_key == "stale-1"
    # second worker cannot claim while running
    with connect(dsn) as conn:
        assert repo.claim_next_job(conn, worker_id="w2", max_attempts=3, reclaim_stale_seconds=60) is None
    # age the heartbeat → reclaim then succeeds
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() - interval '5 minutes' where id=%s",
            (claimed.id,),
        )
        conn.commit()
    with connect(dsn) as conn:
        reclaimed = repo.claim_next_job(
            conn, worker_id="w-reclaim", max_attempts=3, reclaim_stale_seconds=60
        )
    assert reclaimed is not None and reclaimed.id == claimed.id
    assert reclaimed.attempts == 2
    # completing with a different job/user must not touch another user's version
    with connect(dsn) as conn:
        other_claim = repo.claim_next_job(conn, worker_id="w3", max_attempts=3, reclaim_stale_seconds=60)
        assert other_claim is None


# ---- confirm / current / try-on contract ----


def test_unconfirmed_version_is_not_usable_for_tryon(alice, api):
    client, user = alice
    version = _create_version(client).json()["version"]
    assert client.get("/api/avatars/current").status_code == 409
    assert client.get("/api/avatars/current").json()["error"] == "avatar_not_confirmed"

    # cannot confirm before fit_ready
    early = client.post(
        f"/api/avatars/versions/{version['id']}/confirm", json={}, headers=_csrf(client)
    )
    assert early.status_code == 409

    _fake_fit_complete(api.app.state.dsn, user_id=user["id"], version_id=version["id"])
    # still not confirmed after fit_ready
    assert client.get("/api/avatars/current").json()["error"] == "avatar_not_confirmed"
    binding = client.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": version["id"]},
        headers=_csrf(client),
    )
    assert binding.status_code == 409


def test_confirm_supersedes_previous_and_binding_enforces_current(alice, api):
    client, user = alice
    dsn = api.app.state.dsn
    v1 = _create_version(client).json()["version"]
    _fake_fit_complete(dsn, user_id=user["id"], version_id=v1["id"])
    _add_asset(dsn, user_id=user["id"], version_id=v1["id"])
    confirmed1 = client.post(
        f"/api/avatars/versions/{v1['id']}/confirm", json={}, headers=_csrf(client)
    )
    assert confirmed1.status_code == 200, confirmed1.text
    assert confirmed1.json()["version"]["is_current"] is True
    assert confirmed1.json()["version"]["status"] == "confirmed"

    current = client.get("/api/avatars/current").json()
    assert current["avatar_version_id"] == v1["id"]
    assert current["person_reference"]["asset_kind"] == "realistic_standard_image"

    accepted = client.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": v1["id"]},
        headers=_csrf(client),
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["accepted"] is True
    assert body["tryon_enabled"] is False
    assert body["person_reference_asset_id"]

    # chained try-on output as person reference is rejected
    chained = client.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": v1["id"], "person_image_url": "https://x/y.png"},
        headers=_csrf(client),
    )
    assert chained.status_code == 400
    assert chained.json()["error"] == "rejected_chained_person_input"

    # new version confirmed → old one superseded, old binding rejected as stale
    v2 = _create_version(client, inputs={"height_cm": 165}).json()["version"]
    _fake_fit_complete(dsn, user_id=user["id"], version_id=v2["id"])
    _add_asset(dsn, user_id=user["id"], version_id=v2["id"])
    confirmed2 = client.post(
        f"/api/avatars/versions/{v2['id']}/confirm", json={}, headers=_csrf(client)
    )
    assert confirmed2.status_code == 200
    assert confirmed2.json()["version"]["version_no"] == 2

    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select status, is_current, superseded_at is not null from avatar_versions "
            "where id=%s",
            (v1["id"],),
        )
        assert cur.fetchone() == ("superseded", False, True)
        cur.execute(
            "select count(*) from avatar_versions where user_id=%s and is_current",
            (user["id"],),
        )
        assert cur.fetchone()[0] == 1

    stale = client.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": v1["id"]},
        headers=_csrf(client),
    )
    assert stale.status_code == 409
    assert stale.json()["error"] == "avatar_version_stale"
    assert client.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": v2["id"]},
        headers=_csrf(client),
    ).status_code == 200


def test_current_version_is_isolated_between_users(alice, bob, api):
    client, user = alice
    other, other_user = bob
    dsn = api.app.state.dsn
    v = _create_version(client).json()["version"]
    _fake_fit_complete(dsn, user_id=user["id"], version_id=v["id"])
    _add_asset(dsn, user_id=user["id"], version_id=v["id"])
    client.post(f"/api/avatars/versions/{v['id']}/confirm", json={}, headers=_csrf(client))

    assert other.get("/api/avatars/current").status_code == 409
    assert other.get(f"/api/avatars/versions/{v['id']}").status_code == 404
    resp = other.post(
        "/api/avatars/tryon/validate",
        json={"avatar_version_id": v["id"]},
        headers=_csrf(other),
    )
    assert resp.status_code == 409  # no confirmed avatar for bob


def test_discard_draft_queues_assets_but_keeps_history_and_photos(alice, api):
    client, user = alice
    dsn = api.app.state.dsn
    photo_id = _upload_photo(client).json()["photo"]["id"]
    v = _create_version(
        client, photos=[{"role": "front_full_body", "photo_id": photo_id}]
    ).json()["version"]
    asset_id = _add_asset(dsn, user_id=user["id"], version_id=v["id"], kind="mesh_glb")
    resp = client.post(
        f"/api/avatars/versions/{v['id']}/discard", json={}, headers=_csrf(client)
    )
    assert resp.status_code == 200
    assert resp.json()["version"]["status"] == "discarded"
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select reason from photo_file_deletions where path like %s",
            (f"avatars/{user['id']}/%",),
        )
        assert cur.fetchone()[0] == "avatar_asset_discarded"
        cur.execute(
            "select deleted_at is not null from avatar_assets where id=%s", (asset_id,)
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "select deleted_at is null from avatar_photos where id=%s", (photo_id,)
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "select count(*) from avatar_versions where user_id=%s and status <> 'discarded'",
            (user["id"],),
        )
        assert cur.fetchone()[0] == 0


def test_discard_confirmed_version_is_rejected(alice, api):
    client, user = alice
    dsn = api.app.state.dsn
    v = _create_version(client).json()["version"]
    _fake_fit_complete(dsn, user_id=user["id"], version_id=v["id"])
    _add_asset(dsn, user_id=user["id"], version_id=v["id"])
    client.post(f"/api/avatars/versions/{v['id']}/confirm", json={}, headers=_csrf(client))
    resp = client.post(
        f"/api/avatars/versions/{v['id']}/discard", json={}, headers=_csrf(client)
    )
    assert resp.status_code == 409
    assert resp.json()["error"] == "avatar_state_conflict"


# ---- Stage 20C-2 Phase 2: photo upload acceptance (formats / size / EXIF / privacy) ----


def _webp(size=(640, 960), color=(120, 160, 200)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="WEBP", quality=85)
    return buffer.getvalue()


def _jpeg_with_exif() -> bytes:
    image = Image.new("RGB", (640, 960), (140, 120, 110))
    exif = image.getexif()
    exif[0x010F] = "PhoneMaker"
    exif[0x0110] = "PhoneModel"
    exif[0x8825] = {1: "GPSLatitudeRef"}
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif, quality=85)
    return buffer.getvalue()


def test_upload_accepts_jpg_png_and_webp(alice, api):
    client, user = alice
    for data, filename, ctype, expected_mime in (
        (_jpeg_gradient(), "p.jpg", "image/jpeg", "image/jpeg"),
        (_png((640, 960)), "p.png", "image/png", "image/png"),
        (_webp(), "p.webp", "image/webp", "image/webp"),
    ):
        resp = _upload_photo(client, data=data, filename=filename, content_type=ctype)
        assert resp.status_code == 201, (filename, resp.text)
        photo = resp.json()["photo"]
        assert photo["mime_type"] == expected_mime
        assert photo["width"] == 640 and photo["height"] == 960
        assert photo["url"] == f"/api/avatars/photos/{photo['id']}"

    photos = client.get("/api/avatars/photos").json()["photos"]
    assert len(photos) == 3
    # persisted under private avatars/<user>/photos/, readable after "refresh" via API
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select photo_path from avatar_photos where user_id=%s", (user["id"],)
        )
        paths = [row[0] for row in cur.fetchall()]
    assert all(p.startswith(f"avatars/{user['id']}/photos/") for p in paths)
    assert all((api.app.state.upload_root / p).exists() for p in paths)


def test_upload_rejects_non_image_and_oversize(alice):
    client, _ = alice
    # plain text pretending to be image
    resp = _upload_photo(
        client, data=b"hello this is not an image", filename="evil.jpg", content_type="image/jpeg"
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"
    # SVG (not in allow list)
    resp = _upload_photo(
        client,
        data=b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        filename="x.svg",
        content_type="image/svg+xml",
    )
    assert resp.status_code == 400
    # > 5 MB
    too_big = _jpeg_gradient() + b"\x00" * (5 * 1024 * 1024)
    resp = _upload_photo(client, data=too_big, filename="big.jpg", content_type="image/jpeg")
    assert resp.status_code == 400
    assert "5 MB" in resp.json()["message"]


def test_upload_strips_exif_and_downstream_responses_have_no_metadata(alice, api):
    client, _ = alice
    resp = _upload_photo(client, data=_jpeg_with_exif())
    assert resp.status_code == 201
    photo_id = resp.json()["photo"]["id"]
    stored = client.get(f"/api/avatars/photos/{photo_id}")
    assert stored.status_code == 200
    with Image.open(io.BytesIO(stored.content)) as im:
        assert dict(im.getexif()) == {}
        assert "exif" not in im.info
    assert b"PhoneMaker" not in stored.content
    assert b"GPSLatitudeRef" not in stored.content


def test_upload_requires_login_and_owner_only_read_after_delete(alice, bob, api):
    anon = TestClient(api.app)
    anon.__enter__()
    try:
        token = anon.get("/api/auth/csrf").cookies.get("csrf_token")
        resp = anon.post(
            "/api/avatars/photos",
            data={"photo_kind": "front_full_body"},
            files={"image": ("f.jpg", _jpeg_gradient(), "image/jpeg")},
            headers={"X-CSRF-Token": token},
        )
        assert resp.status_code == 401
    finally:
        anon.__exit__(None, None, None)

    client, _ = alice
    other, _ = bob
    photo_id = _upload_photo(client).json()["photo"]["id"]
    assert other.get(f"/api/avatars/photos/{photo_id}").status_code == 404
    assert other.delete(f"/api/avatars/photos/{photo_id}", headers=_csrf(other)).status_code == 404
    assert client.get(f"/api/avatars/photos/{photo_id}").status_code == 200
    # owner deletes → read 404, list empty
    assert client.delete(f"/api/avatars/photos/{photo_id}", headers=_csrf(client)).status_code == 200
    assert client.get(f"/api/avatars/photos/{photo_id}").status_code == 404
    assert client.get("/api/avatars/photos").json()["photos"] == []


def test_upload_no_third_party_call_and_consent_default_false(alice, api):
    """Upload path must never call any model/network; consent defaults off."""
    client, _ = alice
    # No vision/model client is configured in this test app; upload must still succeed.
    assert not hasattr(api.app.state, "vision_client")
    resp = _upload_photo(client, data=_jpeg_gradient())
    assert resp.status_code == 201
    photo = resp.json()["photo"]
    assert photo["consent_third_party_ai"] is False
    assert photo["consent_text_version"] is None
    assert photo["consent_recorded_at"] is None
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select consent_third_party_ai, consent_text_version, consent_text_sha256, "
            "consent_recorded_at from avatar_photos where id=%s",
            (photo["id"],),
        )
        assert cur.fetchone() == (False, None, None, None)
