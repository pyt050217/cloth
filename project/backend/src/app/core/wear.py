"""穿着计数与撤销决策（MVD R7 / R4、§6.1 / §6.3）。

两条规则独立实现、互不调用：
- 规则甲 `can_add_event` / `daily_event_limit_reached`：每天最多 3 条有效事件。
- 规则乙 `count_wear_days`：单件衣物按自然日去重。

`revoke_event` 按 MVD §6.3.1 逐件决定是否恢复衣物状态。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Mapping

from app.core.models import Garment, WashStatus, WearEvent

DAILY_EVENT_LIMIT = 3

CONFIRMED = "confirmed"


def _confirmed_on(events: Iterable[WearEvent], day: date) -> list[WearEvent]:
    return [
        event
        for event in events
        if event.status == CONFIRMED and event.beijing_date == day
    ]


# ---- 规则甲 ----


def daily_event_limit_reached(events: Iterable[WearEvent], day: date) -> bool:
    """当天是否已达到 3 条有效事件（规则甲）。"""
    return len(_confirmed_on(events, day)) >= DAILY_EVENT_LIMIT


def can_add_event(events: Iterable[WearEvent], day: date) -> bool:
    """当天还能否新增一条有效事件（与 `daily_event_limit_reached` 互斥）。"""
    return len(_confirmed_on(events, day)) < DAILY_EVENT_LIMIT


# ---- 规则乙 ----


def count_wear_days(garment_id: str, events: Iterable[WearEvent]) -> int:
    """单件衣物的穿着次数 = 含该衣物的有效事件覆盖的不同自然日数。"""
    days = {
        event.beijing_date
        for event in events
        if event.status == CONFIRMED
        and any(item.garment_id == garment_id for item in event.items)
    }
    return len(days)


def count_wear_days_per_garment(events: Iterable[WearEvent]) -> dict[str, int]:
    """一次算出全部衣物的 wear_days（仍按自然日去重）。"""
    materialized = list(events)
    garment_ids = {
        item.garment_id
        for event in materialized
        if event.status == CONFIRMED
        for item in event.items
    }
    return {gid: count_wear_days(gid, materialized) for gid in sorted(garment_ids)}


# ---- 撤销决策（T1.5 实现） ----


@dataclass(frozen=True)
class GarmentStateChange:
    """撤销后某件衣物应达到的状态。"""

    garment_id: str
    new_status: WashStatus
    version_bump: int
    changed: bool


def revoke_event(
    event: WearEvent,
    other_events: Iterable[WearEvent],
    garments: Mapping[str, Garment],
) -> tuple[GarmentStateChange, ...]:
    raise NotImplementedError("T1.5")
