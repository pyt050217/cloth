"""W10 Core 测试：Requests（M-01 必填输入校验）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-08，测试路径名与用例行一致：
``tests/test_core_requests.py::test_missing_required_request_fields`` 与
``::test_empty_preferences_allowed``（C-08 按 §5.2 口径拆成 2 个函数）。
期望值全部来自 PRD §3.2 与已冻结决定，不由被测函数生成：

- 必填字段集 = ``date, city, activity, style_preferences, wardrobe_location_id``
  （PRD §3.2 表格逐行“必填 = 是”）；
- ``activity`` 为文本，空串视为缺失（D6；test-plan §2.1.3）；
- ``style_preferences`` 固定 ``string[]``（X-4），字段缺失才判缺失，空数组
  ``[]`` 合法（§0.4 订正 / §3.4-⑤：PRD 只对 ``city``、``activity`` 写了
  “非空”，对本字段没有同类约束）。

本用例**不**规定 PRD 未明确的“空白字符串算不算缺失”规则，因此只测
``activity=""``，不测纯空白串；也不测 ``null``（test-plan 的 C-08 行未列出，
见交付说明）。

Red 阶段说明：``app.core.requests`` 尚未实现。导入写在测试函数内，使失败
明确落在 ``ModuleNotFoundError``（结构性 Red），而不是整文件收集中断；
不实现业务代码、不使用 skip/xfail、不 mock 被测 Core。
"""

import pytest

# --- 固定样本（test-plan.md §3.2；纯内存，无真实用户） -------------------


def _valid_request() -> dict:
    """返回一份 §3.2 五个必填字段齐全的请求的新副本。"""
    return {
        "date": "2026-12-03",
        "city": "Tokyo",
        "activity": "上班",
        "style_preferences": ["简约"],
        "wardrobe_location_id": "wardrobe-main",
    }


def _request_without(field: str) -> dict:
    """返回删除指定字段后的请求副本（“字段缺失”而非“字段为空”）。"""
    assert field in REQUIRED_FIELDS, f"{field} 不是 PRD §3.2 的必填字段"
    request = _valid_request()
    del request[field]
    return request


REQUIRED_FIELDS = (
    "date",
    "city",
    "activity",
    "style_preferences",
    "wardrobe_location_id",
)


# --- C-08 之一：缺任一必填字段 → 业务拒绝（不是异常） --------------------


@pytest.mark.parametrize(
    ("payload", "expected_missing"),
    [
        pytest.param(_request_without("date"), {"date"}, id="missing-date"),
        pytest.param(_request_without("city"), {"city"}, id="missing-city"),
        pytest.param(
            _request_without("activity"), {"activity"}, id="missing-activity"
        ),
        pytest.param(
            _request_without("style_preferences"),
            {"style_preferences"},
            id="missing-style_preferences",
        ),
        pytest.param(
            _request_without("wardrobe_location_id"),
            {"wardrobe_location_id"},
            id="missing-wardrobe_location_id",
        ),
        # 字段存在但为空串：D6 / §2.1.3 明确“activity 为空串视为缺失”。
        # 只验证这一条已冻结的规则，不扩展到其他字段的空白串处理。
        pytest.param(
            {**_valid_request(), "activity": ""}, {"activity"}, id="empty-activity"
        ),
    ],
)
def test_missing_required_request_fields(payload, expected_missing):
    """C-08（错误路径）：缺失必填字段时 ``ok is False`` 且 ``missing`` 精确。

    独立依据（PRD §3.2）：五个字段的“必填”列均为“是”，缺一项即应明确列出
    缺失项（M-01），而不是让模型猜测。每个参数化用例只移除/清空一个字段，
    因此期望 ``missing`` 恰为那一个字段——这同时证明实现没有把“合法字段”
    误报为缺失。断言到即证明未抛异常（业务拒绝用 Validation Result 表达，
    AGENTS.md Week09）。
    """
    from app.core.requests import validate_request

    result = validate_request(payload)

    assert result.ok is False
    # 只断言缺失字段的集合语义；容器类型未冻结（F-1 仅覆盖
    # GarmentValidation.missing，R-1 已裁决不得扩展到 RequestValidation）。
    assert set(result.missing) == expected_missing


# --- C-08 之二：style_preferences 为空数组仍合法 -------------------------


@pytest.mark.parametrize(
    "style_preferences",
    [
        pytest.param([], id="empty-list"),
        pytest.param(["简约"], id="single-item"),
        pytest.param(["简约", "通勤"], id="two-items"),
    ],
)
def test_empty_preferences_allowed(style_preferences):
    """C-08（正常路径）：``style_preferences`` 为 ``[]`` 或非空数组均通过。

    独立依据（§0.4 订正 / §3.4-⑤）：PRD §3.2 只把该字段列为“必填”，未规定
    非空；同一份 PRD 对 ``city``（“非空城市名称”）和 ``activity``（“非空”）
    都写了非空约束，本字段没有。故“字段存在但为空数组”表示“本次无特殊
    风格偏好”，必须判 ``ok=True`` 且不出现在 ``missing`` 中。

    ``single-item`` / ``two-items`` 是正向对照：证明实现不是“一律放过该
    字段”；同时与 ``missing-style_preferences``（字段缺失）形成对照，说明
    实现区分“字段缺失”与“字段为空数组”。断言到即证明未抛异常。
    """
    from app.core.requests import validate_request

    payload = {**_valid_request(), "style_preferences": style_preferences}
    result = validate_request(payload)

    assert result.ok is True
    assert set(result.missing) == set()
    assert "style_preferences" not in result.missing
