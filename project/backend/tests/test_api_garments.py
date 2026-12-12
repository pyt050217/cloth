"""T2.3 衣物管理 API（真实 PostgreSQL 测试库 + 真实会话）。

覆盖项目负责人点名的每一项：
创建、非法品类/价格/保暖等级、列表隔离、详情、不存在 ID、跨用户读改删、
修改、删除、被引用衣物、待洗状态、未登录、CSRF、真实持久化。
"""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

import io
import uuid

from PIL import Image

from app.db.connect import connect
from app.db.photo_batches import create_batch, replace_regions

VALID = {
    "name": "蓝衬衫",
    "category": "top",
    "wash_status": "available",
}


def _png(size=(300, 220)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (40, 60, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


def _upload_batch(client: TestClient, kind: str = "single_garment", count: int = 1) -> dict:
    """经真实上传接口造批次；返回 batch 响应（含图片/区域 id）。"""
    files = [("images", (f"p{i}.png", _png(), "image/png")) for i in range(count)]
    resp = client.post(
        "/api/photos/batches",
        data={"kind": kind},
        files=files,
        headers=_csrf(client),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["batch"]


def _photo_ids(client: TestClient, batch: dict, kind: str = "single_garment") -> list[str]:
    """单件流程用原图 id；日常流程要先识别+裁剪，取区域 id。"""
    if kind == "single_garment":
        return [image["id"] for image in batch["images"]]

    from app.ai.vision.client import FakeVisionClient

    import json as _json

    content = _json.dumps(
        {
            "regions": [
                {
                    "image_index": 0,
                    "category": "top",
                    "crop": {"x": 20 + i * 30, "y": 20, "w": 200, "h": 200},
                }
                for i in range(len(batch["images"]))
            ]
        }
    )
    client.app.state.vision_client = FakeVisionClient(content=content)
    detected = client.post(
        f"/api/photos/batches/{batch['id']}/detect", headers=_csrf(client)
    )
    assert detected.status_code == 200, detected.text
    region_ids = [region["id"] for region in detected.json()["regions"]]
    cropped = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": region_ids},
        headers=_csrf(client),
    )
    assert cropped.status_code == 200, cropped.text
    return [crop["region_id"] for crop in cropped.json()["crops"]]


def _sign_in(app, username: str) -> tuple[TestClient, dict, str]:
    """独立 Cookie 罐的浏览器会话：注册并返回 (client, user, token)。"""
    client = TestClient(app)
    client.__enter__()
    token = client.get("/api/auth/csrf").cookies.get("csrf_token")
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "correct-horse-9"},
        headers={"X-CSRF-Token": token},
    )
    assert resp.status_code == 201, resp.text
    return client, resp.json()["user"], client.cookies.get("session_token")


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def _with_token(token: str) -> dict[str, str]:
    return {"Cookie": f"session_token={token}"}


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "alice")


@pytest.fixture()
def bob(api):
    return _sign_in(api.app, "bob")


def _location(client: TestClient, name: str = "home") -> str:
    """地点 API 属于 T5.1，本轮不实现；直接在库里为用户造一个当前地点。"""
    user_id = client.get("/api/auth/me").json()["user"]["id"]
    dsn = client.app.state.dsn
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, is_current) "
            "values (%s, %s, not exists ("
            "  select 1 from locations where user_id = %s and is_current"
            ")) returning id",
            (user_id, name, user_id),
        )
        location_id = str(cur.fetchone()[0])
        conn.commit()
    return location_id


def _create(client: TestClient, location_id: str, **overrides) -> dict:
    """建一件衣物：真实上传 → multipart 确认（P2 契约）。"""
    batch = _upload_batch(client, "single_garment", 1)
    photo_ids = _photo_ids(client, batch)
    payload = dict(VALID, location_id=location_id)
    payload.update(overrides)
    style_tags = payload.pop("style_tags", None)
    data = {key: str(value) for key, value in payload.items()}
    data["batch_id"] = batch["id"]
    files = [("photo_ids", (None, pid)) for pid in photo_ids]
    if style_tags is not None:
        data["style_tags"] = ",".join(style_tags)
    resp = client.post(
        "/api/garments", data=data, files=files, headers=_csrf(client)
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["garment"]


def _post_fields(client: TestClient, location_id: str, **fields):
    """发字段 + 一张真实照片：用于校验类用例。

    照片是必填（P2 契约），所以校验类用例也必须带一张，否则会先被
    422 photo_required 拦下、测不到字段规则。
    """
    payload = dict(VALID, location_id=location_id)
    payload.update(fields)
    data = {key: str(value) for key, value in payload.items() if value is not None}
    batch = _upload_batch(client, "single_garment", 1)
    data["batch_id"] = batch["id"]
    files = [("photo_ids", (None, batch["images"][0]["id"]))]
    return client.post(
        "/api/garments", data=data, files=files, headers=_csrf(client)
    )


def _db_rows(api) -> list[tuple]:
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select id, user_id, name, category, wash_status, price_cents, "
            "deleted_at from garments order by created_at, id"
        )
        return cur.fetchall()


