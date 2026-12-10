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
    """两条路线都不完整：分别在各自路线下说缺什么，不合并成四个必需品类。"""
    candidates = {"top-1": Category.TOP, "dress-1": Category.DRESS}

    note = compute_insufficient_note(candidates)

    assert note is not None
    # 分体路线缺下装和鞋；连衣裙路线缺鞋。
    separates, dress = note.split("；连衣裙路线")
    assert "下装" in separates and "鞋" in separates
    assert "上衣" not in separates
    assert "鞋" in dress
    # 不得把四个品类当成同一组必需项。
    required_part = note.split("；")[0]
    assert "连衣裙" not in required_part


def test_only_dress_present_reports_both_routes():
    """只有连衣裙：分体路线缺上衣/下装/鞋，连衣裙路线缺鞋，分别列出。"""
    candidates = {"dress-1": Category.DRESS}

    note = compute_insufficient_note(candidates)

    assert note is not None
    separates, dress = note.split("；连衣裙路线")
    assert "上衣" in separates and "下装" in separates and "鞋" in separates
    assert "鞋" in dress


def test_empty_candidates_name_both_routes_separately():
    note = compute_insufficient_note({})

    assert note is not None
    separates, dress = note.split("；连衣裙路线")
    assert "上衣" in separates and "下装" in separates and "鞋" in separates
    assert "连衣裙" not in separates
    assert "连衣裙" in dress and "鞋" in dress
