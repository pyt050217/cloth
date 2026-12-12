"""T1.3 Look 结构与 ID 白名单（MVD R2 / R3 / D15 / D23）。

- 结构（D23，2026-12-12 起鞋子可选）：上衣+下装（+可选鞋），或连衣裙（+可选鞋）。
- 任一 ID 不在候选集 → **整份拒绝**，返回违规 ID 与套序号。
- 代码里不得存在「过滤非法 ID 后继续」的返回形态。
- 缺项由规则引擎在调用前算出，写入 insufficient_note。
"""

import pytest

from app.core.looks import (
    INSUFFICIENT_NOTE_PREFIX,
    LookViolation,
    compute_insufficient_note,
    parse_looks,
)
from app.core.models import Category

CANDIDATES = {
    "top-1": Category.TOP,
    "top-2": Category.TOP,
    "bottom-1": Category.BOTTOM,
    "dress-1": Category.DRESS,
    "shoes-1": Category.SHOES,
}


def _raw(*entries):
    """entries: (类别, ID) 列表，生成模型返回的原始 Look 列表。"""
    return [{"items": [{"category": c, "garment_id": i} for c, i in entries]}]


def test_top_bottom_shoes_is_a_valid_look():
    looks = parse_looks(
        _raw((Category.TOP, "top-1"), (Category.BOTTOM, "bottom-1"), (Category.SHOES, "shoes-1")),
        CANDIDATES,
    )

    assert [item.garment_id for item in looks[0].items] == [
        "top-1",
        "bottom-1",
        "shoes-1",
    ]


def test_dress_and_shoes_is_a_valid_look():
    looks = parse_looks(
        _raw((Category.DRESS, "dress-1"), (Category.SHOES, "shoes-1")),
        CANDIDATES,
    )

    assert len(looks) == 1


def test_out_of_set_id_rejects_the_whole_result():
    raw = _raw(
        (Category.TOP, "top-1"),
        (Category.BOTTOM, "bottom-1"),
        (Category.SHOES, "not-in-wardrobe"),
    )

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    violation = exc.value
    assert violation.look_index == 0
    assert violation.garment_ids == ("not-in-wardrobe",)
    assert violation.reason == "out_of_candidate_set"


def test_one_bad_id_in_second_look_rejects_all_looks():
    raw = _raw(
        (Category.TOP, "top-1"), (Category.BOTTOM, "bottom-1"), (Category.SHOES, "shoes-1")
    ) + _raw(
        (Category.DRESS, "dress-1"), (Category.SHOES, "ghost")
    )

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    assert exc.value.look_index == 1


def test_no_filter_and_continue_behaviour_exists():
    """违规时必须抛错，不能返回「过滤后的合法子集」。"""
    raw = _raw(
        (Category.TOP, "top-1"), (Category.BOTTOM, "bottom-1"), (Category.SHOES, "ghost")
    )

    with pytest.raises(LookViolation):
        parse_looks(raw, CANDIDATES)


def test_category_must_match_candidate_category():
    raw = _raw(
        (Category.TOP, "bottom-1"), (Category.BOTTOM, "bottom-1"), (Category.SHOES, "shoes-1")
    )

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    assert exc.value.reason == "category_mismatch"
    assert exc.value.garment_ids == ("bottom-1",)


def test_incomplete_structure_is_rejected():
    raw = _raw((Category.TOP, "top-1"), (Category.SHOES, "shoes-1"))

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    assert exc.value.reason == "incomplete_look"


def test_dress_with_bottom_is_rejected():
    raw = _raw(
        (Category.DRESS, "dress-1"),
        (Category.BOTTOM, "bottom-1"),
        (Category.SHOES, "shoes-1"),
    )

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    assert exc.value.reason == "invalid_structure"


def test_duplicate_garment_in_one_look_is_rejected():
    raw = _raw(
        (Category.TOP, "top-1"), (Category.TOP, "top-1"), (Category.SHOES, "shoes-1")
    )

    with pytest.raises(LookViolation) as exc:
        parse_looks(raw, CANDIDATES)

    assert exc.value.reason == "duplicate_garment"


def test_more_than_three_looks_is_rejected():
    one = _raw((Category.DRESS, "dress-1"), (Category.SHOES, "shoes-1"))[0]

    with pytest.raises(LookViolation) as exc:
        parse_looks([one] * 4, CANDIDATES)

    assert exc.value.reason == "too_many_looks"


def test_empty_look_list_is_rejected():
    with pytest.raises(LookViolation) as exc:
        parse_looks([], CANDIDATES)

    assert exc.value.reason == "no_looks"


def test_malformed_item_shape_is_rejected():
    with pytest.raises(LookViolation) as exc:
        parse_looks([{"items": [{"category": "top"}]}], CANDIDATES)

    assert exc.value.reason == "malformed_response"


