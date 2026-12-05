"""W10 Core 测试：Outfits（候选 ID 校验 + 完整 Look 结构）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-09、C-10：

- ``tests/test_core_outfits.py::test_out_of_set_rejects_whole_look``（C-09）
- ``test_complete_and_incomplete``（C-10）

期望值全部来自 PRD 原文，不由被测函数生成：

- C-09：PRD §4.3“主智能体只能引用本次调用返回的 ``item_id``；任一已有
  衣物 ID 越界…整份 Look 不得进入可保存状态” + AGENTS.md Week09 的
  Validation Result 约定（业务拒绝用 ``ok=False``，不抛异常）；
- C-10：PRD §5.1 的两套必需结构（方案 A 上装+下装+鞋 / 方案 B 连衣裙+鞋，
  配饰可选、不影响完整性）。

**范围（X-2 / Q-CORE-06 已关闭）：** 天气附加角色（≤15℃ 外套、≥40% 防雨）
不属于 W10 Core，留待 W12 编排层，故本文件不构造任何天气输入。

**未验证项（test-plan §3.2 C-09 行“还未验证”列）：** 重复 ID、失效 ID 的
合并行为未被冻结，本文件不写断言。

Red 阶段说明：``app.core.outfits`` 尚未实现。导入写在测试函数内，使失败
明确落在 ``ModuleNotFoundError``（结构性 Red）；不实现业务代码、不使用
skip/xfail、不 mock 被测 Core。
"""

import pytest

# --- 固定样本（test-plan.md §3.2 / §3.1） --------------------------------


def _look(*roles_and_ids: tuple[str, str]) -> dict:
    """按 PRD §5.1 的“角色 → 衣物 ID”结构构造一份 Look。"""
    return dict(roles_and_ids)


# C-10 的 4 组结构，逐条对应 PRD §5.1
COMPLETENESS_CASES = [
    pytest.param(
        _look(("top", "A-TOP-01"), ("bottom", "A-BOT-01"), ("shoes", "A-SHOE-01")),
        "complete",
        set(),
        id="plan-a-basic",
    ),
    pytest.param(
        _look(("top", "A-TOP-01"), ("bottom", "A-BOT-01")),
        "incomplete",
        {"shoes"},
        id="plan-a-missing-shoes",
    ),
    pytest.param(
        _look(("dress", "A-DRESS-01"), ("shoes", "A-SHOE-01")),
        "complete",
        set(),
        id="plan-b-dress-and-shoes",
    ),
    pytest.param(
        _look(
            ("top", "A-TOP-01"),
            ("bottom", "A-BOT-01"),
            ("shoes", "A-SHOE-01"),
            ("accessory", "A-ACC-01"),
        ),
        "complete",
        set(),
        id="plan-a-with-accessory",
    ),
]


# --- C-09：越界 ID → 整份拒绝 -------------------------------------------


def test_out_of_set_rejects_whole_look():
    """C-09：Look 含候选集外 ID 时 ``ok is False``，``invalid_ids`` 精确。

    独立依据（PRD §4.3）：主智能体只能引用本次调用实际返回的 ``item_id``；
    任一已有衣物 ID 越界，整份 Look 不得进入可保存状态。因此 ``B-TOP-01``
    属于 U-B，既不在本次候选集内，也不能被“部分保留”——``invalid_ids`` 恰为
    ``{"B-TOP-01"}``，而合法 ID 不得被误报。断言到即证明未抛异常（X-1：
    业务拒绝用 Validation Result，不用异常）。

    正向对照 ``all_ids_in_candidate_set`` 在同一测试内完成：同一份候选集下
    全部合法的 Look 必须 ``ok is True`` 且 ``invalid_ids`` 为空，说明实现不是
    “一律拒绝”。
    """
    from app.core.outfits import validate_item_ids

    candidate_ids = {"A-TOP-01", "A-BOT-01", "A-SHOE-01"}

    rejected = validate_item_ids(
        ["A-TOP-01", "A-BOT-01", "B-TOP-01"], candidate_ids=candidate_ids
    )
    assert rejected.ok is False
    assert rejected.invalid_ids == {"B-TOP-01"}

    accepted = validate_item_ids(
        ["A-TOP-01", "A-BOT-01", "A-SHOE-01"], candidate_ids=candidate_ids
    )
    assert accepted.ok is True
    assert accepted.invalid_ids == set()


# --- C-10：完整 / 不完整 Look 结构 ---------------------------------------


@pytest.mark.parametrize(("look", "expected_status", "expected_missing"), COMPLETENESS_CASES)
def test_complete_and_incomplete(look, expected_status, expected_missing):
    """C-10：按 PRD §5.1 枚举判定 ``status`` 与 ``missing_roles``。

    独立依据（PRD §5.1）：完整 Look 必须二选一——方案 A 上装+下装+鞋，或
    方案 B 连衣裙+鞋；配饰可选、不影响完整性。逐组人工推出：

    - ``{top,bottom,shoes}`` → 方案 A 成立 → complete；
    - ``{top,bottom}`` → 两方案都不成立，缺鞋 → incomplete, missing {shoes}；
    - ``{dress,shoes}`` → 方案 B 成立 → complete；
    - ``{top,bottom,shoes,accessory}`` → 方案 A 成立，配饰不改变结论 → complete。

    参数预期在上表手工写定，未调用 ``build_completeness`` 生成。天气附加角色
    不在此函数内（X-2），故本用例不构造天气。
    """
    from app.core.outfits import build_completeness

    result = build_completeness(look)

    assert result.status == expected_status
    assert set(result.missing_roles) == expected_missing