# ---- 创建 ----


def test_create_garment_returns_it_and_persists_it(api, alice):
    client, user, _ = alice
    home = _location(client)

    body = _create(client, home, color="navy", price_cents=19900, warmth_level=3)

    assert body["name"] == "蓝衬衫"
    assert body["category"] == "top"
    assert body["wash_status"] == "available"
    assert body["color"] == "navy"
    assert body["price_cents"] == 19900
    assert body["warmth_level"] == 3
    assert body["location_id"] == home
    assert body["user_id"] == user["id"]

    rows = _db_rows(api)
    assert len(rows) == 1
    assert str(rows[0][1]) == user["id"]
    assert rows[0][5] == 19900
    assert rows[0][6] is None


@pytest.mark.parametrize("category", ["top", "bottom", "dress", "shoes"])
def test_all_four_categories_are_accepted(api, alice, category):
    client, _, _ = alice
    home = _location(client)
    assert _create(client, home, category=category)["category"] == category


def test_invalid_category_is_rejected(api, alice):
    client, _, _ = alice
    home = _location(client)

    resp = _post_fields(client, home, category="hat")

    assert resp.status_code == 400
    body = resp.json()
    assert body["error"] == "validation_error"
    assert "category" in body["details"]["invalid"]
    assert _db_rows(api) == []


@pytest.mark.parametrize("price", [-1, 1.5, True])
def test_invalid_price_is_rejected(api, alice, price):
    client, _, _ = alice
    home = _location(client)

    resp = _post_fields(client, home, price_cents=price)

    assert resp.status_code == 400
    assert "price_cents" in resp.json()["details"]["invalid"]
    assert _db_rows(api) == []


@pytest.mark.parametrize("warmth", [0, 6, 2.5, True])
def test_invalid_warmth_level_is_rejected(api, alice, warmth):
    client, _, _ = alice
    home = _location(client)

    resp = _post_fields(client, home, warmth_level=warmth)

    assert resp.status_code == 400
    assert "warmth_level" in resp.json()["details"]["invalid"]
    assert _db_rows(api) == []


def test_missing_required_fields_are_named(api, alice):
    client, _, _ = alice
    home = _location(client)

    batch = _upload_batch(client, "single_garment", 1)
    resp = client.post(
        "/api/garments",
        data={"location_id": home, "batch_id": batch["id"]},
        files=[("photo_ids", (None, batch["images"][0]["id"]))],
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    details = resp.json()["details"]
    assert set(details["missing"]) == {"name", "category", "wash_status"}


def test_creating_without_photos_is_422_photo_required(api, alice):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        data=dict(VALID, location_id=home, batch_id=str(uuid.uuid4())),
        headers=_csrf(client),
    )

    assert resp.status_code == 422
    assert resp.json()["error"] == "photo_required"
    assert _db_rows(api) == []


def test_unknown_field_is_rejected(api, alice):
    """例如照片：本期不提供，也不能被静默丢弃。"""
    client, _, _ = alice
    home = _location(client)

    resp = _post_fields(client, home, photo_path="/tmp/a.jpg")

    assert resp.status_code == 400
    assert "photo_path" in resp.json()["details"]["unknown"]


