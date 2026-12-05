"""W10 Core 测试：WearStats（实际 CPW 的数值计算与可计算性）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-23、C-24，测试路径名与用例行
一致：

- ``tests/test_core_wear_stats.py::test_cpw_normal``（C-23）
- ``tests/test_core_wear_stats.py::test_cpw_unavailable``（C-24）

期望值来自 PRD §6.5 原文，不由被测函数生成：

- C-23：PRD §6.5 公式“实际 CPW = 已核对的购买价格 / 有效 confirmed Event
  穿着次数”，配合 EVT-12 夹具（300、3 次）→ 手算 300 ÷ 3 = 100；
- C-24：PRD §6.5“价格未核对或次数为 0 时显示‘暂不可计算’”+ EVT-13。

**明确不断言（test-plan §3.2 C-23/C-25 边界）：**

- **不**断言 ``currency``——PRD 没有“默认币种为 CNY”的规定，``currency``
  只是价格的输入字段（PRD.md:547）；CNY 在本文件里**仅是夹具输入形态**，
  不是产品默认币种（Q-CPW-3 待确认）；
- **不**做字符串 / ``repr`` 比较，**不**断言小数位或舍入方式——它们是
  ``[待用户确认]``（PRD.md:227；Q-CPW-1/2），由 C-25 覆盖且 C-25 本轮不写；
- **不**引入多币种换算规则——PRD.md:224 只禁止“不同币种直接相除或混合
  统计”，单件 CPW 的输入只有一个价格和一个次数，没有可构造的跨币种输入。

**输入形态说明：** test-plan §2.1.7 把价格写作 ``Price(amount, currency,
verified)``，但未冻结它是 dataclass 还是字典（与 §2.1.6 的 ``WearEvent``
等结构同一约定）。本文件用字典承载这三个已写明的字段名，不改动任何被
断言的取值。

**C-25 本轮不写：** 金额精度、展示舍入、币种标注与退款/折扣口径均未冻结
（Q-CPW-1/2/3/5），不得自行决定，也不得标记为完成。

Red 阶段说明：``app.core.wear_stats`` 尚未实现。导入写在各个测试函数内，
使每条测试分别报告 ``ModuleNotFoundError``（结构性 Red），而不是整文件在
收集阶段中断；不实现业务代码、不使用 skip/xfail、不 mock 被测 Core。
"""

from decimal import Decimal

import pytest

# --- 固定样本（test-plan.md §3.2 / EVT-12；纯内存） ---------------------


def _price(amount, currency: str, verified: bool) -> dict:
    """按 §2.1.7 的 ``Price(amount, currency, verified)`` 构造价格。

    ``currency`` 只是输入字段：本文件不对它做任何断言，也不把 ``"CNY"``
    当成产品默认币种（PRD 无此规定）。
    """
    return {"amount": amount, "currency": currency, "verified": verified}


# --- C-23：已核对价格 ÷ 有效次数 → 数值 --------------------------------


def test_cpw_normal():
    """C-23：``actual_cpw(Price(300,"CNY",True), 3)`` 的数值为 100。

    独立依据（PRD §6.5 公式 + EVT-12）：300 ÷ 3 = 100，手算得出，未调用
    ``actual_cpw`` 生成期望。期望用 ``Decimal("100")`` 表达，只做**数值**
    比较——``Decimal("100") == Decimal("100.00")`` 成立，因此本断言不隐含
    小数位或舍入方式，不侵占 Q-CPW-1/2；亦不断言 ``currency``（Q-CPW-3）。
    """
    from app.core.wear_stats import actual_cpw

    result = actual_cpw(_price(300, "CNY", True), 3)

    assert result.value == Decimal("100")


# --- C-24：不可计算的三种输入 ------------------------------------------


@pytest.mark.parametrize(
    ("price", "wear_count"),
    [
        pytest.param(None, 3, id="price-unknown"),
        pytest.param(_price(300, "CNY", False), 3, id="price-unverified"),
        pytest.param(_price(300, "CNY", True), 0, id="zero-wear-count"),
    ],
)
def test_cpw_unavailable(price, wear_count):
    """C-24：价格未知 / 未核对 / 次数为 0 → ``value is None`` 且拒绝理由非空。

    独立依据（PRD §6.5 与 EVT-13）：PRD 原文是“**价格未核对或次数为 0**
    时显示‘暂不可计算’”，EVT-13 的禁止行为是“猜价格/除零”。由此逐条推出：

    - ``price-unknown``：``None`` 表示没有价格 → 不可计算；
    - ``price-unverified``：价格存在但 ``verified=False``，PRD 明确“未核对”
      不得参与计算（即使金额是 300）；
    - ``zero-wear-count``：次数为 0 → 不可计算，且**不得**出现
      ``ZeroDivisionError``。

    断言全部在 ``actual_cpw`` 返回之后执行：能到达断言即证明没有抛异常
    （``zero-wear-count`` 尤其如此）。理由的具体措辞未冻结（Q-CPW 未列），
    因此只断言“非空”，不断言文案。
    """
    from app.core.wear_stats import actual_cpw

    result = actual_cpw(price, wear_count)

    assert result.value is None
    assert result.reason