# ---- 缺项说明 ----


def test_missing_categories_are_named_in_insufficient_note():
    """只有上衣：分体路线缺下装；鞋不是缺项（D23 鞋子可选）。"""
    candidates = {"top-1": Category.TOP}

    note = compute_insufficient_note(candidates)

    assert note is not None
    assert note.startswith(INSUFFICIENT_NOTE_PREFIX)
    assert "下装" in note
    assert "鞋" not in note


def test_complete_separates_route_does_not_mention_dress():
    """分体路线完整时，没有连衣裙也不算缺项（OR 逻辑）。"""
    candidates = {
        "top-1": Category.TOP,
        "bottom-1": Category.BOTTOM,
        "shoes-1": Category.SHOES,
    }

    assert compute_insufficient_note(candidates) is None


def test_complete_dress_route_does_not_mention_top_or_bottom():
    """连衣裙路线完整时，没有上衣和下装也不算缺项（OR 逻辑）。"""
    candidates = {"dress-1": Category.DRESS, "shoes-1": Category.SHOES}

    assert compute_insufficient_note(candidates) is None


def test_both_routes_incomplete_names_each_route_separately():
    """两条路线都不完整：分别在各自路线下说缺什么，不合并成同一组必需品类。"""
    # 只有上衣：分体路线缺下装，连衣裙路线缺连衣裙。
    candidates = {"top-1": Category.TOP}

    note = compute_insufficient_note(candidates)

    assert note is not None
    separates, dress = note.split("；连衣裙路线")
    assert "下装" in separates
    assert "上衣" not in separates
    assert "鞋" not in note
    assert "连衣裙" in dress
    # 不得把品类当成同一组必需项。
    required_part = note.split("；")[0]
    assert "连衣裙" not in required_part


def test_only_dress_present_reports_both_routes():
    """只有连衣裙：分体路线缺上衣/下装；连衣裙路线本已成立，不提示缺鞋。"""
    candidates = {"dress-1": Category.DRESS}

    # 连衣裙路线「连衣裙（+可选鞋）」成立 → 不应报缺项。
    assert compute_insufficient_note(candidates) is None


def test_empty_candidates_name_both_routes_separately():
    note = compute_insufficient_note({})

    assert note is not None
    separates, dress = note.split("；连衣裙路线")
    assert "上衣" in separates and "下装" in separates
    assert "鞋" not in note
    assert "连衣裙" not in separates
    assert "连衣裙" in dress


# ---- D23（2026-12-12）：鞋子可选 ----


@pytest.mark.parametrize(
    "entries",
    [
        ((Category.TOP, "top-1"), (Category.BOTTOM, "bottom-1")),
        (
            (Category.TOP, "top-1"),
            (Category.BOTTOM, "bottom-1"),
            (Category.SHOES, "shoes-1"),
        ),
        ((Category.DRESS, "dress-1"),),
        ((Category.DRESS, "dress-1"), (Category.SHOES, "shoes-1")),
    ],
)
def test_legal_looks_without_requiring_shoes(entries):
    """上衣+下装、连衣裙均可成立；鞋可有可无。"""
    looks = parse_looks(_raw(*entries), CANDIDATES)

    assert len(looks) == 1
    assert {item.category for item in looks[0].items} == {c for c, _ in entries}


@pytest.mark.parametrize(
    "entries, reason",
    [
        (((Category.TOP, "top-1"),), "incomplete_look"),  # 只有上衣
        (((Category.BOTTOM, "bottom-1"),), "incomplete_look"),  # 只有下装
        (((Category.SHOES, "shoes-1"),), "invalid_structure"),  # 只有鞋
        # 连衣裙 + 上衣：混搭两条路线，拒绝。
        (
            ((Category.DRESS, "dress-1"), (Category.TOP, "top-1")),
            "invalid_structure",
        ),
        # 上衣 + 下装 + 连衣裙：同样混搭。
        (
            (
                (Category.TOP, "top-1"),
                (Category.BOTTOM, "bottom-1"),
                (Category.DRESS, "dress-1"),
            ),
            "invalid_structure",
        ),
    ],
)
def test_illegal_looks_are_rejected(entries, reason):
    with pytest.raises(LookViolation) as exc:
        parse_looks(_raw(*entries), CANDIDATES)

    assert exc.value.reason == reason


def test_shoes_are_not_reported_as_a_missing_category():
    """没有鞋也能生成合法穿搭，缺项说明不得把鞋列为必需。"""
    candidates = {"top-1": Category.TOP, "bottom-1": Category.BOTTOM}

    assert compute_insufficient_note(candidates) is None


def test_dress_alone_needs_no_shoes_or_top_or_bottom():
    assert compute_insufficient_note({"dress-1": Category.DRESS}) is None