def test_another_users_location_is_not_usable(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    bobs_home = _location(bob_client)

    resp = _post_fields(
        alice_client, bobs_home
    )

    assert resp.status_code == 400
    assert _db_rows(api) == []


def test_unknown_location_is_rejected(api, alice):
    client, _, _ = alice
    resp = _post_fields(client, "00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 400
    assert _db_rows(api) == []


# ---- 列表 ----


def test_list_returns_only_the_current_users_garments(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    _create(alice_client, _location(alice_client), name="Alice 的衬衫")
    _create(bob_client, _location(bob_client), name="Bob 的外套", category="dress")

    names = [g["name"] for g in alice_client.get("/api/garments").json()["garments"]]

    assert names == ["Alice 的衬衫"]


def test_list_can_be_filtered_by_location(api, alice):
    client, _, _ = alice
    home = _location(client, "home")
    office = _location(client, "office")
    _create(client, home, name="在家")
    _create(client, office, name="在公司")

    at_home = client.get(f"/api/garments?location_id={home}").json()["garments"]
    everything = client.get("/api/garments").json()["garments"]

    assert [g["name"] for g in at_home] == ["在家"]
    assert len(everything) == 2


def test_list_is_empty_for_a_new_user(api, alice):
    client, _, _ = alice
    assert client.get("/api/garments").json() == {"garments": []}


# ---- 详情 ----


def test_detail_returns_the_garment(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))

    resp = client.get(f"/api/garments/{created['id']}")

    assert resp.status_code == 200
    assert resp.json()["garment"] == created


def test_detail_of_an_unknown_id_is_404(api, alice):
    client, _, _ = alice
    resp = client.get("/api/garments/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"


def test_detail_of_a_malformed_id_is_404_not_500(api, alice):
    client, _, _ = alice
    resp = client.get("/api/garments/not-a-uuid")
    assert resp.status_code == 404


# ---- 跨用户 ----


def test_another_users_garment_is_404_on_read(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    created = _create(alice_client, _location(alice_client))

    resp = bob_client.get(f"/api/garments/{created['id']}")

    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"


def test_another_users_garment_is_404_on_update(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    created = _create(alice_client, _location(alice_client))

    resp = bob_client.patch(
        f"/api/garments/{created['id']}",
        json={"name": "被改了"},
        headers=_csrf(bob_client),
    )

    assert resp.status_code == 404
    assert alice_client.get(f"/api/garments/{created['id']}").json()["garment"][
        "name"
    ] == "蓝衬衫"


def test_another_users_garment_is_404_on_delete(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    created = _create(alice_client, _location(alice_client))

    resp = bob_client.delete(
        f"/api/garments/{created['id']}", headers=_csrf(bob_client)
    )

    assert resp.status_code == 404
    assert alice_client.get(f"/api/garments/{created['id']}").status_code == 200


# ---- 修改 ----


def test_update_changes_the_fields_it_is_given(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client), color="navy", warmth_level=2)

    resp = client.patch(
        f"/api/garments/{created['id']}",
        json={"color": "grey", "warmth_level": 4},
        headers=_csrf(client),
    )

    assert resp.status_code == 200
    updated = resp.json()["garment"]
    assert updated["color"] == "grey"
    assert updated["warmth_level"] == 4
    assert updated["name"] == created["name"]

    rows = _db_rows(api)
    assert rows[0][2] == created["name"]


def test_update_validates_the_same_rules_as_create(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))

    resp = client.patch(
        f"/api/garments/{created['id']}",
        json={"category": "hat"},
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "category" in resp.json()["details"]["invalid"]


def test_update_can_mark_a_garment_as_needing_wash(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))
    assert created["wash_status"] == "available"
    assert created["wash_state_version"] == 0

    resp = client.patch(
        f"/api/garments/{created['id']}",
        json={"wash_status": "needs_wash"},
        headers=_csrf(client),
    )

    assert resp.status_code == 200
    body = resp.json()["garment"]
    assert body["wash_status"] == "needs_wash"
    assert body["wash_state_version"] == 1


def test_repeated_same_status_does_not_bump_the_version(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client), wash_status="needs_wash")
    assert created["wash_state_version"] == 0

    resp = client.patch(
        f"/api/garments/{created['id']}",
        json={"wash_status": "needs_wash"},
        headers=_csrf(client),
    )

    assert resp.json()["garment"]["wash_state_version"] == 0


def test_invalid_wash_status_is_rejected(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))

    resp = client.patch(
        f"/api/garments/{created['id']}",
        json={"wash_status": "dirty"},
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "wash_status" in resp.json()["details"]["invalid"]


def test_update_cannot_move_a_garment_to_another_users_location(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    created = _create(alice_client, _location(alice_client))
    bobs_home = _location(bob_client)

    resp = alice_client.patch(
        f"/api/garments/{created['id']}",
        json={"location_id": bobs_home},
        headers=_csrf(alice_client),
    )

    assert resp.status_code == 400


@pytest.mark.parametrize(
    "payload,field",
    [
        ({"name": "   "}, "name"),
        ({"category": None}, "category"),
        ({"wash_status": None}, "wash_status"),
        ({"location_id": ""}, "location_id"),
    ],
)
def test_update_cannot_blank_a_required_field(api, alice, payload, field):
    """部分更新也必须守住必填字段，不能把空值写进库（DB 的 CHECK 会 500）。"""
    client, _, _ = alice
    created = _create(client, _location(client))

    resp = client.patch(
        f"/api/garments/{created['id']}", json=payload, headers=_csrf(client)
    )

    assert resp.status_code == 400
    assert field in resp.json()["details"]["missing"]

    unchanged = client.get(f"/api/garments/{created['id']}").json()["garment"]
    assert unchanged == created


# ---- 删除 ----


def test_delete_removes_it_from_the_list_but_keeps_the_row(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))

    resp = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))

    assert resp.status_code == 204
    assert client.get("/api/garments").json() == {"garments": []}
    assert client.get(f"/api/garments/{created['id']}").status_code == 404

    rows = _db_rows(api)
    assert len(rows) == 1
    assert rows[0][6] is not None


def test_delete_is_404_the_second_time(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))
    assert (
        client.delete(f"/api/garments/{created['id']}", headers=_csrf(client)).status_code
        == 204
    )
    resp = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))
    assert resp.status_code == 404
    assert resp.json() == {
        "error": "not_found",
        "message": "衣物不存在",
    }


