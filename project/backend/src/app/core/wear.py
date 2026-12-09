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


# ---- 撤销决策（MVD §6.3.1 / §6.3.2、R4） ----


@dataclass(frozen=True)
class GarmentStateChange:
    """撤销后某件衣物应达到的状态。

    `new_status is None` 表示衣物数据缺失或事件已撤销，调用方不得写入。
    """

    garment_id: str
    new_status: WashStatus | None
    version_bump: int
    changed: bool


def revoke_event(
    event: WearEvent,
    other_events: Iterable[WearEvent],
    garments: Mapping[str, Garment],
) -> tuple[GarmentStateChange, ...]:
    """逐件决定撤销后衣物状态，逐字对齐 MVD §6.3.1 伪代码。

    对事件内每件衣物：
    - 事件本身已撤销 → 幂等，不动作。
    - 还有其他有效事件引用该衣物 → 保持待洗，不改状态、不改版本。
    - 无其他有效事件且 `wash_state_version == chain_version_baseline`
      → 恢复到链起始状态 `wash_status_before`，版本 +1。
    - 版本已变（用户手动改过）→ 不覆盖。
    """
    others = [
        other
        for other in other_events
        if other.status == CONFIRMED and other.id != event.id
    ]
    already_revoked = event.status != CONFIRMED

    changes: list[GarmentStateChange] = []
    for item in event.items:
        garment = garments.get(item.garment_id)

        if already_revoked or garment is None:
            changes.append(
                GarmentStateChange(
                    garment_id=item.garment_id,
                    new_status=garment.wash_status if garment else None,
                    version_bump=0,
                    changed=False,
                )
            )
            continue

        still_referenced = any(
            any(other_item.garment_id == item.garment_id for other_item in other.items)
            for other in others
        )
        if still_referenced:
            changes.append(
                GarmentStateChange(
                    garment_id=item.garment_id,
                    new_status=garment.wash_status,
                    version_bump=0,
                    changed=False,
                )
            )
            continue

        if garment.wash_state_version == item.chain_version_baseline:
            changes.append(
                GarmentStateChange(
                    garment_id=item.garment_id,
                    new_status=item.wash_status_before,
                    version_bump=1,
                    changed=True,
                )
            )
        else:
            changes.append(
                GarmentStateChange(
                    garment_id=item.garment_id,
                    new_status=garment.wash_status,
                    version_bump=0,
                    changed=False,
                )
            )

    return tuple(changes)
