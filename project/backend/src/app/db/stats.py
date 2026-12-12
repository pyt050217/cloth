"""穿着统计与 CPW 汇总（第三轮）。

次数与 CPW 一律由 `core.wear` 与 `core.cpw` **重算**，不读任何增量计数器：

- `wear_days` = `core.wear.count_wear_days`（按自然日去重）；
- 最后穿着日期 = 含该衣物的有效事件里最大的 `beijing_date`；
- `cpw` = `core.cpw.compute_cpw(price_cents, wear_days)`。

不可算时给出明确原因（`no_price` / `no_wear`），绝不返回 0 或伪造数值。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import psycopg

from app.core.cpw import CpwResult, compute_cpw
from app.core.models import Garment
from app.core.wear import count_wear_days
from app.db.garments import list_garments
from app.db.wears import list_events


@dataclass(frozen=True)
class GarmentStats:
    garment: Garment
    wear_days: int
    last_worn: date | None
    cpw: CpwResult


def _last_worn(garment_id: str, events) -> date | None:
    days = [
        event.beijing_date
        for event in events
        if event.status == "confirmed"
        and any(item.garment_id == garment_id for item in event.items)
    ]
    return max(days) if days else None


def garment_stats(
    conn: psycopg.Connection, *, user_id: str
) -> list[GarmentStats]:
    """当前用户全部未删除衣物的统计（含从未穿着/无价格的衣物）。"""
    garments = list_garments(conn, user_id=user_id)
    events = list_events(conn, user_id=user_id)

    stats: list[GarmentStats] = []
    for garment in garments:
        days = count_wear_days(garment.id, events)
        stats.append(
            GarmentStats(
                garment=garment,
                wear_days=days,
                last_worn=_last_worn(garment.id, events),
                cpw=compute_cpw(garment.price_cents, days),
            )
        )
    return stats


__all__ = ["GarmentStats", "garment_stats"]