def test_repeated_delete_is_indistinguishable_from_an_unknown_id(api, alice):
    """重复 DELETE 与「从未存在过的 ID」必须完全一致，否则状态差异可用于探测。"""
    client, _, _ = alice
    created = _create(client, _location(client))
    client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))

    second = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))
    unknown = client.delete(
        "/api/garments/00000000-0000-0000-0000-000000000000", headers=_csrf(client)
    )

    assert second.status_code == unknown.status_code == 404
    assert second.json() == unknown.json()


def test_soft_deleted_garment_cannot_be_fetched_or_updated(api, alice):
    """软删除后，GET / PATCH / DELETE 三条路径都必须看不见它。"""
    client, _, _ = alice
    home = _location(client)
    created = _create(client, home, color="navy")
    assert client.delete(f"/api/garments/{created['id']}", headers=_csrf(client)).status_code == 204

    fetched = client.get(f"/api/garments/{created['id']}")
    patched = client.patch(
        f"/api/garments/{created['id']}",
        json={"name": "复活试试", "color": "red"},
        headers=_csrf(client),
    )

    assert fetched.status_code == 404
    assert patched.status_code == 404
    assert fetched.json() == patched.json()

    rows = _db_rows(api)
    assert len(rows) == 1
    assert rows[0][2] == "蓝衬衫"
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select color from garments where id = %s", (created["id"],))
        assert cur.fetchone()[0] == "navy"


def test_soft_deleted_garment_is_hidden_from_the_location_filter(api, alice):
    client, _, _ = alice
    home = _location(client)
    keep = _create(client, home, name="留着")
    gone = _create(client, home, name="删掉")
    client.delete(f"/api/garments/{gone['id']}", headers=_csrf(client))

    listed = client.get(f"/api/garments?location_id={home}").json()["garments"]

    assert [g["id"] for g in listed] == [keep["id"]]


def test_delete_of_a_referenced_garment_succeeds_and_keeps_the_reference(api, alice):
    """被计划引用时物理删除会撞 RESTRICT；接口用软删除，所以仍然 204。"""
    client, user, _ = alice
    home = _location(client)
    created = _create(client, home)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into outfit_plans (user_id, location_id, activity_tag) "
            "values (%s, %s, 'walk') returning id",
            (user["id"], home),
        )
        plan_id = cur.fetchone()[0]
        cur.execute(
            "insert into outfit_plan_items (user_id, plan_id, garment_id, position) "
            "values (%s, %s, %s, 0)",
            (user["id"], plan_id, created["id"]),
        )
        conn.commit()

        resp = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))
        assert resp.status_code == 204

        cur.execute(
            "select count(*) from outfit_plan_items where garment_id = %s",
            (created["id"],),
        )
        assert cur.fetchone()[0] == 1


