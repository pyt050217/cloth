"""第七阶段：照片上传与识别 API（真实 PostgreSQL 测试库 + FakeVisionClient）。

覆盖 vision-test-plan.md 的相关用例：
上传成功/失败、单件/多图/多区域识别、空 regions、局部丢弃、warmth 置 null、
模型超时/401/429/5xx、持久化、跨用户隔离、跨重启恢复、清理队列入队追踪、
裁剪坐标不信任客户端、原图二进制读取。

**不访问真实网络**：模型一律用 FakeVisionClient 或注入 mock transport。
"""

from __future__ import annotations

import io
import json
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.vision.client import FakeVisionClient
from app.ai.vision.errors import InvalidVisionResponse, VisionUnavailable
from app.db.connect import connect


# ---- 基础工具 ----


def _png(size=(800, 600), color=(180, 40, 40)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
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


def _regions_payload(*regions, notes=None) -> str:
    return json.dumps({"regions": list(regions)}, ensure_ascii=False)


def _region(image_index=0, category="top", crop=None, **extra):
    payload = {
        "image_index": image_index,
        "category": category,
        "color": "藏青",
        "style_tags": ["针织"],
        "warmth_level": 3,
        "confidence": "high",
        "crop": crop or {"x": 10, "y": 10, "w": 300, "h": 300},
    }
    payload.update(extra)
    return payload


def _upload(client: TestClient, *, kind="daily_photo", images=None, files_key="images"):
    # 注意：不能用 `images or [...]`，空列表会被悄悄补成一张，掩盖 0 张的用例。
    images = [_png()] if images is None else images
    files = [
        (files_key, (f"p{i}.png", data, "image/png"))
        for i, data in enumerate(images)
    ]
    return client.post(
        "/api/photos/batches",
        data={"kind": kind},
        files=files,
        headers=_csrf(client),
    )


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "alice")


@pytest.fixture()
def bob(api):
    return _sign_in(api.app, "bob")


def _set_vision(api, **kwargs):
    api.app.state.vision_client = FakeVisionClient(**kwargs)


def _detect(client: TestClient, batch_id: str):
    return client.post(f"/api/photos/batches/{batch_id}/detect", headers=_csrf(client))


def _batch_row(dsn, batch_id):
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select status, kind from photo_batches where id = %s", (batch_id,)
        )
        return cur.fetchone()


# ---- 上传：正常 ----


def test_upload_creates_a_batch_with_normalised_images(api, alice):
    client, _ = alice

    resp = _upload(client, kind="daily_photo", images=[_png((800, 600))])

    assert resp.status_code == 201, resp.text
    body = resp.json()["batch"]
    assert body["kind"] == "daily_photo"
    assert len(body["images"]) == 1
    image = body["images"][0]
    assert image["width"] == 800 and image["height"] == 600
    assert image["url"] == f"/api/photos/{image['id']}"
    assert uuid.UUID(body["id"])


def test_upload_preserves_image_order(api, alice):
    client, _ = alice
    images = [_png((100 + i * 10, 100)) for i in range(3)]

    resp = _upload(client, images=images)

    assert resp.status_code == 201
    widths = [img["width"] for img in resp.json()["batch"]["images"]]
    assert widths == [100, 110, 120]


@pytest.mark.parametrize("count", [1, 2, 3])
def test_single_garment_accepts_one_to_three_images(api, alice, count):
    client, _ = alice

    resp = _upload(client, kind="single_garment", images=[_png() for _ in range(count)])

    assert resp.status_code == 201
    assert len(resp.json()["batch"]["images"]) == count


@pytest.mark.parametrize("count", [1, 8])
def test_daily_photo_accepts_up_to_eight_images(api, alice, count):
    client, _ = alice

    resp = _upload(client, kind="daily_photo", images=[_png() for _ in range(count)])

    assert resp.status_code == 201
    assert len(resp.json()["batch"]["images"]) == count


# ---- 上传：拒绝 ----


