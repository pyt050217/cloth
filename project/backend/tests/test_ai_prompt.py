"""T2.5.2：Prompt 构建与结构化输出解析（`app.ai.schemas` / `prompt` / `parser`）。

边界：
- 本文件测的是「格式与结构」：输入协议、Prompt 内容、JSON 解析。
- **不测**业务验证（候选集 ID 白名单、品类组合、三套规则）——那是 T2.5.3。

隐私口径（MVD §8.1）：发给模型的内容只允许
场景标签、风格标签、天气摘要、候选衣物的 ID/类别/颜色/保暖等级。
**不得**出现用户名、用户 ID、城市名、经纬度、地点名、密钥、DSN。
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest

from app.ai.parser import LookOutputParser, OutputFormatError
from app.ai.prompt import SYSTEM_PROMPT, build_user_prompt
from app.ai.schemas import (
    ACTIVITY_TAGS,
    AiCandidate,
    AiInput,
    AiWeather,
)
from app.core.models import Category, Garment, WashStatus


def _garment(**overrides) -> Garment:
    payload = dict(
        id="11111111-1111-1111-1111-111111111111",
        user_id="user-should-never-leak",
        name="蓝衬衫",
        category=Category.TOP,
        location_id="loc-should-never-leak",
        wash_status=WashStatus.AVAILABLE,
        color="navy",
        style_tags=("casual",),
        warmth_level=2,
    )
    payload.update(overrides)
    return Garment(**payload)


def _weather(**overrides) -> AiWeather:
    payload = dict(
        temperature_c=8.4,
        apparent_temperature_c=6.1,
        precipitation_mm=0.0,
        wind_speed_kmh=12.3,
        weather_code=3,
        temp_max_c=11.2,
        temp_min_c=3.8,
        precipitation_probability=20,
    )
    payload.update(overrides)
    return AiWeather(**payload)


def _ai_input(**overrides) -> AiInput:
    payload = dict(
        candidates=(
            AiCandidate.from_garment(_garment()),
            AiCandidate.from_garment(
                _garment(
                    id="22222222-2222-2222-2222-222222222222",
                    name="牛仔裤",
                    category=Category.BOTTOM,
                    color="blue",
                )
            ),
            AiCandidate.from_garment(
                _garment(
                    id="33333333-3333-3333-3333-333333333333",
                    name="跑鞋",
                    category=Category.SHOES,
                    color="white",
                )
            ),
        ),
        weather=_weather(),
        activity_tag="通勤",
    )
    payload.update(overrides)
    return AiInput(**payload)


# ---- 输入协议 ----


def test_candidate_carries_only_the_whitelisted_fields():
    """MVD §8.1 白名单 + 待洗标记（D6/AC-3 要求模型知道哪件是待洗）。"""
    candidate = AiCandidate.from_garment(_garment())

    payload = candidate.as_dict()
    assert set(payload) == {
        "garment_id",
        "category",
        "wash_status",
        "color",
        "warmth_level",
    }
    assert payload["garment_id"] == "11111111-1111-1111-1111-111111111111"
    assert payload["category"] == "top"
    assert payload["color"] == "navy"
    assert payload["warmth_level"] == 2


def test_candidate_never_carries_user_id_or_location():
    payload = AiCandidate.from_garment(_garment()).as_dict()
    serialized = json.dumps(payload)

    assert "user-should-never-leak" not in serialized
    assert "loc-should-never-leak" not in serialized
    assert "蓝衬衫" not in serialized, "衣物名称不在白名单内（R9 同样禁止写入日志）"
    assert "user_id" not in payload
    assert "location_id" not in payload


def test_multiple_categories_are_represented():
    payload = _ai_input().as_dict()
    categories = [c["category"] for c in payload["candidates"]]
    assert categories == ["top", "bottom", "shoes"]


def test_missing_optional_attributes_stay_null():
    candidate = AiCandidate.from_garment(
        _garment(color=None, warmth_level=None, style_tags=())
    )
    payload = candidate.as_dict()

    assert payload["color"] is None
    assert payload["warmth_level"] is None


def test_pending_wash_garments_are_flagged_not_laundered():
    """待洗衣物必须带标记，模型才知道它不能当作干净衣物描述（D6/AC-3）。"""
    candidate = AiCandidate.from_garment(
        _garment(wash_status=WashStatus.NEEDS_WASH)
    )
    payload = candidate.as_dict()

    assert payload["wash_status"] == "needs_wash"


def test_wash_status_reaches_the_user_prompt():
    """wash_status 必须真的出现在发给模型的内容里，而不只是存在于对象上。"""
    prompt = build_user_prompt(
        _ai_input(
            candidates=(
                AiCandidate.from_garment(
                    _garment(wash_status=WashStatus.NEEDS_WASH)
                ),
                AiCandidate.from_garment(
                    _garment(
                        id="44444444-4444-4444-4444-444444444444",
                        wash_status=WashStatus.AVAILABLE,
                    )
                ),
            )
        )
    )

    assert "待洗" in prompt
    assert "可穿" in prompt


def test_weather_is_optional():
    payload = _ai_input(weather=None).as_dict()
    assert payload["weather"] is None


def test_weather_carries_the_full_summary():
    payload = _ai_input().as_dict()["weather"]
    assert payload == {
        "temperature_c": 8.4,
        "apparent_temperature_c": 6.1,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 12.3,
        "weather_code": 3,
        "temp_max_c": 11.2,
        "temp_min_c": 3.8,
        "precipitation_probability": 20,
    }


def test_activity_tag_must_be_one_of_the_fixed_labels():
    assert _ai_input(activity_tag="通勤").activity_tag == "通勤"

    with pytest.raises(ValueError):
        _ai_input(activity_tag="我想去楼下买咖啡顺便散步")


def test_activity_tags_are_the_agreed_set():
    assert set(ACTIVITY_TAGS) == {"上课", "通勤", "聚会", "运动", "正式"}


def test_input_serialization_is_stable():
    """同样的输入必须产生逐字节相同的 JSON（便于断言与缓存）。"""
    first = json.dumps(_ai_input().as_dict(), ensure_ascii=False, sort_keys=True)
    second = json.dumps(_ai_input().as_dict(), ensure_ascii=False, sort_keys=True)
    assert first == second


def test_input_has_no_identity_or_infrastructure_fields():
    serialized = json.dumps(_ai_input().as_dict(), ensure_ascii=False)

    for forbidden in ("user_id", "username", "password", "token", "postgresql://"):
        assert forbidden not in serialized


# ---- Prompt ----


def test_system_prompt_exists_and_states_the_role():
    assert isinstance(SYSTEM_PROMPT, str)
    assert len(SYSTEM_PROMPT) > 100
    assert "候选" in SYSTEM_PROMPT


def test_system_prompt_forbids_inventing_garments():
    for phrase in ("不得编造", "只能使用"):
        assert phrase in SYSTEM_PROMPT


def test_system_prompt_states_the_category_rules():
    assert "上衣" in SYSTEM_PROMPT and "下装" in SYSTEM_PROMPT and "鞋" in SYSTEM_PROMPT
    assert "连衣裙" in SYSTEM_PROMPT


def test_system_prompt_states_the_pending_wash_rule():
    assert "待洗" in SYSTEM_PROMPT


def test_system_prompt_asks_for_three_looks_and_allows_fewer():
    assert "三套" in SYSTEM_PROMPT
    assert "不足" in SYSTEM_PROMPT


def test_system_prompt_demands_json_only():
    assert "JSON" in SYSTEM_PROMPT
    assert "不要" in SYSTEM_PROMPT or "不得" in SYSTEM_PROMPT


def test_user_prompt_contains_the_candidates():
    prompt = build_user_prompt(_ai_input())

    assert "11111111-1111-1111-1111-111111111111" in prompt
    assert "22222222-2222-2222-2222-222222222222" in prompt
    assert "33333333-3333-3333-3333-333333333333" in prompt


def test_user_prompt_contains_the_weather():
    prompt = build_user_prompt(_ai_input())

    assert "8.4" in prompt
    assert "6.1" in prompt


def test_user_prompt_contains_the_activity():
    assert "通勤" in build_user_prompt(_ai_input())


def test_user_prompt_says_weather_is_missing_when_absent():
    """天气不可用时如实说明，不得伪造（AC-14）。"""
    prompt = build_user_prompt(_ai_input(weather=None))

    assert "无天气" in prompt or "天气不可用" in prompt
    assert "8.4" not in prompt


def test_user_prompt_declares_the_json_shape():
    prompt = build_user_prompt(_ai_input())
    assert "looks" in prompt
    assert "garment_ids" in prompt
    assert "reason" in prompt


def test_prompts_no_longer_ask_the_model_for_insufficient_note():
    """协议修订（T2.5.2-R）：缺项说明由规则引擎算，不向模型索要。"""
    for prompt in (SYSTEM_PROMPT, build_user_prompt(_ai_input())):
        assert "insufficient_note" not in prompt


def test_system_prompt_forbids_claiming_a_dirty_garment_is_clean():
    assert "不得把它描述为干净" in SYSTEM_PROMPT or "不得描述为干净" in SYSTEM_PROMPT


def test_system_prompt_still_asks_the_model_to_report_fewer_than_three():
    """模型仍要如实少给；只是不再额外输出说明文字。"""
    assert "如实返回实际能组出的套数" in SYSTEM_PROMPT


def test_system_prompt_allows_reusing_a_garment_across_looks():
    """产品决策（T2.5.3-R）：不同套之间可以复用同一件衣物。"""
    assert "不同套" in SYSTEM_PROMPT or "多套之间" in SYSTEM_PROMPT
    assert "复用" in SYSTEM_PROMPT or "重复使用" in SYSTEM_PROMPT


def test_system_prompt_forbids_identical_looks_used_as_filler():
    """三套是替代方案，不能用完全相同的搭配凑数。"""
    assert "完全相同" in SYSTEM_PROMPT or "一模一样" in SYSTEM_PROMPT


def test_system_prompt_forbids_duplicates_within_one_look():
    assert "同一套" in SYSTEM_PROMPT


def test_prompts_never_contain_the_api_key():
    key = "sk-should-never-appear"
    prompt = build_user_prompt(_ai_input())

    assert key not in prompt
    assert "sk-" not in prompt


def test_prompts_never_contain_a_database_url():
    prompt = build_user_prompt(_ai_input())
    assert "postgresql://" not in prompt
    assert "psycopg" not in prompt


def test_prompts_never_contain_identity_or_location_data():
    prompt = build_user_prompt(_ai_input())

    assert "user-should-never-leak" not in prompt
    assert "loc-should-never-leak" not in prompt
    assert "蓝衬衫" not in prompt


# ---- 输出解析 ----
#
# 协议修订（T2.5.2-R）：模型**不再**输出 insufficient_note。
# 缺项说明由规则引擎在调用模型前算出（MVD R3），不依赖模型输出。


def _content(**overrides) -> str:
    payload = {
        "looks": [
            {
                "garment_ids": ["g-top", "g-bottom", "g-shoes"],
                "reason": "天气偏凉，适合通勤",
            }
        ]
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def _parse(content: str):
    return LookOutputParser().parse(content)


def test_parses_three_looks():
    content = _content(
        looks=[
            {"garment_ids": ["a1", "b1", "c1"], "reason": "理由一"},
            {"garment_ids": ["a2", "b2", "c2"], "reason": "理由二"},
            {"garment_ids": ["a3", "b3", "c3"], "reason": "理由三"},
        ]
    )
    result = _parse(content)

    assert len(result.looks) == 3
    assert result.looks[0].garment_ids == ("a1", "b1", "c1")
    assert result.looks[1].reason == "理由二"


def test_parses_two_looks():
    content = _content(
        looks=[
            {"garment_ids": ["a1", "b1", "c1"], "reason": "一"},
            {"garment_ids": ["a2", "b2", "c2"], "reason": "二"},
        ]
    )
    result = _parse(content)

    assert len(result.looks) == 2


def test_parses_one_look():
    result = _parse(_content())
    assert len(result.looks) == 1


def test_parses_zero_looks():
    result = _parse(_content(looks=[]))
    assert result.looks == ()


def test_output_has_no_insufficient_note_field():
    """模型输出协议里已没有 insufficient_note；解析结果也不再携带它。"""
    result = _parse(_content())

    assert not hasattr(result, "insufficient_note")


def test_parser_ignores_a_model_supplied_insufficient_note():
    """模型自作主张给了 note 也只是未知字段，被忽略，不进入结果。"""
    content = _content(insufficient_note="候选衣物不足：缺少鞋")
    result = _parse(content)

    assert not hasattr(result, "insufficient_note")


def test_rejects_empty_content():
    with pytest.raises(OutputFormatError):
        _parse("")


def test_rejects_whitespace_only_content():
    with pytest.raises(OutputFormatError):
        _parse("   \n  ")


def test_rejects_invalid_json():
    with pytest.raises(OutputFormatError):
        _parse("这不是 JSON")


def test_rejects_a_non_object_top_level():
    for bad in ("[]", "null", '"text"', "42"):
        with pytest.raises(OutputFormatError):
            _parse(bad)


def test_rejects_missing_looks_field():
    with pytest.raises(OutputFormatError):
        _parse('{"reason": "x"}')
    with pytest.raises(OutputFormatError):
        _parse('{"insufficient_note": null}')


def test_rejects_looks_that_is_not_a_list():
    with pytest.raises(OutputFormatError):
        _parse('{"looks": {}}')
    with pytest.raises(OutputFormatError):
        _parse('{"looks": null}')


@pytest.mark.parametrize(
    "look",
    [
        {"garment_ids": "a,b,c", "reason": "x"},
        {"garment_ids": [1, 2, 3], "reason": "x"},
        {"garment_ids": [None], "reason": "x"},
        {"garment_ids": [], "reason": "x"},
        {"garment_ids": ["a", "b", "c"], "reason": 42},
        {"reason": "缺少 garment_ids"},
        {},
        "not-an-object",
    ],
)
def test_rejects_malformed_looks(look):
    with pytest.raises(OutputFormatError):
        _parse(json.dumps({"looks": [look]}))


@pytest.mark.parametrize("missing", [{}, {"reason": None}])
def test_rejects_a_missing_or_null_reason(missing):
    """协议修订：reason 现在是必需字段，缺失或为 null 都要拒绝。"""
    look = {"garment_ids": ["a1", "b1", "c1"]}
    look.update(missing)

    with pytest.raises(OutputFormatError):
        _parse(json.dumps({"looks": [look]}))


@pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
def test_rejects_a_blank_reason(blank):
    with pytest.raises(OutputFormatError):
        _parse(json.dumps({"looks": [{"garment_ids": ["a1"], "reason": blank}]}))


def test_unknown_top_level_fields_are_ignored():
    """输出协议向前兼容：模型多给字段不算错，但不进入结果。"""
    content = json.dumps(
        {
            "looks": [{"garment_ids": ["a1"], "reason": "x", "score": 0.9}],
            "insufficient_note": None,
            "debug": {"anything": True},
        }
    )
    result = _parse(content)

    assert result.looks[0].garment_ids == ("a1",)
    assert not hasattr(result, "debug")


def test_parser_does_not_validate_candidate_membership():
    """T2.5.3 的职责：解析器**不**判断 ID 是否在候选集内。"""
    result = _parse(_content(looks=[{"garment_ids": ["nobody-knows"], "reason": "x"}]))
    assert result.looks[0].garment_ids == ("nobody-knows",)


def test_parser_does_not_validate_look_count_upper_bound():
    """超过 3 套属于业务规则（core.MAX_LOOKS），解析器不拦。"""
    content = _content(
        looks=[{"garment_ids": [f"g{i}"], "reason": "x"} for i in range(5)]
    )
    assert len(_parse(content).looks) == 5


def test_parser_does_not_validate_category_structure():
    """品类组合是否合法属 core.looks，解析器只认结构。"""
    result = _parse(_content(looks=[{"garment_ids": ["only-top"], "reason": "x"}]))
    assert result.looks[0].garment_ids == ("only-top",)


# ---- 分层 ----


def test_ai_modules_do_not_import_fastapi_or_db():
    forbidden = ("fastapi", "starlette", "psycopg", "app.db", "app.api")
    for name in ("schemas.py", "prompt.py", "parser.py"):
        source = pathlib.Path(f"src/app/ai/{name}").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        for module in imported:
            assert not module.startswith(forbidden), f"{name} 不应依赖 {module}"


def test_parser_does_not_call_the_client():
    """解析器只吃字符串，不碰网络。"""
    source = pathlib.Path("src/app/ai/parser.py").read_text(encoding="utf-8")
    assert "DeepSeekClient" not in source
    assert "FakeClient" not in source
    assert "urllib" not in source


def test_system_prompt_marks_shoes_as_optional():
    """D23（2026-12-12）：鞋是可选单品，分体路线不强制要求鞋。"""
    assert "可选" in SYSTEM_PROMPT
    assert "没有也可以" in SYSTEM_PROMPT or "可选鞋" in SYSTEM_PROMPT
