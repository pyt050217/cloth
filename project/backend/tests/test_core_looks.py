"""T1.3 Look 结构与 ID 白名单（MVD R2 / R3 / D7）。

- 结构：上衣+下装+鞋，或连衣裙+鞋。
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
    candidates = {"top-1": Category.TOP}

    note = compute_insufficient_note(candidates)

    assert note is not None
    assert note.startswith(INSUFFICIENT_NOTE_PREFIX)
    assert "下装" in note
    assert "鞋" in note


def test_complete_candidates_need_no_note():
    assert compute_insufficient_note(CANDIDATES) is None


def test_dress_plus_shoes_means_no_note():
    candidates = {"dress-1": Category.DRESS, "shoes-1": Category.SHOES}

    assert compute_insufficient_note(candidates) is None


def test_dress_without_shoes_is_reported():
    note = compute_insufficient_note({"dress-1": Category.DRESS})

    assert note is not None and "鞋" in note


def test_all_missing_names_all_four_categories():
    note = compute_insufficient_note({})

    assert note is not None
    for label in ("上衣", "下装", "连衣裙", "鞋"):
        assert label in note