@pytest.mark.parametrize(
    "kind,count",
    [("single_garment", 0), ("single_garment", 4), ("daily_photo", 0), ("daily_photo", 9)],
)
def test_bad_image_counts_are_rejected(api, alice, kind, count):
    client, _ = alice

    resp = _upload(client, kind=kind, images=[_png() for _ in range(count)])

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


def test_an_unknown_kind_is_rejected(api, alice):
    client, _ = alice

    resp = _upload(client, kind="portrait")

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


def test_non_image_content_is_rejected_and_nothing_is_written(api, alice):
    client, _ = alice
    files = [("images", ("evil.png", b"not an image", "image/png"))]

    resp = client.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=files,
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches")
        assert cur.fetchone()[0] == 0


def test_a_total_size_over_twenty_megabytes_returns_413(api, alice):
    client, _ = alice
    # 4 MB × 6 = 24 MB；每张都在 5 MB 以内，但合计超限。
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (4 * 1024 * 1024)
    files = [("images", (f"p{i}.png", big, "image/png")) for i in range(6)]

    resp = client.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=files,
        headers=_csrf(client),
    )

    assert resp.status_code == 413
    assert resp.json()["error"] == "payload_too_large"


def test_upload_requires_authentication(api, alice):
    client, _ = alice
    anonymous = TestClient(api.app)

    resp = anonymous.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=[("images", ("p.png", _png(), "image/png"))],
    )

    assert resp.status_code == 403  # CSRF 在认证之前


def test_upload_requires_csrf(api, alice):
    client, _ = alice

    resp = client.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=[("images", ("p.png", _png(), "image/png"))],
    )

    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_a_client_supplied_user_id_is_ignored(api, alice):
    client, user = alice
    victim = str(uuid.uuid4())

    resp = client.post(
        "/api/photos/batches",
        data={"kind": "daily_photo", "user_id": victim},
        files=[("images", ("p.png", _png(), "image/png"))],
        headers=_csrf(client),
    )

    assert resp.status_code == 201
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select user_id from photo_batches where id = %s",
            (resp.json()["batch"]["id"],),
        )
        assert str(cur.fetchone()[0]) == user["id"]


# ---- 识别：正常 ----


def test_detect_persists_regions_and_returns_them(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(), _region(crop={"x": 400, "y": 40, "w": 300, "h": 300})))

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["regions"]) == 2
    assert body["regions"][0]["suggested"]["category"] == "top"
    assert body["regions"][0]["suggested"]["warmth_level"] == 3
    assert _batch_row(api.app.state.dsn, batch["id"])[0] == "detected"


