"""T1.2 候选集拆分（MVD D6，PRD v2 §3.2）。

正常候选 = confirmed + active + 当前地点 + available + 未删除。
待洗单列；其他一律排除，且待洗绝不混入正常候选。
"""

from datetime import datetime, timezone

import pytest

from app.core.candidates import (
    CandidateSet,
    build_candidate_set,
)
from app.core.models import (
    Category,
    ConfirmationStatus,
    Garment,
    OwnershipStatus,
    WashStatus,
)

LOC = "loc-current"


def _g(garment_id, **overrides):
    fields = dict(
        id=garment_id,
        user_id="u-1",
        name=f"衣物-{garment_id}",
        category=Category.TOP,
        location_id=LOC,
        wash_status=WashStatus.AVAILABLE,
    )
    fields.update(overrides)
    return Garment(**fields)


def _ids(garments):
    return [g.id for g in garments]


def test_available_confirmed_garment_is_a_normal_candidate():
    result = build_candidate_set([_g("a")], current_location_id=LOC)

    assert isinstance(result, CandidateSet)
    assert _ids(result.normal) == ["a"]
    assert result.pending_wash == ()


def test_needs_wash_goes_to_separate_set_only():
    result = build_candidate_set(
        [_g("a"), _g("dirty", wash_status=WashStatus.NEEDS_WASH)],
        current_location_id=LOC,
    )

    assert _ids(result.normal) == ["a"]
    assert _ids(result.pending_wash) == ["dirty"]


def test_pending_wash_never_mixes_into_normal_set():
    result = build_candidate_set(
        [_g("dirty", wash_status=WashStatus.NEEDS_WASH)],
        current_location_id=LOC,
    )

    assert result.normal == ()
    assert _ids(result.pending_wash) == ["dirty"]
    assert "dirty" not in _ids(result.normal)


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"location_id": "loc-other"}, "other_location"),
        ({"confirmation_status": ConfirmationStatus.PENDING}, "unconfirmed"),
        ({"ownership_status": OwnershipStatus.DISCARDED}, "not_owned"),
        ({"ownership_status": OwnershipStatus.GIFTED}, "not_owned"),
        ({"deleted_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}, "deleted"),
    ],
)
def test_non_eligible_garments_are_excluded_with_reason(overrides, reason):
    result = build_candidate_set(
        [_g("eligible"), _g("bad", **overrides)],
        current_location_id=LOC,
    )

    assert _ids(result.normal) == ["eligible"]
    assert result.pending_wash == ()
    assert [r.garment_id for r in result.excluded] == ["bad"]
    assert result.excluded[0].reason == reason


def test_pending_wash_in_other_location_is_not_a_special_candidate():
    """待洗备选集也只放「当前地点 + 已确认 + 在册」的衣物。"""
    result = build_candidate_set(
        [
            _g(
                "dirty-elsewhere",
                location_id="loc-other",
                wash_status=WashStatus.NEEDS_WASH,
            )
        ],
        current_location_id=LOC,
    )

    assert result.pending_wash == ()
    assert result.normal == ()


def test_pending_wash_unconfirmed_is_excluded():
    result = build_candidate_set(
        [
            _g(
                "dirty-pending",
                wash_status=WashStatus.NEEDS_WASH,
                confirmation_status=ConfirmationStatus.PENDING,
            )
        ],
        current_location_id=LOC,
    )

    assert result.pending_wash == ()


def test_order_is_preserved_from_input():
    garments = [_g("c"), _g("a"), _g("b")]

    result = build_candidate_set(garments, current_location_id=LOC)

    assert _ids(result.normal) == ["c", "a", "b"]


def test_empty_input_yields_empty_sets():
    result = build_candidate_set([], current_location_id=LOC)

    assert result.normal == ()
    assert result.pending_wash == ()
    assert result.excluded == ()


def test_normal_candidate_ids_helper_matches_normal_set():
    result = build_candidate_set(
        [_g("a"), _g("dirty", wash_status=WashStatus.NEEDS_WASH)],
        current_location_id=LOC,
    )

    assert result.normal_ids == frozenset({"a"})
    assert result.pending_wash_ids == frozenset({"dirty"})


def test_current_location_is_required():
    with pytest.raises(ValueError):
        build_candidate_set([_g("a")], current_location_id="")