# ---- 未登录 / CSRF ----


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/garments"),
        ("get", "/api/garments/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_reads_require_a_session(api, method, path):
    resp = getattr(api, method)(path)
    assert resp.status_code == 401
    assert resp.json()["error"] == "unauthorized"


def test_create_requires_a_session(api, alice):
    _, _, _ = alice
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select id from locations limit 1")
        row = cur.fetchone()
    home = str(row[0]) if row else "00000000-0000-0000-0000-000000000000"

    resp = api.post(
        "/api/garments",
        data=dict(VALID, location_id=home),
        headers={"X-CSRF-Token": "whatever"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_unauthenticated_write_without_csrf_is_403_before_401(api):
    """CSRF 在认证之前校验：不给 401/403 差异去探测登录态。"""
    resp = api.post("/api/garments", data=VALID)
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_write_with_a_wrong_csrf_header_is_rejected(api, alice):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        data=dict(VALID, location_id=home),
        headers={"X-CSRF-Token": "not-the-cookie-value"},
    )

    assert resp.status_code == 403
    assert _db_rows(api) == []


def test_updates_and_deletes_also_need_csrf(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))

    patch = client.patch(f"/api/garments/{created['id']}", json={"name": "x"})
    delete = client.delete(f"/api/garments/{created['id']}")

    assert patch.status_code == 403
    assert delete.status_code == 403
    assert _db_rows(api)[0][6] is None


# ---- 持久化 ----


def test_garment_survives_a_new_connection(api, alice):
    client, user, _ = alice
    created = _create(client, _location(client), price_cents=8888)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select name, category, wash_status, price_cents, user_id "
            "from garments where id = %s",
            (created["id"],),
        )
        name, category, status, price, owner = cur.fetchone()

    assert (name, category, status, price) == ("蓝衬衫", "top", "available", 8888)
    assert str(owner) == user["id"]


# ---- 正式衣物照片：创建、读取、删除（P2 / §7） ----


def _create_with_photos(client, location_id, batch, photo_ids, **fields):
    payload = dict(VALID, location_id=location_id)
    payload.update(fields)
    data = {key: str(value) for key, value in payload.items() if value is not None}
    data["batch_id"] = batch["id"]
    files = [("photo_ids", (None, pid)) for pid in photo_ids]
    return client.post("/api/garments", data=data, files=files, headers=_csrf(client))


def test_create_from_daily_photo_returns_crop_photos(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "daily_photo", 1)
    region_ids = _photo_ids(client, batch, "daily_photo")

    resp = _create_with_photos(client, home, batch, region_ids)

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(body["photos"]) == len(region_ids)
    for photo in body["photos"]:
        assert photo["source_type"] == "daily_photo_crop"
        assert photo["position"] >= 1
        assert photo["url"].startswith("/api/photos/garment/")


def test_created_photos_are_readable(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 1)
    created = _create_with_photos(
        client, home, batch, [batch["images"][0]["id"]]
    ).json()

    photo = created["photos"][0]
    resp = client.get(photo["url"])

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/")


