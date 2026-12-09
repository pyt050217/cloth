"""T1.4 规则甲（每日有效事件 ≤ 3）与规则乙（按自然日去重）。

MVD R7：两条规则必须独立实现、独立测试，不得互相调用。
MVD X1：穿着次数按天去重，一天最多计 1 次（与 PRD v2 §4.3 相反，已批准）。
"""

from datetime import date

import pytest

from app.core.models import WearEvent, WearEventItem
from app.core.wear import (
    can_add_event,
    count_wear_days,
    count_wear_days_per_garment,
    daily_event_limit_reached,
)

TODAY = date(2026, 12, 10)
YESTERDAY = date(2026, 12, 9)


def _item(garment_id, source_event="e", before="available", baseline=1):
    return WearEventItem(
        garment_id=garment_id,
        wash_status_before=before,
        wash_status_source_event=source_event,
        chain_version_baseline=baseline,
    )


def _event(event_id, day, garment_ids, status="confirmed"):
    return WearEvent(
        id=event_id,
        user_id="u-1",
        beijing_date=day,
        items=tuple(_item(g, event_id) for g in garment_ids),
        status=status,
    )


# ---- 规则甲：每日事件条数 ----


def test_two_events_on_same_day_allow_one_more():
    events = [_event(f"e{i}", TODAY, ["g1"]) for i in range(2)]

    assert can_add_event(events, TODAY) is True
    assert daily_event_limit_reached(events, TODAY) is False


def test_three_confirmed_events_reach_limit():
    events = [_event(f"e{i}", TODAY, ["g1"]) for i in range(3)]

    assert can_add_event(events, TODAY) is False
    assert daily_event_limit_reached(events, TODAY) is True


def test_daily_limit_counts_events_not_garments():
    """一条事件含 3 件衣物仍只算 1 条。"""
    events = [_event("e1", TODAY, ["g1", "g2", "g3"])]

    assert can_add_event(events, TODAY) is True


def test_daily_limit_only_counts_confirmed_events():
    events = [
        _event("e1", TODAY, ["g1"]),
        _event("e2", TODAY, ["g2"]),
        _event("e3", TODAY, ["g3"]),
        _event("e4", TODAY, ["g4"], status="draft"),
        _event("e5", TODAY, ["g5"], status="revoked"),
    ]

    # 三条 confirmed 已达到上限；draft / revoked 不影响结论。
    assert daily_event_limit_reached(events, TODAY) is True

    fewer = [e for e in events if e.id != "e3"]
    assert can_add_event(fewer, TODAY) is True


def test_daily_limit_is_per_day():
    events = [_event(f"e{i}", YESTERDAY, ["g1"]) for i in range(3)]

    assert can_add_event(events, TODAY) is True


def test_revoked_event_frees_a_slot():
    events = [
        _event("e1", TODAY, ["g1"]),
        _event("e2", TODAY, ["g2"]),
        _event("e3", TODAY, ["g3"], status="revoked"),
    ]

    assert can_add_event(events, TODAY) is True


# ---- 规则乙：按自然日去重 ----


def test_same_garment_twice_same_day_counts_once():
    events = [
        _event("e1", TODAY, ["g1"]),
        _event("e2", TODAY, ["g1"]),
    ]

    assert count_wear_days("g1", events) == 1


def test_same_garment_on_two_days_counts_twice():
    events = [
        _event("e1", YESTERDAY, ["g1"]),
        _event("e2", TODAY, ["g1"]),
    ]

    assert count_wear_days("g1", events) == 2


def test_duplicate_garment_within_one_event_counts_once():
    events = [_event("e1", TODAY, ["g1", "g1"])]

    assert count_wear_days("g1", events) == 1


def test_garment_never_worn_counts_zero():
    events = [_event("e1", TODAY, ["g2"])]

    assert count_wear_days("g1", events) == 0


def test_revoked_and_draft_events_do_not_count():
    events = [
        _event("e1", TODAY, ["g1"], status="revoked"),
        _event("e2", TODAY, ["g1"], status="draft"),
    ]

    assert count_wear_days("g1", events) == 0


def test_per_garment_map_counts_each_garment_independently():
    events = [
        _event("e1", YESTERDAY, ["g1", "g2"]),
        _event("e2", TODAY, ["g1"]),
    ]

    counts = count_wear_days_per_garment(events)

    assert counts == {"g1": 2, "g2": 1}


def test_no_events_yields_empty_map():
    assert count_wear_days_per_garment([]) == {}


# ---- 独立性（MVD R7） ----


def test_rules_do_not_call_each_other():
    import inspect

    from app.core import wear

    source_add = inspect.getsource(wear.can_add_event)
    source_count = inspect.getsource(wear.count_wear_days)

    assert "count_wear_days" not in source_add
    assert "can_add_event" not in source_count
    assert "daily_event_limit_reached" not in source_count


def test_three_events_same_garment_still_count_one_day():
    """两条规则同时成立时互不干扰。"""
    events = [_event(f"e{i}", TODAY, ["g1"]) for i in range(3)]

    assert count_wear_days("g1", events) == 1
    assert daily_event_limit_reached(events, TODAY) is True
