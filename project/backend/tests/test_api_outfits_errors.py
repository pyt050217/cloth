"""T2.5.4-R：生成接口的异常边界。

核心要求：只有**明确的业务异常**才映射为 502 `model_output_invalid`；
意外的编程错误不得被伪装成"模型输出不合规"，否则真正的 bug 会被当成
上游问题而永远查不出来。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.ai.client import FakeClient
from app.ai.compose import CandidateMismatch
from app.ai.parser import OutputFormatError
from app.core.looks import LookViolation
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


def _setup(api, username="alice"):
    client, user = _sign_in(api.app, username)
    dsn = api.app.state.dsn
    with connect(dsn) as conn:
        location = create_location(
            conn, user_id=user["id"], name="家", is_current=True
        )
        conn.commit()
    garments = {}
    for category, name in (
        ("top", "衬衫"),
        ("bottom", "裤子"),
        ("shoes", "鞋"),
    ):
        with connect(dsn) as conn:
            created = create_garment(
                conn,
                user_id=user["id"],
                name=name,
                category=category,
                location_id=location.id,
                wash_status="available",
            )
            conn.commit()
        garments[category] = created.id
    api.app.state.weather_provider = lambda _l: None
    return client, user, location.id, garments


def _generate(client, location_id):
    return client.post(
        "/api/outfits/generate",
        json={"location_id": location_id, "activity_tag": "通勤"},
        headers=_csrf(client),
    )


# ---- 明确的业务异常 → 502 ----


def test_candidate_mismatch_maps_to_502(api):
    """越界 ID 是业务异常，必须映射为 502 而不是 500。"""
    client, _, location, garments = _setup(api)
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [
                            garments["top"],
                            "00000000-0000-0000-0000-000000000000",
                            garments["shoes"],
                        ],
                        "reason": "x",
                    }
                ]
            }
        )
    )

    resp = _generate(client, location)

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"


def test_look_violation_maps_to_502(api):
    """品类不全由 Core 拒绝，同样映射为 502。"""
    client, _, location, garments = _setup(api)
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        # D23：上衣+下装已合法；只有上衣才是不完整结构。
                        "garment_ids": [garments["top"]],
                        "reason": "x",
                    }
                ]
            }
        )
    )

    resp = _generate(client, location)

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"


def test_output_format_error_maps_to_502(api):
    client, _, location, _g = _setup(api)
    api.app.state.ai_client = FakeClient(content="not json")

    resp = _generate(client, location)

    assert resp.status_code == 502
    assert resp.json()["error"] == "model_output_invalid"


# ---- 意外错误不得伪装成 502 ----


def _explode(*_args, **_kwargs):
    raise RuntimeError("内部爆炸")


def test_unexpected_runtime_error_is_not_disguised_as_model_output_invalid(
    api, monkeypatch
):
    """编程错误必须冒泡（500），不能被当成"模型输出不合规"掩盖。"""
    client, _, location, garments = _setup(api)
    # 必须是能被解析器接受的内容，否则会先停在 OutputFormatError。
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [
                            garments["top"],
                            garments["bottom"],
                            garments["shoes"],
                        ],
                        "reason": "x",
                    }
                ]
            }
        )
    )

    import app.api.outfits as outfits_module

    monkeypatch.setattr(outfits_module, "compose_looks", _explode)

    with pytest.raises(RuntimeError):
        _generate(client, location)


def test_plain_value_error_is_not_disguised_as_model_output_invalid(api, monkeypatch):
    """裸 `ValueError` 太宽：程序里任何细节错误都会被算成 502。"""
    client, _, location, garments = _setup(api)
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [
                            garments["top"],
                            garments["bottom"],
                            garments["shoes"],
                        ],
                        "reason": "x",
                    }
                ]
            }
        )
    )

    import app.api.outfits as outfits_module

    def _bad(*_args, **_kwargs):
        raise ValueError("某个与模型无关的内部错误")

    monkeypatch.setattr(outfits_module, "compose_looks", _bad)

    with pytest.raises(ValueError) as exc:
        _generate(client, location)

    assert "与模型无关" in str(exc.value)


# ---- 响应不泄漏内部信息 ----


def test_502_response_does_not_leak_internal_details(api):
    client, _, location, garments = _setup(api)
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [garments["top"], "leaked-ghost-id"],
                        "reason": "x",
                    }
                ]
            }
        )
    )

    resp = _generate(client, location)
    text = resp.text

    assert resp.status_code == 502
    assert "leaked-ghost-id" not in text, "不得回显模型给的越界 ID"
    for forbidden in ("Traceback", "psycopg", "postgresql://", "sk-"):
        assert forbidden not in text


# ---- 冗余常量 ----


def test_no_local_look_count_constant():
    """套数上限只由 core.looks.MAX_LOOKS 决定，不在路由里另立一个。"""
    from pathlib import Path

    source = Path("src/app/api/outfits.py").read_text(encoding="utf-8")
    assert "MAX_RETURNED_LOOKS" not in source
    assert "MAX_LOOKS = " not in source


def test_look_count_limit_still_enforced_by_core(api):
    """删掉常量后，三套上限仍由 core 执行。"""
    client, _, location, garments = _setup(api)
    api.app.state.ai_client = FakeClient(
        content=json.dumps(
            {
                "looks": [
                    {
                        "garment_ids": [
                            garments["top"],
                            garments["bottom"],
                            garments["shoes"],
                        ],
                        "reason": f"第{i}套",
                    }
                    for i in range(4)
                ]
            }
        )
    )

    resp = _generate(client, location)

    assert resp.status_code == 502
