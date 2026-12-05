"""W10 Core 测试：Locations（只校验“选已有地点”）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-12：

- ``tests/test_core_locations.py::test_location_selection``

期望值来自 PRD §2.3 与 D7，不由被测函数生成：

- PRD §2.3（Won't 列表）：“复杂衣橱地点管理、库存盘点；MVP **仅允许选择已有
  的衣橱地点标识**”；
- D7：Locations 只负责已有地点的选择与校验；**不做**恢复上次地点、切换、
  创建/删除地点、天气区域关联。

因此本用例只断言两件事：所选地点在“该用户已有地点列表”内 → ``ok``；不在
列表内（未知 ID 或他人地点）→ 不 ok 且 ``reason`` 非空。

**未验证项：** test-plan §3.2 C-12 行“还未验证”列写明“是否多用户”。“他人
地点”在输入层面就是“不在 ``user_locations`` 里的 ID”，与“未知 ID”无法在
纯函数入参上区分，故本用例不额外断言“他人地点”的错误码/措辞，也不假设
Core 能看到其他用户的地点清单（AUTH-1：Core 不做认证）。

Red 阶段说明：``app.core.locations`` 尚未实现。导入写在测试函数内，使失败
明确落在 ``ModuleNotFoundError``（结构性 Red）；不实现业务代码、不使用
skip/xfail、不 mock 被测 Core。
"""

import pytest


def _user_locations() -> list[str]:
    """该用户已有的地点标识（PRD §11 夹具：主衣橱 + 旅行箱）。"""
    return ["wardrobe-main", "travel-box"]


# --- C-12：地点选择与校验 ------------------------------------------------


@pytest.mark.parametrize(
    ("location_id", "expected_ok"),
    [
        pytest.param("wardrobe-main", True, id="existing-main"),
        pytest.param("travel-box", True, id="existing-travel-box"),
        pytest.param("nope", False, id="unknown-id"),
    ],
)
def test_location_selection(location_id, expected_ok):
    """C-12：已有地点 → ok；未知地点 → 不 ok 且 ``reason`` 非空。

    独立依据（PRD §2.3 + D7）：MVP 只允许选择**已有**的衣橱地点标识，所以
    用户自己的两个地点都必须通过；不在列表中的 ID 必须被拒绝，并给出可展示
    的原因（前端“地点无效”提示的来源）。拒绝用 Validation Result 表达
    （AGENTS.md Week09），断言到即证明未抛异常。

    ``unknown-id`` 同时覆盖 test-plan 中“他人地点”的输入形态：Core 只拿到
    当前用户的地点列表，他人地点在本函数看来就是“不在列表中的 ID”。
    """
    from app.core.locations import validate_location_selection

    result = validate_location_selection(
        location_id, user_locations=_user_locations()
    )

    if expected_ok:
        assert result.ok is True
    else:
        assert result.ok is False
        assert result.reason