def test_detect_uses_the_server_image_size_not_client_coordinates(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    # 模型给的框越界；服务端按自己保存的 800×600 拒绝该区域。
    _set_vision(api, content=_regions_payload(_region(crop={"x": 700, "y": 0, "w": 300, "h": 200})))

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200
    assert resp.json()["regions"] == []
    assert resp.json()["notes"], "被丢弃的区域必须有说明"


def test_client_cannot_post_crop_coordinates(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    fake = FakeVisionClient(content=_regions_payload(_region()))
    api.app.state.vision_client = fake

    resp = client.post(
        f"/api/photos/batches/{batch['id']}/detect",
        json={"regions": [{"crop": {"x": 0, "y": 0, "w": 9, "h": 9}}]},
        headers=_csrf(client),
    )

    # detect 不接受请求体；带不带都返回模型 + 服务端校验出来的坐标。
    assert resp.status_code == 200
    assert resp.json()["regions"][0]["crop"] == {"x": 10, "y": 10, "w": 300, "h": 300}
    assert fake.calls == 1


def test_an_empty_region_list_is_a_200_with_a_note(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload())

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200
    assert resp.json()["regions"] == []
    assert resp.json()["notes"]


def test_partially_invalid_regions_keep_the_valid_ones(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(
        api,
        content=_regions_payload(
            _region(category="hat"),
            _region(crop={"x": 400, "y": 100, "w": 200, "h": 200}),
        ),
    )

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200
    assert len(resp.json()["regions"]) == 1
    assert "品类" in "".join(resp.json()["notes"])


def test_an_invalid_warmth_level_is_null_but_the_region_survives(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(warmth_level=9)))

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200
    assert len(resp.json()["regions"]) == 1
    assert resp.json()["regions"][0]["suggested"]["warmth_level"] is None


# ---- 识别：模型失败 ----


def test_invalid_top_level_output_is_502(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content="not json")

    resp = _detect(client, batch["id"])

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"


@pytest.mark.parametrize(
    "exc",
    [
        VisionUnavailable("timeout"),
        VisionUnavailable("HTTP 401"),
        VisionUnavailable("HTTP 429"),
        VisionUnavailable("HTTP 503"),
    ],
)
def test_model_unavailable_is_503_and_keeps_the_batch(api, alice, exc):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, raise_unavailable=exc)

    resp = _detect(client, batch["id"])

    assert resp.status_code == 503
    assert resp.json()["error"] == "model_unavailable"
    # 原图与批次仍在，用户可重试。
    assert _batch_row(api.app.state.dsn, batch["id"])[0] == "uploaded"


def test_a_502_does_not_leak_internal_details(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content="{bad")

    resp = _detect(client, batch["id"])
    text = resp.text

    for forbidden in ("Traceback", "psycopg", "postgresql://", "sk-", "staging/"):
        assert forbidden not in text


# ---- 跨用户与生命周期 ----


def test_another_user_cannot_detect_or_read_the_batch(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    batch = _upload(alice_client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))

    assert _detect(bob_client, batch["id"]).status_code == 404
    assert bob_client.get(f"/api/photos/batches/{batch['id']}").status_code == 404


def test_get_batch_restores_the_draft_after_detect(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))

    assert _detect(client, batch["id"]).status_code == 200
    resp = client.get(f"/api/photos/batches/{batch['id']}")

    assert resp.status_code == 200
    body = resp.json()
    assert body["batch_id"] == batch["id"]
    assert len(body["regions"]) == 1
    assert body["regions"][0]["suggested"]["category"] == "top"


def test_get_batch_after_detect_does_not_call_the_model_again(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    fake = FakeVisionClient(content=_regions_payload(_region()))
    api.app.state.vision_client = fake
    assert _detect(client, batch["id"]).status_code == 200
    assert fake.calls == 1

    client.get(f"/api/photos/batches/{batch['id']}")

    assert fake.calls == 1, "读取草稿不得再次调用模型"


def test_an_expired_batch_is_404(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batches set expires_at = now() - interval '1 hour' "
            "where id = %s",
            (batch["id"],),
        )
        conn.commit()

    assert client.get(f"/api/photos/batches/{batch['id']}").status_code == 404
    assert _detect(client, batch["id"]).status_code == 404


def test_a_malformed_batch_id_is_404(api, alice):
    client, _ = alice

    assert client.get("/api/photos/batches/not-a-uuid").status_code == 404


def test_detect_after_consume_is_a_state_error(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = 'consumed' where id = %s",
            (batch["id"],),
        )
        conn.commit()
    _set_vision(api, content=_regions_payload(_region()))

    resp = _detect(client, batch["id"])

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


# ---- 原图二进制 ----


def test_a_photo_can_be_read_back_by_its_owner(api, alice):
    client, _ = alice
    image = _upload(client, images=[_png()]).json()["batch"]["images"][0]

    resp = client.get(image["url"])

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/")
    assert resp.headers["content-disposition"].startswith("inline")
    assert len(resp.content) > 0


def test_another_user_cannot_read_the_photo(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    image = _upload(alice_client, images=[_png()]).json()["batch"]["images"][0]

    # 契约 §8A：他人读到的是 404（与不存在同响应），不是 401。
    assert bob_client.get(image["url"]).status_code == 404


def test_a_photo_of_an_expired_batch_is_404(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batches set expires_at = now() - interval '1 hour' "
            "where id = %s",
            (batch["id"],),
        )
        conn.commit()

    assert client.get(batch["images"][0]["url"]).status_code == 404


def test_a_missing_photo_file_is_404_not_500(api, alice):
    client, _ = alice
    image = _upload(client, images=[_png()]).json()["batch"]["images"][0]
    # 模拟文件被判为「已清理但行还在」的竞态。
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batch_images set original_path = 'staging/missing.jpg' "
            "where id = %s",
            (image["id"],),
        )
        conn.commit()

    resp = client.get(image["url"])

    assert resp.status_code == 404


# ---- 裁剪 ----


def test_crops_are_generated_with_server_saved_coordinates(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(crop={"x": 50, "y": 40, "w": 300, "h": 200})))

    detected = _detect(client, batch["id"]).json()
    region_id = detected["regions"][0]["id"]

    resp = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    )

    assert resp.status_code == 200, resp.text
    crops = resp.json()["crops"]
    assert len(crops) == 1
    assert crops[0]["region_id"] == region_id
    assert crops[0]["width"] == 300
    assert crops[0]["height"] == 200


