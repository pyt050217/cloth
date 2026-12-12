"""每日计划与实际穿着 API（第三轮）。真实测试库 + 会话。

覆盖创建/查询/修改/删除计划、确认/撤销穿着、统计、每日 3 套上限、
每日衣物去重、未授权与跨用户访问。
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.db.connect import connect

DAY = "2026-12-12"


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


def _seed(client, *, prices=(None, None, None, None)):
    """直接建地点与若干衣物（照片不是本测试重点），返回 (location, [garment ids])."""
    user_id = client.get("/api/auth/me").json()["user"]["id"]
    dsn = client.app.state.dsn
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude, is_current) "
            "values (%s, '家', 31.2, 121.4, true) returning id",
            (user_id,),
        )
        location = str(cur.fetchone()[0])
        ids = []
        for i, price in enumerate(prices):
            cur.execute(
                "insert into garments "
                "(user_id, location_id, name, category, wash_status, price_cents) "
                "values (%s, %s, %s, 'top', 'available', %s) returning id",
                (user_id, location, f"衣物{i}", price),
            )
            ids.append(str(cur.fetchone()[0]))
        conn.commit()
    return location, ids


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "alice")


def _create_plan(client, location, garment_ids, *, day=DAY, activity="通勤"):
    return client.post(
        "/api/plans",
        json={
            "date": day,
            "location_id": location,
            "activity_tag": activity,
            "garment_ids": garment_ids,
        },
        headers=_csrf(client),
    )


# ---- 计划 ----


def test_a_plan_can_be_created_listed_edited_and_deleted(api, alice):
    client, _ = alice
    location, g = _seed(client)

    created = _create_plan(client, location, [g[0]])
    assert created.status_code == 201, created.text
    plan_id = created.json()["plan"]["id"]
    assert created.json()["plan"]["slot"] == 1

    listed = client.get(f"/api/plans?date={DAY}").json()["plans"]
    assert [p["id"] for p in listed] == [plan_id]

    edited = client.put(
        f"/api/plans/{plan_id}",
        json={"garment_ids": [g[1], g[2]], "reason": "换了"},
        headers=_csrf(client),
    )
    assert edited.status_code == 200
    assert {i["garment_id"] for i in edited.json()["plan"]["items"]} == {g[1], g[2]}

    deleted = client.delete(f"/api/plans/{plan_id}", headers=_csrf(client))
    assert deleted.status_code == 204
    assert client.get(f"/api/plans?date={DAY}").json()["plans"] == []


def test_at_most_three_plans_per_day(api, alice):
    client, _ = alice
    location, g = _seed(client)
    for _ in range(3):
        assert _create_plan(client, location, [g[0]]).status_code == 201

    fourth = _create_plan(client, location, [g[0]])

    assert fourth.status_code == 409
    assert fourth.json()["error"] == "daily_limit_reached"


def test_plans_are_per_day(api, alice):
    client, _ = alice
    location, g = _seed(client)
    _create_plan(client, location, [g[0]], day="2026-12-12")
    _create_plan(client, location, [g[0]], day="2026-12-13")

    assert len(client.get("/api/plans?date=2026-12-12").json()["plans"]) == 1
    assert len(client.get("/api/plans?date=2026-12-13").json()["plans"]) == 1


def test_plan_rejects_unknown_garment(api, alice):
    client, _ = alice
    location, _g = _seed(client)
    resp = _create_plan(client, location, ["00000000-0000-0000-0000-000000000000"])
    assert resp.status_code == 400


def test_plans_require_a_session(api, alice):
    client, _ = alice
    location, g = _seed(client)
    anonymous = TestClient(api.app)
    anonymous.__enter__()
    resp = anonymous.post(
        "/api/plans",
        json={"date": DAY, "location_id": location, "activity_tag": "x", "garment_ids": [g[0]]},
    )
    assert resp.status_code == 403  # CSRF 先于认证


# ---- 实际穿着 ----


def _confirm(client, garment_ids, *, day=DAY, key="k1"):
    return client.post(
        "/api/wears",
        json={"date": day, "garment_ids": garment_ids, "idempotency_key": key},
        headers=_csrf(client),
    )


def test_confirming_a_wear_is_separate_from_saving_a_plan(api, alice):
    client, _ = alice
    location, g = _seed(client, prices=(10000, None, None, None))
    _create_plan(client, location, [g[0]])

    # 只保存计划：还没有穿着记录，CPW 不可算。
    summary = client.get("/api/wears/summary").json()["items"]
    assert summary[0]["wear_days"] == 0
    assert summary[0]["cpw_status"] == "unavailable"

    resp = _confirm(client, [g[0]])
    assert resp.status_code == 201, resp.text
    summary = client.get("/api/wears/summary").json()["items"]
    first = next(i for i in summary if i["garment_id"] == g[0])
    assert first["wear_days"] == 1
    assert first["cpw"] == "100.00"
    assert first["last_worn"] == DAY


def test_same_garment_counts_once_per_day(api, alice):
    client, _ = alice
    location, g = _seed(client)
    _confirm(client, [g[0]], key="k1")
    _confirm(client, [g[0]], key="k2")

    summary = {i["garment_id"]: i for i in client.get("/api/wears/summary").json()["items"]}
    assert summary[g[0]]["wear_days"] == 1


def test_confirm_is_idempotent(api, alice):
    client, _ = alice
    _location, g = _seed(client)
    first = _confirm(client, [g[0]], key="same")
    second = _confirm(client, [g[0]], key="same")

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["wear_event"]["id"] == second.json()["wear_event"]["id"]


def test_fourth_confirmation_is_rejected(api, alice):
    client, _ = alice
    _location, g = _seed(client)
    for i in range(3):
        assert _confirm(client, [g[i]], key=f"k{i}").status_code == 201
    fourth = _confirm(client, [g[3]], key="k3")
    assert fourth.status_code == 409


def test_revoking_a_wear_recomputes_cpw(api, alice):
    client, _ = alice
    _location, g = _seed(client, prices=(10000, None, None, None))
    event = _confirm(client, [g[0]]).json()["wear_event"]

    revoked = client.delete(f"/api/wears/{event['id']}", headers=_csrf(client))
    assert revoked.status_code == 200
    summary = {i["garment_id"]: i for i in client.get("/api/wears/summary").json()["items"]}
    assert summary[g[0]]["wear_days"] == 0
    assert summary[g[0]]["cpw_status"] == "unavailable"


def test_cross_user_cannot_revoke(api, alice):
    owner, _ = alice
    _loc, g = _seed(owner)
    event = _confirm(owner, [g[0]]).json()["wear_event"]

    intruder, _ = _sign_in(api.app, "bob")
    resp = intruder.delete(f"/api/wears/{event['id']}", headers=_csrf(intruder))
    assert resp.status_code == 404


def test_summary_supports_sorting(api, alice):
    client, _ = alice
    _loc, g = _seed(client, prices=(10000, 20000, None, None))
    _confirm(client, [g[0]], key="k1")
    _confirm(client, [g[1]], key="k2")

    by_cpw = client.get("/api/wears/summary?sort=cpw").json()["items"]
    cpws = [i["cpw"] for i in by_cpw if i["cpw"] is not None]
    assert cpws == sorted(cpws)
    by_wear = client.get("/api/wears/summary?sort=wear").json()["items"]
    assert by_wear[0]["wear_days"] >= by_wear[-1]["wear_days"]
    assert "total_price_cents" in client.get("/api/wears/summary").json()


# ---- Phase 1（D28）：洗涤状态手动管理 ----


def test_patch_can_toggle_wash_status_both_ways(api, alice):
    client, _ = alice
    _loc, g = _seed(client)
    resp = client.patch(
        f"/api/garments/{g[0]}", json={"wash_status": "needs_wash"}, headers=_csrf(client)
    )
    assert resp.status_code == 200
    assert resp.json()["garment"]["wash_status"] == "needs_wash"
    assert resp.json()["garment"]["wash_state_version"] == 1

    back = client.patch(
        f"/api/garments/{g[0]}", json={"wash_status": "available"}, headers=_csrf(client)
    )
    assert back.json()["garment"]["wash_status"] == "available"
    assert back.json()["garment"]["wash_state_version"] == 2


def test_patch_rejects_a_stale_wash_version(api, alice):
    client, _ = alice
    _loc, g = _seed(client)
    client.patch(
        f"/api/garments/{g[0]}", json={"wash_status": "needs_wash"}, headers=_csrf(client)
    )

    stale = client.patch(
        f"/api/garments/{g[0]}",
        json={"wash_status": "available", "expected_wash_version": 0},
        headers=_csrf(client),
    )

    assert stale.status_code == 400
    assert "wash_state_version" in stale.json()["details"]["invalid"]
    # 最新选择未被覆盖。
    current = client.get(f"/api/garments/{g[0]}").json()["garment"]
    assert current["wash_status"] == "needs_wash"


def test_confirming_a_wear_does_not_change_wash_status(api, alice):
    client, _ = alice
    _loc, g = _seed(client)
    _confirm(client, [g[0]])

    garment = client.get(f"/api/garments/{g[0]}").json()["garment"]
    assert garment["wash_status"] == "available"
    assert garment["wash_state_version"] == 0


def test_revoking_a_wear_does_not_change_wash_status(api, alice):
    client, _ = alice
    _loc, g = _seed(client)
    # 用户先手动设为待洗。
    client.patch(
        f"/api/garments/{g[0]}", json={"wash_status": "needs_wash"}, headers=_csrf(client)
    )
    event = _confirm(client, [g[0]]).json()["wear_event"]

    client.delete(f"/api/wears/{event['id']}", headers=_csrf(client))

    garment = client.get(f"/api/garments/{g[0]}").json()["garment"]
    assert garment["wash_status"] == "needs_wash"
    assert garment["wash_state_version"] == 1


def test_patch_wash_of_someone_elses_garment_is_404(api, alice):
    owner, _ = alice
    _loc, g = _seed(owner)
    intruder, _ = _sign_in(api.app, "bob")

    resp = intruder.patch(
        f"/api/garments/{g[0]}", json={"wash_status": "needs_wash"}, headers=_csrf(intruder)
    )

    assert resp.status_code == 404
    assert owner.get(f"/api/garments/{g[0]}").json()["garment"]["wash_status"] == "available"
