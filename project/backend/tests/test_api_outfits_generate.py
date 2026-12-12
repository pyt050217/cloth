"""T2.5.4：AI 穿搭生成 API（`POST /api/outfits/generate`）。

真实 PostgreSQL 测试库 + 真实认证/CSRF；**模型与天气全部注入 fake**。

覆盖：正常路径、认证隔离、AI 异常映射、数据安全、无副作用。
不调用真实 DeepSeek、不发网络请求。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.ai.client import FakeClient, InvalidResponse, ModelUnavailable
from app.ai.weather_stub import WeatherResult
from app.db.connect import connect
from app.db.garments import create_garment
from app.db.locations import create_location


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


def _location(dsn: str, user_id: str, *, coords=True) -> str:
    with connect(dsn) as conn:
        created = create_location(
            conn,
            user_id=user_id,
            name="家",
            city="杭州" if coords else None,
            latitude=30.27 if coords else None,
            longitude=120.15 if coords else None,
            is_current=True,
        )
        conn.commit()
    return created.id


def _garment(dsn, user_id, location_id, *, name="衣物", category="top", **kw):
    with connect(dsn) as conn:
        created = create_garment(
            conn,
            user_id=user_id,
            name=name,
            category=category,
            location_id=location_id,
            wash_status=kw.pop("wash_status", "available"),
            **kw,
        )
        conn.commit()
    return created


def _full_wardrobe(dsn, user_id, location_id):
    """一套分体齐全 + 连衣裙 + 备用鞋。"""
    return {
        "top": _garment(dsn, user_id, location_id, name="衬衫", category="top").id,
        "bottom": _garment(dsn, user_id, location_id, name="裤子", category="bottom").id,
        "shoes": _garment(dsn, user_id, location_id, name="鞋", category="shoes").id,
        "dress": _garment(dsn, user_id, location_id, name="裙子", category="dress").id,
    }


def _looks(*id_groups, reason="理由"):
    return json.dumps(
        {"looks": [{"garment_ids": list(g), "reason": reason} for g in id_groups]},
        ensure_ascii=False,
    )


def _app(api, *, content=None, unavailable=None, invalid=None, weather=None):
    """把 fake 客户端与天气注入 app.state。"""
    api.app.state.ai_client = FakeClient(
        content=content if content is not None else "{}",
        raise_unavailable=unavailable,
        raise_invalid=invalid,
    )
    api.app.state.weather_provider = lambda location: weather
    return api


def _generate(client, location_id, activity_tag="通勤", **extra):
    payload = {"location_id": location_id, "activity_tag": activity_tag}
    payload.update(extra)
    return client.post("/api/outfits/generate", json=payload, headers=_csrf(client))


# ---- 正常路径 ----


def test_three_looks_are_returned(api):
    """三套互不相同的穿搭可以同时返回。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    top2 = _garment(api.app.state.dsn, user["id"], location, name="T恤").id
    shoes2 = _garment(
        api.app.state.dsn, user["id"], location, name="球鞋", category="shoes"
    ).id
    _app(
        api,
        content=_looks(
            (w["top"], w["bottom"], w["shoes"]),
            (top2, w["bottom"], shoes2),
            (w["dress"], w["shoes"]),
        ),
    )

    resp = _generate(client, location)

    assert resp.status_code == 200
    assert len(resp.json()["looks"]) == 3


def test_identical_looks_returned_by_the_model_are_rejected(api):
    """用重复的 Look 凑数必须被拒绝（T2.5.3-R）。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks(
            (w["top"], w["bottom"], w["shoes"]),
            (w["top"], w["bottom"], w["shoes"]),
        ),
    )

    resp = _generate(client, location)

    assert resp.status_code == 502


def test_one_look_is_returned(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    resp = _generate(client, location)

    assert resp.status_code == 200
    assert len(resp.json()["looks"]) == 1


def test_look_carries_garment_ids_categories_and_reason(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"]), reason="偏凉"))

    body = _generate(client, location).json()
    look = body["looks"][0]

    assert [i["garment_id"] for i in look["items"]] == [
        w["top"],
        w["bottom"],
        w["shoes"],
    ]
    assert sorted(i["category"] for i in look["items"]) == ["bottom", "shoes", "top"]
    assert look["reason"] == "偏凉"


def test_insufficient_candidates_yield_an_empty_result_with_a_note(api):
    """候选组不出完整穿搭时：空套 + 服务端算的说明，而不是 502。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _garment(api.app.state.dsn, user["id"], location, category="top")
    _app(api, content='{"looks": []}')

    resp = _generate(client, location)

    assert resp.status_code == 200
    body = resp.json()
    assert body["looks"] == []
    assert body["insufficient_note"] is not None
    assert "下装" in body["insufficient_note"]