def test_crops_ignore_client_supplied_coordinates(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(crop={"x": 50, "y": 40, "w": 300, "h": 200})))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    resp = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={
            "region_ids": [region_id],
            "crop": {"x": 0, "y": 0, "w": 900, "h": 900},
        },
        headers=_csrf(client),
    )

    assert resp.status_code == 200
    assert resp.json()["crops"][0]["width"] == 300


def test_crops_require_known_regions(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]

    resp = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [str(uuid.uuid4())]},
        headers=_csrf(client),
    )

    # 契约 §5：区域不存在或不属于该批次 → 404。
    assert resp.status_code == 404


def test_crops_are_isolated_between_users(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    batch = _upload(alice_client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    region_id = _detect(alice_client, batch["id"]).json()["regions"][0]["id"]

    resp = bob_client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(bob_client),
    )

    assert resp.status_code == 404


# ---- 持久化与清理追踪 ----


def test_original_files_are_tracked_and_never_under_the_garments_prefix(api, alice):
    client, _ = alice
    _upload(client, images=[_png(), _png()])

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select original_path from photo_batch_images")
        paths = [row[0] for row in cur.fetchall()]

    assert len(paths) == 2
    assert all(path.startswith("staging/") for path in paths)


def test_upload_writes_files_under_upload_root(api, alice, tmp_path):
    client, _ = alice
    upload_root = api.app.state.upload_root
    _upload(client, images=[_png()])

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select original_path from photo_batch_images")
        relative = cur.fetchone()[0]

    assert (upload_root / relative).exists()


def test_detected_regions_are_queryable_with_suggestions_after_restart(api, alice):
    """模拟重启：重新查询数据库，建议属性仍完整（D22）。"""
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(color="酒红", warmth_level=4)))
    _detect(client, batch["id"])

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select suggested_category, suggested_color, suggested_warmth_level, "
            "suggested_style_tags from photo_regions where batch_id = %s",
            (batch["id"],),
        )
        row = cur.fetchone()

    assert row == ("top", "酒红", 4, ["针织"])