def test_another_user_cannot_read_a_formal_photo(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    batch = _upload_batch(alice_client, "single_garment", 1)
    created = _create_with_photos(
        alice_client, _location(alice_client), batch, [batch["images"][0]["id"]]
    ).json()

    assert bob_client.get(created["photos"][0]["url"]).status_code == 404


def test_listing_photos_includes_them(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 2)
    created = _create_with_photos(
        client, home, batch, [image["id"] for image in batch["images"]]
    ).json()

    resp = client.get(f"/api/garments/{created['garment']['id']}/photos")

    assert resp.status_code == 200
    assert [p["position"] for p in resp.json()["photos"]] == [1, 2]


def test_a_historical_garment_returns_an_empty_photo_list(api, alice):
    """历史衣物（直接建、无照片行）读取照常，photos 为 []。"""
    client, _, _ = alice
    user_id = client.get("/api/auth/me").json()["user"]["id"]
    from app.db.garments import create_garment

    with connect(api.app.state.dsn) as conn:
        garment = create_garment(
            conn,
            user_id=user_id,
            name="历史",
            category="top",
            location_id=_location(client),
            wash_status="available",
        )
        conn.commit()

    resp = client.get(f"/api/garments/{garment.id}/photos")

    assert resp.status_code == 200
    assert resp.json() == {"photos": []}


def test_deleting_the_last_photo_is_422(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 1)
    created = _create_with_photos(
        client, home, batch, [batch["images"][0]["id"]]
    ).json()

    resp = client.delete(
        f"/api/garments/{created['garment']['id']}/photos/"
        f"{created['photos'][0]['id']}",
        headers=_csrf(client),
    )

    assert resp.status_code == 422
    assert resp.json()["error"] == "photo_required"


def test_deleting_one_of_two_photos_succeeds(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 2)
    created = _create_with_photos(
        client, home, batch, [image["id"] for image in batch["images"]]
    ).json()
    first = created["photos"][0]["id"]

    resp = client.delete(
        f"/api/garments/{created['garment']['id']}/photos/{first}",
        headers=_csrf(client),
    )

    assert resp.status_code == 204
    remaining = client.get(
        f"/api/garments/{created['garment']['id']}/photos"
    ).json()["photos"]
    assert len(remaining) == 1


def test_creating_twice_from_one_batch_is_rejected(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 1)
    photo_id = batch["images"][0]["id"]

    assert _create_with_photos(client, home, batch, [photo_id]).status_code == 201
    second = _create_with_photos(client, home, batch, [photo_id])

    assert second.status_code in (400, 404)
    rows = _db_rows(api)
    assert len(rows) == 1


def test_bad_photo_count_over_three_is_400(api, alice):
    client, _, _ = alice
    home = _location(client)
    batch = _upload_batch(client, "single_garment", 1)

    resp = _create_with_photos(
        client, home, batch, [batch["images"][0]["id"]] * 4
    )

    assert resp.status_code == 400


# ---- 批量确认（D23；日常照片多件）----


def test_batch_endpoint_creates_multiple_garments(api, alice):
    client, _user, _token = alice
    location_id = _location(client)
    batch = _upload_batch(client, "daily_photo", 1)
    region_ids = _photo_ids(client, batch, kind="daily_photo")
    # 一张日常照片检出多件：断言每条区域都能成为独立衣物。
    from app.db.photo_batches import replace_regions

    with connect(api.app.state.dsn) as conn:
        # _photo_ids 已用 FakeVisionClient 造了 1 个区域；补足到 3 个。
        replace_regions(
            conn,
            user_id=client.get("/api/auth/me").json()["user"]["id"],
            batch_id=batch["id"],
            regions=[
                {
                    "image_id": batch["images"][0]["id"],
                    "crop_x": 10 + i * 40,
                    "crop_y": 10,
                    "crop_w": 200,
                    "crop_h": 200,
                    "suggested_category": cat,
                }
                for i, cat in enumerate(["top", "bottom", "shoes"])
            ],
        )
        conn.commit()
        # 为新区域生成裁剪文件（真实裁剪路由需要 region_id）。
        from app.db.photo_batches import list_regions

        regions = list_regions(
            conn,
            user_id=client.get("/api/auth/me").json()["user"]["id"],
            batch_id=batch["id"],
        )
    ids = [region.id for region in regions]
    cropped = client.post(
        f"/api/photos/batches/{batch['id']}/crops",
        json={"region_ids": ids},
        headers=_csrf(client),
    )
    assert cropped.status_code == 200, cropped.text

    items = [
        {
            "fields": {
                "name": f"批量衣物{i}",
                "category": cat,
                "location_id": location_id,
                "wash_status": "available",
            },
            "photo_ids": [region_id],
        }
        for i, (cat, region_id) in enumerate(zip(["top", "bottom", "shoes"], ids))
    ]
    resp = client.post(
        "/api/garments/batch",
        json={"batch_id": batch["id"], "items": items},
        headers=_csrf(client),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(body["garments"]) == 3
    assert [g["garment"]["category"] for g in body["garments"]] == [
        "top",
        "bottom",
        "shoes",
    ]
    listed = client.get("/api/garments").json()["garments"]
    assert len(listed) == 3


def test_batch_endpoint_rejects_empty_items(api, alice):
    client, _user, _token = alice
    batch = _upload_batch(client, "single_garment", 1)
    resp = client.post(
        "/api/garments/batch",
        json={"batch_id": batch["id"], "items": []},
        headers=_csrf(client),
    )
    assert resp.status_code == 400


def test_batch_endpoint_requires_csrf(api, alice):
    client, _user, _token = alice
    batch = _upload_batch(client, "single_garment", 1)
    resp = client.post(
        "/api/garments/batch",
        json={"batch_id": batch["id"], "items": [{"fields": {}, "photo_ids": []}]},
    )
    assert resp.status_code == 403


# ---- 删除：照片与文件清理（第三轮）----


def _photo_paths(api, garment_id: str) -> list[str]:
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select photo_path from garment_photos where garment_id = %s "
            "order by position",
            (garment_id,),
        )
        return [row[0] for row in cur.fetchall()]


def _queue_paths(api) -> list[str]:
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select path from photo_file_deletions order by id")
        return [row[0] for row in cur.fetchall()]


def test_delete_soft_deletes_garment_and_removes_photo_rows_and_files(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))
    paths = _photo_paths(api, created["id"])
    assert paths and len(paths) == 1
    photo_file = client.app.state.photo_storage.resolve_inside(paths[0])
    assert photo_file.exists()

    resp = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))

    assert resp.status_code == 204
    assert client.get("/api/garments").json() == {"garments": []}
    # 照片行与文件都被清理；队列已排空（成功删除后不留追踪行）。
    assert _photo_paths(api, created["id"]) == []
    assert not photo_file.exists()
    assert _queue_paths(api) == []
    rows = _db_rows(api)
    assert len(rows) == 1 and rows[0][6] is not None


