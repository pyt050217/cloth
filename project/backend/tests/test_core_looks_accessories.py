"""穿搭结构规则：新品类（外套 / 包 / 配饰）作为附加单品。

原有两条路线保持不变；新品类只能「附加」，不能单独构成一套。
"""

from __future__ import annotations

import pytest

from app.core.looks import LookViolation, parse_looks
from app.core.models import Category

ids = {
    "top": Category.TOP,
    "bottom": Category.BOTTOM,
    "dress": Category.DRESS,
    "shoes": Category.SHOES,
    "outerwear": Category.OUTERWEAR,
    "bag": Category.BAG,
    "accessories": Category.ACCESSORIES,
}


def _look(*names: str) -> dict:
    return {
        "items": [
            {"garment_id": f"g{i}", "category": ids[name].value}
            for i, name in enumerate(names)
        ],
        "reason": "r",
    }


def _candidates(*names: str) -> dict[str, Category]:
    return {f"g{i}": ids[name] for i, name in enumerate(names)}


def _parse(*names: str):
    return parse_looks([_look(*names)], _candidates(*names))


@pytest.mark.parametrize(
    "names",
    [
        ("top", "bottom"),
        ("top", "bottom", "shoes"),
        ("dress",),
        ("dress", "shoes"),
        ("top", "bottom", "outerwear"),
        ("top", "bottom", "bag"),
        ("top", "bottom", "accessories"),
        ("top", "bottom", "shoes", "outerwear", "bag", "accessories"),
        ("dress", "shoes", "outerwear", "bag"),
    ],
)
def test_accessories_can_be_added_to_both_routes(names):
    assert len(_parse(*names)) == 1


@pytest.mark.parametrize(
    "names",
    [
        ("top",),
        ("bottom",),
        ("shoes",),
        ("outerwear",),
        ("bag",),
        ("accessories",),
        ("bag", "accessories"),
        ("dress", "top"),
        ("dress", "bottom"),
    ],
)
def test_accessories_alone_or_mixed_routes_are_rejected(names):
    with pytest.raises(LookViolation):
        _parse(*names)


@pytest.mark.parametrize("extra", ["shoes", "outerwear", "bag", "accessories"])
def test_repeating_the_same_accessory_category_is_rejected(extra):
    with pytest.raises(LookViolation):
        _parse("top", "bottom", extra, extra)


def test_outerwear_does_not_replace_a_top():
    """外套是附加单品，不能替代上衣。"""
    with pytest.raises(LookViolation):
        _parse("outerwear", "bottom")
