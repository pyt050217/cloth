"""购衣分析 Core（`app.core.advisor`，D29）。

纯函数：不碰网络/数据库。覆盖类别派生（裤子/裙子）、画像分布、
基础色缺失与建议校验（非法类别/保暖/版型/优先级/重复、整份拒绝）。
"""

from __future__ import annotations

import pytest

from app.core.advisor import (
    ADVISOR_CATEGORIES,
    AdvisorViolation,
    analyze,
    advisor_category,
    parse_suggestions,
)
from app.core.models import Category, Garment


def _g(category, name="衣物", color=None, warmth=None, tags=()):
    return Garment(
        id=f"{category}-{name}-{color}-{warmth}",
        user_id="u",
        name=name,
        category=Category(category),
        location_id="loc",
        wash_status="available",
        color=color,
        style_tags=tuple(tags),
        warmth_level=warmth,
    )


def _suggestion(**overrides):
    data = {
        "name": "黑色短袖上衣",
        "category": "top",
        "color": "黑色",
        "warmth_level": 2,
        "fit": "常规",
        "priority": "优先补充",
        "reason": "缺少黑色上衣",
        "gap": "上衣颜色集中，缺黑色",
    }
    data.update(overrides)
    return data


# ---- 类别派生 ----


def test_bottom_with_skirt_hint_is_a_skirt():
    assert advisor_category(_g("bottom", name="白色 A 字短裙")) == "skirt"
    assert advisor_category(_g("bottom", name="半身裙")) == "skirt"
    assert advisor_category(_g("bottom", name="直筒裤")) == "trousers"
    assert advisor_category(_g("bottom", name="牛仔裤", tags=("直筒",))) == "trousers"


def test_top_shoes_dress_map_directly():
    assert advisor_category(_g("top")) == "top"
    assert advisor_category(_g("shoes")) == "shoes"
    assert advisor_category(_g("dress")) == "dress"


def test_new_categories_are_not_misreported_as_trousers():
    """迁移 007 后外套/包/配饰是独立类别，不能落进 bottom 的裤子细分。"""
    assert advisor_category(_g("outerwear")) == "outerwear"
    assert advisor_category(_g("bag")) == "bag"
    assert advisor_category(_g("accessories")) == "accessories"
    # 名称里带「裙」也不应把配饰错误归到裙子。
    assert advisor_category(_g("bag", name="裙子造型手提包")) == "bag"


# ---- 画像 ----


def test_empty_wardrobe_has_insufficient_data():
    profile = analyze([])
    assert profile.total == 0
    assert profile.has_enough_data is False
    assert profile.by_category == {}


def test_only_tops_is_insufficient_data():
    profile = analyze([_g("top", color="白色"), _g("top", color="白色")])
    assert profile.by_category == {"top": 2}
    assert profile.has_enough_data is False  # 只有一个类别


def test_mixed_wardrobe_reports_counts_and_missing_colors():
    profile = analyze(
        [
            _g("top", color="白色", warmth=2, tags=("宽松",)),
            _g("top", color="白色", warmth=2),
            _g("bottom", name="长裤", color="黑色", warmth=3),
        ]
    )
    assert profile.has_enough_data is True
    assert profile.by_category["top"] == 2
    assert profile.by_color["白色"] == 2
    assert profile.by_warmth[2] == 2
    assert profile.by_fit.get("宽松") == 1
    # 上衣有两个白色、没有黑色 → 黑色应被标记为缺失。
    assert "黑" in profile.missing_basic_colors["top"]


def test_color_is_judged_per_category():
    """上衣全白、裤子有黑：黑色在上衣类别仍算缺失。"""
    profile = analyze(
        [
            _g("top", "t", color="白色"),
            _g("bottom", "长裤", color="黑色"),
        ]
    )
    assert "黑" in profile.missing_basic_colors["top"]
    assert "黑" not in profile.missing_basic_colors.get("trousers", ["黑"])


# ---- 建议校验 ----


def _profile():
    return analyze([_g("top", color="白色"), _g("bottom", "长裤", color="黑色")])


def test_valid_suggestions_parse():
    result = parse_suggestions([_suggestion()], profile=_profile())
    assert len(result) == 1
    assert result[0].category == "top"
    assert result[0].priority == "优先补充"


def test_all_advisor_categories_are_accepted():
    raw = [
        _suggestion(category=c, name=f"建议{i}")
        for i, c in enumerate(["top", "trousers", "skirt", "shoes", "dress"])
    ]
    result = parse_suggestions(raw, profile=_profile())
    # 画像标签比建议类别多（外套/包/配饰只统计、不建议），所以按建议白名单比。
    assert {s.category for s in result} == set(ADVISOR_CATEGORIES)


def test_illegal_category_rejects_the_whole_list():
    with pytest.raises(AdvisorViolation):
        parse_suggestions(
            [_suggestion(), _suggestion(category="bottom", name="长裤")],
            profile=_profile(),
        )


@pytest.mark.parametrize("warmth", [0, 6, "2", True, None])
def test_illegal_warmth_level_is_rejected(warmth):
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(warmth_level=warmth)], profile=_profile())


def test_illegal_fit_is_rejected():
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(fit="奇装异服")], profile=_profile())


def test_illegal_priority_is_rejected():
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(priority="无所谓")], profile=_profile())


def test_missing_reason_or_gap_is_rejected():
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(reason="")], profile=_profile())
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(gap="")], profile=_profile())


def test_duplicate_suggestions_are_rejected():
    with pytest.raises(AdvisorViolation):
        parse_suggestions([_suggestion(), _suggestion()], profile=_profile())


def test_too_many_suggestions_are_rejected():
    raw = [_suggestion(name=f"建议{i}") for i in range(7)]
    with pytest.raises(AdvisorViolation):
        parse_suggestions(raw, profile=_profile())


def test_empty_list_is_accepted():
    assert parse_suggestions([], profile=_profile()) == ()


def test_fit_must_match_category():
    """「直筒鞋」这类无意义组合必须被拒绝。"""
    with pytest.raises(AdvisorViolation):
        parse_suggestions(
            [_suggestion(category="shoes", name="黑色直筒鞋", fit="直筒")],
            profile=_profile(),
        )
    # 鞋子的合法版型是「常规」。
    ok = parse_suggestions(
        [_suggestion(category="shoes", name="黑色低帮鞋", fit="常规")],
        profile=_profile(),
    )
    assert ok[0].category == "shoes"
