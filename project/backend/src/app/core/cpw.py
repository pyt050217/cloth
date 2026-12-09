"""CPW（MVD §6.2）。

`CPW = 已核对购买价格 ÷ wear_days`，价格以分存储，结果用 Decimal、
ROUND_HALF_UP、两位小数；不可算时返回原因、不给数值。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

_CENTS_PER_YUAN = Decimal(100)
_TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class CpwResult:
    """`status="ok"` 时 `value` 为 Decimal；否则 `value is None` 并给 `reason`。"""

    status: str
    value: Decimal | None
    reason: str | None = None

    def as_display(self) -> str | None:
        """展示用字符串：两位小数；不可算时 `None`。"""
        return None if self.value is None else f"{self.value:.2f}"


def compute_cpw(price_cents: int | None, wear_days: int) -> CpwResult:
    """计算单件衣物的每次穿着成本。

    - 价格为空 → `no_price`
    - 穿着次数为 0 → `no_wear`
    - 都不返回值；顺序上 `no_price` 优先。
    """
    if isinstance(price_cents, bool) or not isinstance(
        price_cents, (int, type(None))
    ):
        raise ValueError("price_cents 必须是整数（分）或 None")
    if price_cents is not None and price_cents < 0:
        raise ValueError("price_cents 不能为负")
    if isinstance(wear_days, bool) or not isinstance(wear_days, int):
        raise ValueError("wear_days 必须是整数")
    if wear_days < 0:
        raise ValueError("wear_days 不能为负")

    if price_cents is None:
        return CpwResult(status="unavailable", value=None, reason="no_price")
    if wear_days == 0:
        return CpwResult(status="unavailable", value=None, reason="no_wear")

    yuan = Decimal(price_cents) / _CENTS_PER_YUAN
    value = (yuan / Decimal(wear_days)).quantize(
        _TWO_PLACES, rounding=ROUND_HALF_UP
    )
    return CpwResult(status="ok", value=value, reason=None)
