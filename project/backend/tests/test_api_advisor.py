"""购衣推荐 API（D29）。真实测试库 + Fake 模型，不依赖网络。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.ai.client import FakeClient, InvalidResponse, ModelUnavailable
from app.db.connect import connect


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


def _seed(client, garments):
    """garments: (name, category, color, warmth, tags) 列表。"""
    user_id = client.get("/api/auth/me").json()["user"]["id"]
    with connect(client.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, is_current) values (%s, '家', true) "
            "returning id",
            (user_id,),
        )
        location = str(cur.fetchone()[0])
        for name, category, color, warmth, tags in garments:
            cur.execute(
                "insert into garments (user_id, location_id, name, category, "
                "wash_status, color, warmth_level, style_tags) "
                "values (%s, %s, %s, %s, 'available', %s, %s, %s)",
                (user_id, location, name, category, color, warmth, list(tags)),
            )
        conn.commit()


def _suggestion(**overrides):
    data = {
        "name": "黑色短袖上衣",
        "category": "top",
        "color": "黑色",
        "warmth_level": 2,
        "fit": "常规",
        "priority": "优先补充",
        "reason": "缺少黑色上衣",
        "gap": "上衣颜色集中",
    }
    data.update(overrides)
    return data


def _fake(api, *, content=None, unavailable=False, invalid=False):
    api.app.state.advisor_client = FakeClient(
        content=content if content is not None else json.dumps({"suggestions": []}),
        raise_unavailable=ModelUnavailable("down") if unavailable else None,
        raise_invalid=InvalidResponse("bad") if invalid else None,
    )


def _post(client):
    return client.post("/api/advisor/suggestions", headers=_csrf(client))


@pytest.fixture()
def alice(api):
    return _sign_in(api.app, "alice")


def test_insufficient_wardrobe_returns_note_without_calling_the_model(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ())])
    fake = FakeClient(content=json.dumps({"suggestions": [_suggestion()]}))
    api.app.state.advisor_client = fake

    resp = _post(client)

    assert resp.status_code == 200
    assert resp.json()["suggestions"] == []
    assert resp.json()["note"]
    assert fake.calls == 0


def test_valid_suggestions_are_returned(api, alice):
    client, _ = alice
    _seed(
        client,
        [
            ("白T", "top", "白色", 2, ("常规",)),
            ("黑裤", "bottom", "黑色", 3, ("直筒",)),
        ],
    )
    _fake(api, content=json.dumps({"suggestions": [_suggestion()]}))

    resp = _post(client)

    assert resp.status_code == 200
    body = resp.json()
    assert body["suggestions"][0]["name"] == "黑色短袖上衣"
    assert body["suggestions"][0]["category_label"] == "上衣"
    assert body["profile"]["total"] == 2


def test_illegal_category_from_model_is_502(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, content=json.dumps({"suggestions": [_suggestion(category="bottom")]}))

    resp = _post(client)

    assert resp.status_code == 502
    assert "suggestions" not in resp.json()


def test_illegal_warmth_from_model_is_502(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, content=json.dumps({"suggestions": [_suggestion(warmth_level=9)]}))

    assert _post(client).status_code == 502


def test_duplicate_suggestions_are_502(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(
        api,
        content=json.dumps({"suggestions": [_suggestion(), _suggestion()]}),
    )

    assert _post(client).status_code == 502


def test_model_unavailable_is_503(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, unavailable=True)

    resp = _post(client)
    assert resp.status_code == 503


def test_invalid_model_envelope_is_502(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, invalid=True)
    assert _post(client).status_code == 502


def test_non_json_model_output_is_502(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, content="not json")
    assert _post(client).status_code == 502


def test_empty_suggestions_get_a_note(api, alice):
    client, _ = alice
    _seed(client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    _fake(api, content=json.dumps({"suggestions": []}))

    body = _post(client).json()
    assert body["suggestions"] == []
    assert body["note"]


def test_another_users_wardrobe_never_reaches_the_profile(api, alice):
    alice_client, _ = alice
    _seed(alice_client, [("白T", "top", "白色", 2, ()), ("黑裤", "bottom", "黑色", 3, ())])
    bob, _ = _sign_in(api.app, "bob")
    _seed(bob, [("红裙", "bottom", "红色", 1, ("A字",))])
    _fake(api, content=json.dumps({"suggestions": [_suggestion()]}))

    body = _post(bob).json()

    # bob 只有一个类别 → 资料不足，且画像里绝不出现 alice 的数据。
    assert body["profile"]["total"] == 1
    assert body["suggestions"] == []


def test_advisor_requires_a_session(api):
    resp = api.post("/api/advisor/suggestions")
    assert resp.status_code == 403  # CSRF 先于认证