def test_delete_keeps_other_garments_and_their_photos(api, alice):
    client, _, _ = alice
    home = _location(client)
    keep = _create(client, home, name="留下")
    gone = _create(client, home, name="删掉")
    keep_paths = _photo_paths(api, keep["id"])

    client.delete(f"/api/garments/{gone['id']}", headers=_csrf(client))

    assert [g["id"] for g in client.get("/api/garments").json()["garments"]] == [keep["id"]]
    assert _photo_paths(api, keep["id"]) == keep_paths
    for path in keep_paths:
        assert client.app.state.photo_storage.resolve_inside(path).exists()


def test_delete_enqueues_photos_before_removing_them(api, alice, monkeypatch):
    """文件删除失败时，路径必须留在队列里等待重试，不能丢失。"""
    client, _, _ = alice
    created = _create(client, _location(client))
    paths = _photo_paths(api, created["id"])
    storage = client.app.state.photo_storage

    def _boom(_path):
        raise OSError("disk busy")

    # PhotoStorage 是 frozen dataclass，不能 setattr；用 object.__setattr__
    # 直接写实例字典里的同名属性，模拟「磁盘删除失败」。
    object.__setattr__(storage, "delete_formal", _boom)

    resp = client.delete(f"/api/garments/{created['id']}", headers=_csrf(client))

    assert resp.status_code == 204
    # 数据库侧已完成删除；文件仍在、路径仍在队列里。
    assert _photo_paths(api, created["id"]) == []
    assert storage.resolve_inside(paths[0]).exists()
    assert _queue_paths(api) == paths


def test_delete_of_someone_elses_garment_is_404_and_changes_nothing(api, alice, bob):
    owner_client, _, _ = alice
    created = _create(owner_client, _location(owner_client))
    paths = _photo_paths(api, created["id"])

    intruder, _, _ = bob
    resp = intruder.delete(f"/api/garments/{created['id']}", headers=_csrf(intruder))

    assert resp.status_code == 404
    # 所有者数据与文件完好无损。
    assert [g["id"] for g in owner_client.get("/api/garments").json()["garments"]] == [
        created["id"]
    ]
    assert _photo_paths(api, created["id"]) == paths
    assert owner_client.app.state.photo_storage.resolve_inside(paths[0]).exists()


def test_delete_requires_a_session(api, alice):
    client, _, _ = alice
    created = _create(client, _location(client))
    anonymous = TestClient(api.app)
    anonymous.__enter__()

    resp = anonymous.delete(f"/api/garments/{created['id']}")

    assert resp.status_code == 403  # CSRF 先于认证
    assert _photo_paths(api, created["id"]) != []


def test_delete_of_an_unknown_id_is_404(api, alice):
    client, _, _ = alice
    resp = client.delete(
        "/api/garments/00000000-0000-0000-0000-000000000000",
        headers=_csrf(client),
    )
    assert resp.status_code == 404