def test_no_garment_rows_are_created_by_upload_or_detect(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    _detect(client, batch["id"])

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from garments")
        assert cur.fetchone()[0] == 0


# ---- 兼容与边界 ----


def test_reading_a_photo_without_login_is_401(api, alice):
    client, _ = alice
    image = _upload(client, images=[_png()]).json()["batch"]["images"][0]
    anonymous = TestClient(api.app)

    assert anonymous.get(image["url"]).status_code == 401


def test_an_upload_does_not_break_existing_garment_routes(api, alice):
    client, _ = alice
    _upload(client, images=[_png()])

    assert client.get("/api/garments").status_code == 200


def test_a_relative_upload_root_comes_from_settings(api, alice):
    """UPLOAD_ROOT 位置由 settings 决定；API 不得自己拼一个目录。"""
    from app.settings import load_upload_root

    assert api.app.state.upload_root == load_upload_root()


def test_detect_does_not_hold_a_transaction_lock_across_the_model_call(api, alice):
    """模型调用期间不得占着批次行锁：另一个连接必须能读到批次。"""
    client, _ = alice

    class SlowVision:
        calls = 0

        def detect(self, request):
            from app.ai.vision.schemas import VisionResponse

            self.calls += 1
            # 模型「正在跑」时，用另一个连接读同一批次：不应被锁住。
            with connect(api.app.state.dsn) as other, other.cursor() as cur:
                cur.execute("set local statement_timeout = '2s'")
                cur.execute(
                    "select status from photo_batches where id = %s",
                    (batch_id,),
                )
                assert cur.fetchone() is not None
            return VisionResponse(content=_regions_payload(), model="slow")

    batch_id = None

    batch = _upload(client, images=[_png()]).json()["batch"]
    batch_id = batch["id"]
    api.app.state.vision_client = SlowVision()

    resp = _detect(client, batch_id)

    assert resp.status_code == 200


# ---- 路径穿越与符号链接逃逸（HTTP 层，不只测存储类） ----


def test_stored_path_is_relative_and_uuid_based(api, alice):
    client, user = alice
    _upload(client, images=[_png()])

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select original_path from photo_batch_images")
        path = cur.fetchone()[0]

    assert path.startswith(f"staging/{user['id']}/")
    assert ".." not in path
    assert path.endswith(".png")


def test_a_traversal_path_in_the_database_is_refused_not_served(api, alice, tmp_path):
    """即使有人把库里路径改成越界值，读取也必须 404，而不是读出 root 外的文件。"""
    client, _ = alice
    image = _upload(client, images=[_png()]).json()["batch"]["images"][0]

    secret = tmp_path.parent / "outside_secret.jpg"
    secret.write_bytes(b"SECRET-CONTENT")

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batch_images set original_path = %s where id = %s",
            ("../../outside_secret.jpg", image["id"]),
        )
        conn.commit()

    resp = client.get(image["url"])

    assert resp.status_code == 404
    assert b"SECRET" not in resp.content


def test_a_symlink_pointing_outside_the_root_is_refused(api, alice, tmp_path):
    client, _ = alice
    image = _upload(client, images=[_png()]).json()["batch"]["images"][0]

    outside = tmp_path.parent / "outside_target.jpg"
    outside.write_bytes(b"SECRET-CONTENT")
    link = api.app.state.upload_root / "staging" / "escape.jpg"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update photo_batch_images set original_path = %s where id = %s",
            ("staging/escape.jpg", image["id"]),
        )
        conn.commit()

    resp = client.get(image["url"])

    assert resp.status_code == 404
    assert b"SECRET" not in resp.content


# ---- 审查修复的回归用例 ----


def test_a_pixel_bomb_upload_is_400_not_500(api, alice):
    """声明 20000×20000 的 66 字节 PNG 不能把上传打成 500。"""
    import struct
    import zlib

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    bomb = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" * 8))
        + chunk(b"IEND", b"")
    )
    client, _ = alice

    resp = client.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=[("images", ("bomb.png", bomb, "image/png"))],
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


def test_detect_reports_the_new_status(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    assert batch["status"] == "uploaded"
    _set_vision(api, content=_regions_payload(_region()))

    resp = _detect(client, batch["id"])

    assert resp.status_code == 200
    assert resp.json()["status"] == "detected"


def test_crops_response_does_not_leak_internal_paths(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    body = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    ).json()

    assert "path" not in body["crops"][0]
    assert "staging/" not in json.dumps(body)


def test_re_cropping_queues_the_previous_file_for_cleanup(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    first = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    )
    assert second.status_code == 200

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select reason, count(*) from photo_file_deletions group by reason")
        rows = dict(cur.fetchall())
    assert rows.get("orphan") == 1, "被覆盖的旧裁剪图必须入队，否则永远清不掉"


def test_too_many_region_ids_are_rejected(api, alice, monkeypatch):
    import app.api.photos as photos

    monkeypatch.setattr(photos, "MAX_CROPS_PER_REQUEST", 2)
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]

    resp = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [str(uuid.uuid4()) for _ in range(3)]},
        headers=_csrf(client),
    )

    assert resp.status_code == 400