def test_insufficient_note_comes_from_the_server_not_the_model(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _garment(api.app.state.dsn, user["id"], location, category="top")
    _app(
        api,
        content='{"looks": [], "insufficient_note": "模型瞎编的"}',
    )

    body = _generate(client, location).json()

    assert body["insufficient_note"] != "模型瞎编的"


# ---- 天气 ----


def test_weather_is_returned_when_available(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks((w["top"], w["bottom"], w["shoes"])),
        weather=WeatherResult(temperature_c=8.4, weather_code=3),
    )

    body = _generate(client, location).json()

    assert body["weather"]["temperature_c"] == 8.4


def test_generation_degrades_when_weather_is_unavailable(api):
    """AC-14：天气不可用时继续生成，不得编造温度。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])), weather=None)

    resp = _generate(client, location)

    assert resp.status_code == 200
    assert resp.json()["weather"] is None


def test_location_without_coordinates_still_generates(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"], coords=False)
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    resp = _generate(client, location)

    assert resp.status_code == 200
    assert resp.json()["weather"] is None


# ---- 认证与隔离 ----


def test_requires_a_session(api):
    resp = api.post(
        "/api/outfits/generate",
        json={"location_id": "x", "activity_tag": "通勤"},
        headers={"X-CSRF-Token": "x"},
    )
    assert resp.status_code == 403  # CSRF 先于认证
    assert resp.json()["error"] == "csrf_failed"


def test_authenticated_write_without_csrf_is_rejected(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])

    resp = client.post(
        "/api/outfits/generate",
        json={"location_id": location, "activity_tag": "通勤"},
    )

    assert resp.status_code == 403


def test_another_users_location_is_404(api):
    alice_client, alice = _sign_in(api.app, "alice")
    bob_client, bob = _sign_in(api.app, "bob")
    bobs = _location(api.app.state.dsn, bob["id"])
    _app(api, content='{"looks": []}')

    resp = _generate(alice_client, bobs)

    assert resp.status_code == 404


def test_unknown_location_is_404(api):
    client, _ = _sign_in(api.app, "alice")
    _app(api, content='{"looks": []}')

    resp = _generate(client, "00000000-0000-0000-0000-000000000000")

    assert resp.status_code == 404


def test_only_the_users_own_garments_reach_the_model(api):
    """B 的衣物绝不能出现在发给模型的候选里。"""
    alice_client, alice = _sign_in(api.app, "alice")
    _, bob = _sign_in(api.app, "bob")
    alice_loc = _location(api.app.state.dsn, alice["id"])
    bob_loc = _location(api.app.state.dsn, bob["id"])
    _full_wardrobe(api.app.state.dsn, alice["id"], alice_loc)
    bob_garments = _full_wardrobe(api.app.state.dsn, bob["id"], bob_loc)
    _app(api, content='{"looks": []}')

    _generate(alice_client, alice_loc)

    seen = json.dumps(
        [m.content for m in api.app.state.ai_client.last_request.messages],
        ensure_ascii=False,
    )
    for garment_id in bob_garments.values():
        assert garment_id not in seen


def test_client_cannot_pick_identity_via_the_body(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    body = _generate(
        client, location, user_id="00000000-0000-0000-0000-000000000000"
    ).json()

    assert body["looks"]


# ---- 请求校验 ----


@pytest.mark.parametrize("tag", ["去楼下买咖啡", "", None, 123])
def test_illegal_activity_tag_is_rejected(api, tag):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _app(api, content='{"looks": []}')

    resp = client.post(
        "/api/outfits/generate",
        json={"location_id": location, "activity_tag": tag},
        headers=_csrf(client),
    )

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"


def test_missing_location_id_is_rejected(api):
    client, _ = _sign_in(api.app, "alice")
    _app(api, content='{"looks": []}')

    resp = client.post(
        "/api/outfits/generate",
        json={"activity_tag": "通勤"},
        headers=_csrf(client),
    )

    assert resp.status_code == 400


# ---- AI 异常映射 ----


def test_model_unavailable_maps_to_503(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, unavailable=ModelUnavailable("down"))

    resp = _generate(client, location)

    assert resp.status_code == 503
    assert resp.json()["error"] == "model_unavailable"


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"no_looks": 1}',
        '{"looks": "x"}',
        '{"looks": [{"garment_ids": "a"}]}',
        '{"looks": [{"garment_ids": ["a"]}]}',  # 缺 reason
    ],
)
def test_bad_model_output_maps_to_502(api, content):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=content)

    resp = _generate(client, location)

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"


def test_invalid_response_from_the_transport_maps_to_502(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, invalid=InvalidResponse("bad"))

    resp = _generate(client, location)

    assert resp.status_code == 502


def test_an_id_outside_the_candidate_set_rejects_the_whole_response(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks(
            (w["top"], w["bottom"], w["shoes"]),
            (w["top"], "00000000-0000-0000-0000-000000000000", w["shoes"]),
        ),
    )

    resp = _generate(client, location)

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"
    assert "looks" not in resp.json(), "越界时必须整份拒绝，不得返回部分结果"


def test_illegal_category_combination_maps_to_502(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    # D23：上衣+下装已合法；只有上衣才是不完整结构。
    _app(api, content=_looks((w["top"],)))

    resp = _generate(client, location)

    assert resp.status_code == 502


def test_identical_looks_are_rejected(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks(
            (w["top"], w["bottom"], w["shoes"]),
            (w["top"], w["bottom"], w["shoes"]),
        ),
    )

    resp = _generate(client, location)

    assert resp.status_code == 502


def test_reusing_a_garment_across_looks_is_accepted(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks(
            (w["top"], w["bottom"], w["shoes"]),
            (w["dress"], w["shoes"]),
        ),
    )

    resp = _generate(client, location)

    assert resp.status_code == 200
    assert len(resp.json()["looks"]) == 2


def test_empty_output_with_enough_candidates_maps_to_502(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content='{"looks": []}')

    resp = _generate(client, location)

    assert resp.status_code == 502


# ---- 数据安全 ----


def test_pending_wash_garments_stay_out_of_the_normal_candidates(api):
    """PRD §3.2：待洗衣物默认不得混入正常候选集。

    本接口只送正常候选给模型；待洗衣物是「用户主动选择」才能加入的
    特殊备选，属于 T5.2 之后的选择流程，本轮不做。
    """
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    worn = _garment(
        api.app.state.dsn, user["id"], location, category="top", wash_status="needs_wash"
    )
    _app(api, content='{"looks": []}')

    _generate(client, location)

    prompt = api.app.state.ai_client.last_request.messages[-1].content
    assert worn.id not in prompt
    assert "共 0 件" in prompt


def test_other_location_and_unconfirmed_garments_are_excluded(api):
    """其他地点、未确认的衣物同样不进正常候选（PRD §3.2）。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    elsewhere = _location_of_another(api.app.state.dsn, user["id"])
    away = _garment(api.app.state.dsn, user["id"], elsewhere, category="top")
    pending = _garment(api.app.state.dsn, user["id"], location, category="top")
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update garments set confirmation_status = 'pending' where id = %s",
            (pending.id,),
        )
        conn.commit()
    _app(api, content='{"looks": []}')

    _generate(client, location)

    prompt = api.app.state.ai_client.last_request.messages[-1].content
    assert away.id not in prompt
    assert pending.id not in prompt


