"""T5.1 地点 API（真实 PostgreSQL 测试库 + 真实会话 + 真实 CSRF）。

覆盖计划 §5 冻结契约里的三条路由：
- `GET  /api/locations`
- `POST /api/locations`
- `PUT  /api/locations/{id}/current`

以及实施报告「测试」一节点名的每一项：正常增查、切换、未登录、CSRF、
非法请求、不存在 / 别人的地点、重复数据、坐标合法性、与生成接口衔接。
契约里没有的详情 / 改名 / 删除接口，本文件**不**假设其存在。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.ai.client import FakeClient
from app.db.connect import connect


def _sign_in(app, username: str) -> tuple[TestClient, dict]:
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


def _create(client: TestClient, **payload) -> dict:
    body = {"name": "家"}
    body.update(payload)
    resp = client.post("/api/locations", json=body, headers=_csrf(client))
    assert resp.status_code == 201, resp.text
    return resp.json()["location"]


def _list(client: TestClient) -> list[dict]:
    resp = client.get("/api/locations")
    assert resp.status_code == 200, resp.text
    return resp.json()["locations"]


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "alice")


@pytest.fixture()
def bob(api):
    return _sign_in(api.app, "bob")


# ---- 创建 ----


def test_creating_a_location_returns_the_contract_shape(alice):
    client, user = alice
    location = _create(client, name="  家  ", city=" 杭州 ", latitude=30.27, longitude=120.15)

    assert set(location) == {
        "id",
        "user_id",
        "name",
        "city",
        "latitude",
        "longitude",
        "is_current",
    }
    assert location["name"] == "家"
    assert location["city"] == "杭州"
    assert location["user_id"] == user["id"]
    # 首个地点自动成为当前地点（D16）。
    assert location["is_current"] is True


def test_a_created_location_is_persisted(alice):
    client, _ = alice
    created = _create(client, name="公司")

    listed = _list(client)
    assert [item["id"] for item in listed] == [created["id"]]
    assert listed[0]["name"] == "公司"


def test_empty_string_coordinates_are_stored_as_absent(alice):
    """前端清空输入框会发 `\"\"`；它应与「未填写」同义，而不是越界坐标。"""
    location = _create(alice[0], name="家", city="", latitude="", longitude="")
    assert location["latitude"] is None
    assert location["longitude"] is None
    assert location["city"] is None


def test_creating_a_location_without_coordinates_is_allowed(alice):
    location = _create(alice[0], name="未关联天气")
    assert location["latitude"] is None
    assert location["longitude"] is None
    assert location["city"] is None


def test_cardinal_boundary_coordinates_are_accepted(alice):
    location = _create(alice[0], name="极点", latitude=90, longitude=180)
    assert location["latitude"] == 90
    assert location["longitude"] == 180


def test_the_first_location_becomes_current(alice):
    """MVD D16：用户第一次建地点，它自动成为当前地点，响应如实反映库内状态。"""
    client, _ = alice
    location = _create(client, name="家")

    assert location["is_current"] is True
    assert _list(client)[0]["is_current"] is True


def test_a_later_location_does_not_override_current(alice):
    """第二个地点不夺走 current；响应同样如实反映。"""
    client, _ = alice
    first = _create(client, name="家")
    second = _create(client, name="公司")

    assert first["is_current"] is True
    assert second["is_current"] is False
    assert next(row for row in _list(client) if row["is_current"])["id"] == first["id"]


def test_a_new_location_does_not_override_a_manually_switched_current(alice):
    client, _ = alice
    _create(client, name="家")
    office = _create(client, name="公司")
    client.put(f"/api/locations/{office['id']}/current", headers=_csrf(client))

    third = _create(client, name="健身房")

    assert third["is_current"] is False
    assert next(row for row in _list(client) if row["is_current"])["id"] == office["id"]


def test_first_locations_are_independent_per_user(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob

    alices = _create(alice_client, name="A 的家")
    bobs = _create(bob_client, name="B 的家")

    assert alices["is_current"] is True
    assert bobs["is_current"] is True


# ---- 查询 ----


def test_list_is_empty_for_a_new_user(alice):
    assert _list(alice[0]) == []


def test_list_is_scoped_to_the_session_user(api, alice, bob):
    alice_client, alice_user = alice
    bob_client, bob_user = bob
    _create(alice_client, name="A 的家")
    _create(bob_client, name="B 的家")

    alice_rows = _list(alice_client)

    assert [row["name"] for row in alice_rows] == ["A 的家"]
    assert all(row["user_id"] == alice_user["id"] for row in alice_rows)


def test_list_puts_the_current_location_first(api, alice):
    client, _ = alice
    home = _create(client, name="家")
    office = _create(client, name="公司")

    resp = client.put(f"/api/locations/{office['id']}/current", headers=_csrf(client))
    assert resp.status_code == 200

    assert [row["name"] for row in _list(client)] == ["公司", "家"]
    assert home["id"] in {row["id"] for row in _list(client)}


def test_list_requires_a_session(api):
    resp = TestClient(api.app).get("/api/locations")
    assert resp.status_code == 401


# ---- 切换当前地点 ----


def test_switching_current_location_is_exclusive(alice):
    client, _ = alice
    home = _create(client, name="家")
    office = _create(client, name="公司")

    first = client.put(f"/api/locations/{home['id']}/current", headers=_csrf(client))
    assert first.status_code == 200
    assert first.json()["location"]["is_current"] is True

    second = client.put(f"/api/locations/{office['id']}/current", headers=_csrf(client))
    assert second.status_code == 200

    rows = _list(client)
    assert sum(1 for row in rows if row["is_current"]) == 1
    assert next(row for row in rows if row["is_current"])["id"] == office["id"]


def test_switching_to_another_users_location_is_404_and_changes_nothing(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    bobs = _create(bob_client, name="B 的家")
    mine = _create(alice_client, name="A 的家")
    alice_client.put(f"/api/locations/{mine['id']}/current", headers=_csrf(alice_client))

    resp = alice_client.put(
        f"/api/locations/{bobs['id']}/current", headers=_csrf(alice_client)
    )

    assert resp.status_code == 404
    assert resp.json() == {"error": "not_found", "message": "地点不存在"}
    # 自己的当前地点不受影响；B 的地点也没被改（B 的 current 仍是他自己的首个地点）。
    assert next(r for r in _list(alice_client) if r["is_current"])["id"] == mine["id"]
    assert next(r for r in _list(bob_client) if r["is_current"])["id"] == bobs["id"]


@pytest.mark.parametrize(
    "location_id",
    [
        "00000000-0000-0000-0000-000000000000",
        "not-a-uuid",
        "%20",
    ],
)
def test_switching_to_a_missing_or_malformed_id_is_the_same_404(alice, location_id):
    """格式不对的 ID 与不存在的 ID 返回同一个响应，不泄露存在性。"""
    client, _ = alice
    resp = client.put(
        f"/api/locations/{location_id}/current", headers=_csrf(client)
    )
    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"


# ---- 认证 / CSRF ----


def test_writes_without_a_session_are_csrf_rejected_first(api):
    """CSRF 在认证之前：未登录的写请求拿到 403 csrf_failed，而不是 401。

    这个顺序来自 `CsrfMiddleware`，不因新路由而改变。
    """
    resp = TestClient(api.app).post("/api/locations", json={"name": "家"})
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_authenticated_write_without_csrf_is_rejected(alice):
    client, _ = alice
    resp = client.post("/api/locations", json={"name": "家"})
    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_authenticated_switch_without_csrf_is_rejected(alice):
    client, _ = alice
    created = _create(client, name="家")
    resp = client.put(f"/api/locations/{created['id']}/current")
    assert resp.status_code == 403


def test_a_read_does_not_need_csrf(alice):
    """GET 不要求 CSRF（计划 §5.1）。"""
    client, _ = alice
    _create(client, name="家")
    resp = client.get("/api/locations", headers={"X-CSRF-Token": ""})
    assert resp.status_code == 200


# ---- 请求校验 ----


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"name": "   "}, {"name": None}])
def test_a_missing_or_blank_name_is_400_with_missing(alice, body):
    client, _ = alice
    resp = client.post("/api/locations", json=body, headers=_csrf(client))

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"
    assert resp.json()["details"]["missing"] == ["name"]


def test_a_non_json_body_is_400(alice):
    client, _ = alice
    resp = client.post(
        "/api/locations",
        content=b"not json",
        headers={**_csrf(client), "Content-Type": "application/json"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


def test_a_json_array_body_is_400(alice):
    client, _ = alice
    resp = client.post("/api/locations", json=["家"], headers=_csrf(client))
    assert resp.status_code == 400


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "家", "latitude": 30.27},
        {"name": "家", "longitude": 120.15},
        {"name": "家", "latitude": 91, "longitude": 120.15},
        {"name": "家", "latitude": 30.27, "longitude": 181},
        {"name": "家", "latitude": "30.27", "longitude": 120.15},
        {"name": "家", "latitude": True, "longitude": 120.15},
        {"name": "家", "city": 123},
        {"name": "家", "latitude": 10**400, "longitude": 120.15},
    ],
)
def test_illegal_fields_are_400_with_invalid(alice, payload):
    client, _ = alice
    resp = client.post("/api/locations", json=payload, headers=_csrf(client))

    assert resp.status_code == 400
    assert resp.json()["details"]["invalid"]


def test_half_a_coordinate_pair_is_rejected_before_the_database(alice):
    """存储层同样会拒绝；接口要在 400 阶段指出缺的是哪一侧。"""
    client, _ = alice
    resp = client.post(
        "/api/locations",
        json={"name": "家", "latitude": 30.27},
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert "longitude" in resp.json()["details"]["invalid"]
    assert _list(client) == []


@pytest.mark.parametrize("field", ["user_id", "is_current", "deleted_at", "id"])
def test_unknown_fields_are_rejected(alice, field):
    """不能靠请求体指定身份或当前标记。"""
    client, _ = alice
    resp = client.post(
        "/api/locations", json={"name": "家", field: "x"}, headers=_csrf(client)
    )

    assert resp.status_code == 400
    assert resp.json()["details"]["unknown"] == [field]


def test_a_client_cannot_pick_the_owner_via_the_body(api, alice, bob):
    alice_client, alice_user = alice
    _, bob_user = bob

    resp = alice_client.post(
        "/api/locations",
        json={"name": "伪装", "user_id": bob_user["id"]},
        headers=_csrf(alice_client),
    )
    assert resp.status_code == 400

    # 退一步：即使名字合法，建出来的也永远属于会话用户。
    created = _create(alice_client, name="合法")
    assert created["user_id"] == alice_user["id"]


# ---- 重复数据 ----


def test_duplicate_names_are_allowed_because_no_uniqueness_is_specified(alice):
    """文档没有规定地点名唯一；不擅自加产品规则。"""
    client, _ = alice
    first = _create(client, name="家")
    second = _create(client, name="家")

    assert first["id"] != second["id"]
    assert len(_list(client)) == 2


def test_duplicate_coordinates_are_allowed(alice):
    client, _ = alice
    first = _create(client, name="家", city="杭州", latitude=30.27, longitude=120.15)
    second = _create(client, name="公司", city="杭州", latitude=30.27, longitude=120.15)

    assert first["id"] != second["id"]


# ---- 隔离：DB 里没有越界写入 ----


def test_creating_always_writes_the_session_user(api, alice):
    client, user = alice
    _create(client, name="家")

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select distinct user_id from locations")
        assert [str(row[0]) for row in cur.fetchall()] == [user["id"]]


def test_another_users_location_does_not_leak_in_the_list(api, alice, bob):
    alice_client, _ = alice
    bob_client, _ = bob
    bobs = _create(bob_client, name="秘密地点")

    assert bobs["id"] not in json.dumps(_list(alice_client), ensure_ascii=False)


# ---- 与 AI 生成接口衔接 ----


def _garment(client: TestClient, location_id: str, *, name: str, category: str) -> str:
    """P2 契约：建衣必须带 1 张照片（multipart）。"""
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (120, 120)).save(buffer, format="PNG")
    uploaded = client.post(
        "/api/photos/batches",
        data={"kind": "single_garment"},
        files=[("images", ("p.png", buffer.getvalue(), "image/png"))],
        headers=_csrf(client),
    )
    assert uploaded.status_code == 201, uploaded.text
    batch = uploaded.json()["batch"]
    resp = client.post(
        "/api/garments",
        data={
            "name": name,
            "category": category,
            "location_id": location_id,
            "wash_status": "available",
            "batch_id": batch["id"],
        },
        files=[("photo_ids", (None, batch["images"][0]["id"]))],
        headers=_csrf(client),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["garment"]["id"]


def test_a_location_created_here_feeds_the_generate_endpoint(api, alice):
    """T5.1 的核心目的：用户能自己造出 `POST /api/outfits/generate` 要的 location_id。"""
    client, _ = alice
    location = _create(client, name="家", city="杭州", latitude=30.27, longitude=120.15)
    top = _garment(client, location["id"], name="衬衫", category="top")
    bottom = _garment(client, location["id"], name="裤子", category="bottom")
    shoes = _garment(client, location["id"], name="鞋", category="shoes")

    api.app.state.weather_provider = None
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [top, bottom, shoes],
                        "reason": "通勤得体",
                    }
                ]
            },
            ensure_ascii=False,
        )
    )

    resp = client.post(
        "/api/outfits/generate",
        json={"location_id": location["id"], "activity_tag": "通勤"},
        headers=_csrf(client),
    )

    assert resp.status_code == 200, resp.text
    assert len(resp.json()["looks"]) == 1
    assert resp.json()["weather"] is None


def test_generate_rejects_a_location_that_belongs_to_someone_else(api, alice, bob):
    """地点 API 产出的 ID 仍然受多用户隔离约束。"""
    alice_client, _ = alice
    bob_client, _ = bob
    bobs = _create(bob_client, name="B 的家")

    api.app.state.weather_provider = None
    api.app.state.ai_client = FakeClient(content='{"looks": []}')

    resp = alice_client.post(
        "/api/outfits/generate",
        json={"location_id": bobs["id"], "activity_tag": "通勤"},
        headers=_csrf(alice_client),
    )

    assert resp.status_code == 404


def test_switching_current_location_does_not_move_garments(api, alice):
    """切换当前地点只改地点，不搬运衣物，也不改衣物状态。"""
    client, _ = alice
    home = _create(client, name="家")
    office = _create(client, name="公司")
    garment_id = _garment(client, home["id"], name="衬衫", category="top")
    client.put(f"/api/locations/{home['id']}/current", headers=_csrf(client))

    resp = client.put(f"/api/locations/{office['id']}/current", headers=_csrf(client))
    assert resp.status_code == 200

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select location_id, wash_state_version from garments where id = %s",
            (garment_id,),
        )
        location_id, version = cur.fetchone()
    assert str(location_id) == home["id"]
    assert version == 0


# ---- 响应不泄漏 ----


def test_responses_do_not_leak_secrets(alice, api):
    client, _ = alice
    location = _create(client, name="家")
    text = client.get("/api/locations").text + json.dumps(location)

    for forbidden in ("session_token", "postgresql://", "password"):
        assert forbidden not in text


# ---- 架构：业务规则不在 api 层 ----


def test_the_router_does_not_reimplement_coordinate_checks():
    """坐标范围属于 core（并由 core 复用 db 的口径）；api 只拼错误响应。"""
    from pathlib import Path

    source = Path("src/app/api/locations.py").read_text(encoding="utf-8")
    for leaked in ("-90", "180", "LATITUDE_RANGE", "between"):
        assert leaked not in source, f"api 层不应出现坐标字面量/范围判断：{leaked}"


def test_core_locations_does_not_import_infrastructure():
    """分层：core 不得 import Web 框架、数据库或网络。"""
    from pathlib import Path

    source = Path("src/app/core/locations.py").read_text(encoding="utf-8")
    for forbidden in ("fastapi", "psycopg", "httpx", "urllib", "app.db", "app.api"):
        assert forbidden not in source, f"core 不应依赖 {forbidden}"