def test_a_batch_that_expires_during_detection_is_not_written(api, alice):
    """模型调用期间批次过期：不得把区域写进已过期的批次。"""
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]

    class ExpiringVision:
        def detect(self, request):
            from app.ai.vision.schemas import VisionResponse

            with connect(api.app.state.dsn) as other, other.cursor() as cur:
                cur.execute(
                    "update photo_batches set expires_at = now() - interval '1 minute' "
                    "where id = %s",
                    (batch["id"],),
                )
                other.commit()
            return VisionResponse(content=_regions_payload(_region()), model="x")

    api.app.state.vision_client = ExpiringVision()

    resp = _detect(client, batch["id"])

    assert resp.status_code == 404
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from photo_regions where batch_id = %s", (batch["id"],))
        assert cur.fetchone()[0] == 0


def test_upload_without_a_session_but_with_csrf_is_401(api, alice):
    """契约 §2：未登录 → 401（CSRF 已经通过，不属于 403 场景）。"""
    anonymous = TestClient(api.app)
    anonymous.__enter__()
    token = anonymous.get("/api/auth/csrf").cookies.get("csrf_token")

    resp = anonymous.post(
        "/api/photos/batches",
        data={"kind": "daily_photo"},
        files=[("images", ("p.png", _png(), "image/png"))],
        headers={"X-CSRF-Token": token},
    )

    assert resp.status_code == 401


def test_a_slow_model_does_not_block_other_requests(api, alice):
    """detect 在工作线程里调模型：慢模型期间健康检查仍能立即返回。"""
    import threading
    import time

    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    released = threading.Event()
    started = threading.Event()

    class BlockingVision:
        def detect(self, request):
            from app.ai.vision.schemas import VisionResponse

            started.set()
            released.wait(timeout=10)
            return VisionResponse(content=_regions_payload(), model="x")

    api.app.state.vision_client = BlockingVision()

    def run_detect():
        _detect(client, batch["id"])

    thread = threading.Thread(target=run_detect)
    thread.start()
    try:
        assert started.wait(timeout=5), "模型没有被调用"
        begin = time.monotonic()
        health = TestClient(api.app).get("/api/health")
        elapsed = time.monotonic() - begin
        assert health.status_code == 200
        assert elapsed < 1.0, f"健康检查被阻塞了 {elapsed:.2f}s"
    finally:
        released.set()
        thread.join(timeout=10)


# ---- 裁剪图 URL 必须真的可读 ----


def test_the_crop_url_in_the_response_is_actually_readable(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(crop={"x": 50, "y": 40, "w": 300, "h": 200})))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    made = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    ).json()["crops"][0]

    resp = client.get(made["url"])

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/")
    assert resp.headers["content-disposition"].startswith("inline")
    with Image.open(io.BytesIO(resp.content)) as decoded:
        assert decoded.size == (300, 200)


def test_the_region_crop_url_after_detect_is_readable(api, alice):
    """detect 响应里的 crop_url 在裁剪后也要能直接读。"""
    client, _ = alice
    batch = _upload(client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region(crop={"x": 60, "y": 50, "w": 200, "h": 260})))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(client),
    )

    region = client.get(f"/api/photos/batches/{batch['id']}").json()["regions"][0]
    assert region["crop_url"] == f"/api/photos/crops/{region_id}"
    resp = client.get(region["crop_url"])
    assert resp.status_code == 200
    with Image.open(io.BytesIO(resp.content)) as decoded:
        assert decoded.size == (200, 260)