def _location_of_another(dsn: str, user_id: str) -> str:
    """同用户的另一个地点（非当前）。"""
    with connect(dsn) as conn:
        created = create_location(conn, user_id=user_id, name="公司")
        conn.commit()
    return created.id


def test_non_whitelisted_fields_never_reach_the_prompt(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _garment(
        api.app.state.dsn, user["id"], location, name="绝密衬衫名", color="navy"
    )
    _app(api, content='{"looks": []}')

    _generate(client, location)

    prompt = api.app.state.ai_client.last_request.messages[-1].content
    assert "绝密衬衫名" not in prompt
    assert user["id"] not in prompt
    assert location not in prompt


def test_response_never_contains_secrets(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    text = _generate(client, location).text

    for forbidden in ("session_token", "postgresql://", "sk-", "password"):
        assert forbidden not in text


def test_generation_creates_no_wear_event_and_no_outfit_plan(api):
    """生成只返回候选，不落库（MVD：输出不合格不落库；合格也只是展示）。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    _generate(client, location)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from wear_events")
        assert cur.fetchone()[0] == 0
        cur.execute("select count(*) from outfit_plans")
        assert cur.fetchone()[0] == 0
    # 衣物状态也未被改动
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select wash_state_version from garments where id = %s", (w["top"],)
        )
        assert cur.fetchone()[0] == 0


def test_generation_does_not_delete_or_soft_delete_garments(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"], w["shoes"])))

    _generate(client, location)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from garments where deleted_at is null")
        assert cur.fetchone()[0] == 4


# ---- 架构 ----


def test_ai_client_is_injectable(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    fake = FakeClient(content=_looks((w["top"], w["bottom"], w["shoes"])))
    api.app.state.ai_client = fake
    api.app.state.weather_provider = lambda _l: None

    _generate(client, location)

    assert fake.calls == 1


def test_route_does_not_reimplement_core_rules():
    """路由不得自己判断品类组合或重复，那些归 Core / compose。"""
    from pathlib import Path

    source = Path("src/app/api/outfits.py").read_text(encoding="utf-8")
    for leaked in ("Category.TOP", "Category.BOTTOM", "incomplete_look", "duplicate_garment"):
        assert leaked not in source, f"路由不应出现 {leaked}"


# ---- 手动天气（D24；场景 F）----


def test_manual_weather_overrides_automatic_and_is_marked_manual(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks((w["top"], w["bottom"])),
        weather=WeatherResult(temperature_c=30.0, source="open-meteo"),
    )

    resp = _generate(
        client,
        location,
        manual_weather={"temperature_c": -2, "condition": "雪"},
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["weather"]["source"] == "manual"
    assert body["weather"]["temperature_c"] == -2


def test_manual_weather_reaches_the_model_prompt(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content=_looks((w["top"], w["bottom"])), weather=None)

    _generate(
        client,
        location,
        manual_weather={
            "temperature_c": 4,
            "condition": "小雨",
            "wind_speed_kmh": 20,
        },
    )

    prompt = api.app.state.ai_client.last_request.messages[-1].content
    assert "4.0°C" in prompt or "4°C" in prompt
    assert "风速 20" in prompt


def test_invalid_manual_weather_is_400_and_does_not_call_the_model(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(api, content="{}", weather=None)

    resp = _generate(client, location, manual_weather={"temperature_c": 10})

    assert resp.status_code == 400
    assert api.app.state.ai_client.calls == 0


def test_generation_without_manual_weather_keeps_automatic_source(api):
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks((w["top"], w["bottom"])),
        weather=WeatherResult(temperature_c=15.0, source="open-meteo"),
    )

    resp = _generate(client, location)

    assert resp.json()["weather"]["source"] == "open-meteo"


def test_automatic_weather_reaches_the_model_and_response(api):
    """自动天气进入 AiInput/Prompt，并原样回到响应（含 source/fetched_at）。"""
    client, user = _sign_in(api.app, "alice")
    location = _location(api.app.state.dsn, user["id"])
    w = _full_wardrobe(api.app.state.dsn, user["id"], location)
    _app(
        api,
        content=_looks((w["top"], w["bottom"])),
        weather=WeatherResult(
            temperature_c=7.5,
            apparent_temperature_c=5.0,
            precipitation_mm=1.2,
            wind_speed_kmh=9.0,
            source="open-meteo",
            fetched_at="2026-12-12T10:00:00+00:00",
        ),
    )

    resp = _generate(client, location, activity_tag="通勤")

    assert resp.status_code == 200, resp.text
    prompt = api.app.state.ai_client.last_request.messages[-1].content
    assert "7.5" in prompt and "风速 9.0" in prompt
    body = resp.json()
    assert body["weather"]["source"] == "open-meteo"
    assert body["weather"]["fetched_at"] == "2026-12-12T10:00:00+00:00"
