"""T1.6 CPW（MVD §6.2）。

价格以分存储；CPW 用 Decimal、ROUND_HALF_UP、两位小数；不引入浮点。
无价 → no_price；0 次 → no_wear；两者都不给数值。
"""

from decimal import Decimal

import pytest

from app.core.cpw import CpwResult, compute_cpw


def test_basic_cpw_is_price_divided_by_wear_days():
    result = compute_cpw(price_cents=30000, wear_days=4)

    assert isinstance(result, CpwResult)
    assert result.status == "ok"
    assert result.value == Decimal("75.00")
    assert result.reason is None


def test_rounding_is_half_up_two_places():
    # 10000 分 / 3 天 = 33.333… → 33.33
    assert compute_cpw(10000, 3).value == Decimal("33.33")
    # 10001 分 / 2 天 = 50.005 元 → 50.01（半入）
    assert compute_cpw(10001, 2).value == Decimal("50.01")


def test_rounding_half_up_not_bankers():
    # 1000 分 / 8 天 = 1.25 → 元值 1.25，逐位验证 banker's 不会出现差异
    assert compute_cpw(1000, 8).value == Decimal("1.25")
    # 元值 0.125 的情形：105 分 / 8 天 = 13.125 分 = 0.13125 元 → 0.13
    assert compute_cpw(105, 8).value == Decimal("0.13")
    # 元值恰好 0.005 的边界：1 分 / 2 天 = 0.005 元 → 0.01（HALF_UP）
    assert compute_cpw(1, 2).value == Decimal("0.01")


def test_no_price_returns_unavailable_without_value():
    result = compute_cpw(price_cents=None, wear_days=3)

    assert result.status == "unavailable"
    assert result.reason == "no_price"
    assert result.value is None


def test_zero_wear_days_returns_unavailable_without_value():
    result = compute_cpw(price_cents=10000, wear_days=0)

    assert result.status == "unavailable"
    assert result.reason == "no_wear"
    assert result.value is None


def test_no_price_takes_precedence_over_no_wear():
    result = compute_cpw(price_cents=None, wear_days=0)

    assert result.reason == "no_price"


def test_value_is_decimal_not_float():
    result = compute_cpw(price_cents=2999, wear_days=3)

    assert isinstance(result.value, Decimal)


def test_negative_wear_days_rejected():
    with pytest.raises(ValueError):
        compute_cpw(price_cents=100, wear_days=-1)


def test_negative_price_rejected():
    with pytest.raises(ValueError):
        compute_cpw(price_cents=-1, wear_days=1)


def test_float_price_rejected():
    with pytest.raises(ValueError):
        compute_cpw(price_cents=100.5, wear_days=1)  # type: ignore[arg-type]


def test_bool_price_rejected():
    with pytest.raises(ValueError):
        compute_cpw(price_cents=True, wear_days=1)  # type: ignore[arg-type]


def test_display_string_has_two_decimals():
    assert compute_cpw(30000, 4).as_display() == "75.00"
    assert compute_cpw(None, 4).as_display() is None