def test_another_user_cannot_read_a_crop(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    batch = _upload(alice_client, images=[_png((800, 600))]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    region_id = _detect(alice_client, batch["id"]).json()["regions"][0]["id"]
    alice_client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": [region_id]},
        headers=_csrf(alice_client),
    )

    assert bob_client.get(f"/api/photos/crops/{region_id}").status_code == 404


def test_a_crop_url_for_an_uncropped_region_is_404(api, alice):
    client, _ = alice
    batch = _upload(client, images=[_png()]).json()["batch"]
    _set_vision(api, content=_regions_payload(_region()))
    region_id = _detect(client, batch["id"]).json()["regions"][0]["id"]

    assert client.get(f"/api/photos/crops/{region_id}").status_code == 404


# ---- 规范化后的合计大小 ----


def _noisy_png(side: int) -> bytes:
    """随机噪声的 PNG：几乎压不动，用来制造「原始小、重编码后大」的差异。"""
    import os

    buffer = io.BytesIO()
    Image.frombytes("RGB", (side, side), os.urandom(side * side * 3)).save(
        buffer, format="PNG"
    )
    return buffer.getvalue()


def test_normalised_bytes_exactly_at_twenty_megabytes_are_accepted(api, alice):
    """5 张 × 4 MB 的规范化结果正好 20 MB：必须接受（边界含等于）。"""
    import app.api.photos as photos
    from app.storage.images import NormalizedImage

    client, _ = alice
    payload = b"\x00" * (4 * 1024 * 1024)

    real_normalize = photos.normalize_image

    def fake_normalize(data, **_kwargs):
        return NormalizedImage(
            data=payload, mime_type="image/png", extension="png", width=800, height=600
        )

    photos.normalize_image = fake_normalize
    try:
        resp = _upload(client, images=[_png() for _ in range(5)])
    finally:
        photos.normalize_image = real_normalize

    assert resp.status_code == 201
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from photo_batch_images")
        assert cur.fetchone()[0] == 5


def test_normalised_bytes_over_twenty_megabytes_are_rejected_and_cleaned_up(api, alice):
    """6 张 × 4 MB = 24 MB 的规范化结果：拒绝，且不留批次、行或文件。"""
    import app.api.photos as photos
    from app.storage.images import NormalizedImage

    client, _ = alice
    payload = b"\x00" * (4 * 1024 * 1024)
    real_normalize = photos.normalize_image

    def fake_normalize(data, **_kwargs):
        return NormalizedImage(
            data=payload, mime_type="image/png", extension="png", width=800, height=600
        )

    photos.normalize_image = fake_normalize
    try:
        resp = _upload(client, images=[_png() for _ in range(6)])
    finally:
        photos.normalize_image = real_normalize

    assert resp.status_code == 413
    assert resp.json()["error"] == "payload_too_large"
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches")
        assert cur.fetchone()[0] == 0
        cur.execute("select count(*) from photo_batch_images")
        assert cur.fetchone()[0] == 0
    # 未落盘任何文件
    root = api.app.state.upload_root
    assert not any(p.is_file() for p in root.rglob("*"))


def test_a_reencode_that_blows_past_twenty_megabytes_is_caught_at_upload(api, alice):
    """原始字节合计不大，但服务端重编码后超 20 MB：上传阶段就拒绝。"""
    import app.api.photos as photos
    from app.storage.images import NormalizedImage

    client, _ = alice
    real_normalize = photos.normalize_image

    def inflating(data, **_kwargs):
        return NormalizedImage(
            data=b"\x00" * (18 * 1024 * 1024),
            mime_type="image/png",
            extension="png",
            width=800,
            height=600,
        )

    photos.normalize_image = inflating
    try:
        resp = _upload(client, images=[_png(), _png()])
    finally:
        photos.normalize_image = real_normalize

    assert resp.status_code == 413
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches")
        assert cur.fetchone()[0] == 0
