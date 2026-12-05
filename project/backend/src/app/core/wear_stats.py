"""实际 CPW 计算（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.7（C-23、C-24）；PRD §6.5。
V1 只计算**单件衣物**（X-3）；精度、舍入、结果币种与折扣口径未冻结
（Q-CPW-1/2/3/5），不得自行决定。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping


@dataclass(frozen=True)
class Price:
    """价格输入：金额、币种与是否已核对（PRD §6.1 ``ClothingPrice``）。"""

    amount: Decimal
    currency: str
    verified: bool


@dataclass(frozen=True)
class CpwResult:
    """CPW 结果；不可计算时 ``value is None`` 且 ``reason`` 非空。

    ``currency`` 是否属结果契约**尚未冻结**（Q-CPW-3）。
    """

    value: Decimal | None
    currency: str | None = None
    reason: str | None = None


def actual_cpw(
    price: Price | Mapping[str, Any] | None, wear_count: int
) -> CpwResult:
    """按“已核对价格 ÷ 有效 confirmed Event 次数”计算单件 CPW。"""
    raise NotImplementedError("core.wear_stats.actual_cpw 尚未实现")
