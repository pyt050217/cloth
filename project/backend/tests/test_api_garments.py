"""T2.3 衣物管理 API（真实 PostgreSQL 测试库 + 真实会话）。

覆盖项目负责人点名的每一项：
创建、非法品类/价格/保暖等级、列表隔离、详情、不存在 ID、跨用户读改删、
修改、删除、被引用衣物、待洗状态、未登录、CSRF、真实持久化。
"""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.connect import connect

VALID = {
    "name": "蓝衬衫",
    "category": "top",
    "wash_status": "available",
}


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
    payload = dict(VALID, location_id=location_id)
    payload.update(overrides)
    resp = client.post("/api/garments", json=payload, headers=_csrf(client))
    assert resp.status_code == 201, resp.text
    return resp.json()["garment"]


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

    resp = client.post(
        "/api/garments",
        json=dict(VALID, category="hat", location_id=home),
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    body = resp.json()
    assert body["error"] == "validation_error"
    assert "category" in body["details"]["invalid"]
    assert _db_rows(api) == []


@pytest.mark.parametrize("price", [-1, 1.5, "100", True])
def test_invalid_price_is_rejected(api, alice, price):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        json=dict(VALID, location_id=home, price_cents=price),
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "price_cents" in resp.json()["details"]["invalid"]
    assert _db_rows(api) == []


@pytest.mark.parametrize("warmth", [0, 6, "3", 2.5, True])
def test_invalid_warmth_level_is_rejected(api, alice, warmth):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        json=dict(VALID, location_id=home, warmth_level=warmth),
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "warmth_level" in resp.json()["details"]["invalid"]
    assert _db_rows(api) == []


def test_missing_required_fields_are_named(api, alice):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments", json={"location_id": home}, headers=_csrf(client)
    )

    assert resp.status_code == 400
    details = resp.json()["details"]
    assert set(details["missing"]) == {"name", "category", "wash_status"}


def test_unknown_field_is_rejected(api, alice):
    """例如照片：本期不提供，也不能被静默丢弃。"""
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        json=dict(VALID, location_id=home, photo_path="/tmp/a.jpg"),
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "photo_path" in resp.json()["details"]["unknown"]


def test_another_users_location_is_not_usable(api, alice, bob):
    alice_client, _, _ = alice
    bob_client, _, _ = bob
    bobs_home = _location(bob_client)

    resp = alice_client.post(
        "/api/garments",
        json=dict(VALID, location_id=bobs_home),
        headers=_csrf(alice_client),
    )

    assert resp.status_code == 400
    assert _db_rows(api) == []


def test_unknown_location_is_rejected(api, alice):
    client, _, _ = alice
    resp = client.post(
        "/api/garments",
        json=dict(VALID, location_id="00000000-0000-0000-0000-000000000000"),
        headers=_csrf(client),
    )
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
        json=dict(VALID, location_id=home),
        headers={"X-CSRF-Token": "whatever"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_unauthenticated_write_without_csrf_is_403_before_401(api):
    """CSRF 在认证之前校验：不给 401/403 差异去探测登录态。"""
    resp = api.post("/api/garments", json=VALID)
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_write_with_a_wrong_csrf_header_is_rejected(api, alice):
    client, _, _ = alice
    home = _location(client)

    resp = client.post(
        "/api/garments",
        json=dict(VALID, location_id=home),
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
