"""实际穿着事件读写（第三轮；MVD §6.1 R7 / §6.3 R4 / R8）。

本模块是**实际穿着**的唯一入口，与计划（`db/plans.py`）严格分离：

- 确认穿着：单事务内 advisory lock(用户,日期) → 检查每日 3 条上限 →
  插入 `wear_events`（status=confirmed）→ 逐件写链字段并置待洗 →
  插入 `wear_daily_claims`（保证同一衣物同一自然日只算一次）。
- 撤销：按 `core.wear.revoke_event` 的决策恢复衣物状态，删除当日 claim，
  事件置 revoked；重复撤销幂等。
- 查询：一次读出用户的有效事件，次数/CPW 一律由 `core.wear` 与
  `core.cpw` **重新计算**，不存增量计数器。

并发：确认用 `pg_advisory_xact_lock` 串行化同一用户同一天的事件创建；
重复提交用 `(user_id, idempotency_key)` 唯一索引兜底；同一衣物同一天
由 `wear_daily_claims` 主键兜底，数据库层保证「只计一次」。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg

from app.core.models import (
    Category,
    Garment,
    WashStatus,
    WearEvent,
    WearEventItem,
)

_UUID_TEXT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

_DAILY_LOCK_NAMESPACE = "ai-wardrobe:wear-day:"


def is_uuid(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


class DailyLimitReached(Exception):
    """当天已确认 3 条有效事件，第 4 条被拒绝（规则甲）。"""


class UnknownGarment(Exception):
    """事件引用了不属于当前用户或已删除的衣物。"""


class EventNotFound(Exception):
    """事件不存在或不属于当前用户。"""


@dataclass(frozen=True)
class ConfirmResult:
    event: WearEvent
    already_existed: bool


_EVENT_COLUMNS = (
    "id, user_id, beijing_date, status, idempotency_key"
)
_ITEM_COLUMNS = (
    "event_id, garment_id, wash_status_before, wash_status_source_event, "
    "chain_version_baseline"
)


def _event_row(row) -> WearEvent:
    return WearEvent(
        id=str(row[0]),
        user_id=str(row[1]),
        beijing_date=row[2],
        status=row[3],
        idempotency_key=row[4],
        items=(),
    )


def _item_row(row) -> WearEventItem:
    return WearEventItem(
        garment_id=str(row[1]),
        wash_status_before=WashStatus(row[2]),
        wash_status_source_event=str(row[3]),
        chain_version_baseline=row[4],
    )


def _lock_day(conn: psycopg.Connection, user_id: str, day) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "select pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"{_DAILY_LOCK_NAMESPACE}{user_id}:{day.isoformat()}",),
        )


# ---- 读取 ----


def list_events(
    conn: psycopg.Connection, *, user_id: str
) -> list[WearEvent]:
    """用户全部事件（含已撤销），附带链字段；次数计算由 core 负责。"""
    with conn.cursor() as cur:
        cur.execute(
            f"select {_EVENT_COLUMNS} from wear_events "
            "where user_id = %s order by beijing_date, created_at",
            (user_id,),
        )
        events = [_event_row(row) for row in cur.fetchall()]
        cur.execute(
            f"select {_ITEM_COLUMNS} from wear_event_items "
            "where user_id = %s order by event_id, garment_id",
            (user_id,),
        )
        grouped: dict[str, list[WearEventItem]] = {}
        for row in cur.fetchall():
            grouped.setdefault(str(row[0]), []).append(_item_row(row))
    return [
        WearEvent(
            id=event.id,
            user_id=event.user_id,
            beijing_date=event.beijing_date,
            status=event.status,
            idempotency_key=event.idempotency_key,
            items=tuple(grouped.get(event.id, ())),
        )
        for event in events
    ]


def get_event(
    conn: psycopg.Connection, *, user_id: str, event_id: str
) -> WearEvent | None:
    if not is_uuid(event_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_EVENT_COLUMNS} from wear_events "
            "where id = %s and user_id = %s",
            (event_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        event = _event_row(row)
        cur.execute(
            f"select {_ITEM_COLUMNS} from wear_event_items "
            "where event_id = %s and user_id = %s order by garment_id",
            (event_id, user_id),
        )
        items = tuple(_item_row(item) for item in cur.fetchall())
    return WearEvent(
        id=event.id,
        user_id=event.user_id,
        beijing_date=event.beijing_date,
        status=event.status,
        idempotency_key=event.idempotency_key,
        items=items,
    )


def garments_by_id(
    conn: psycopg.Connection, *, user_id: str
) -> dict[str, Garment]:
    """用户全部衣物（含软删除），用于撤销决策与状态恢复。"""
    from app.db.garments import _COLUMNS, _row_to_garment

    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from garments where user_id = %s",
            (user_id,),
        )
        return {str(row[0]): _row_to_garment(row) for row in cur.fetchall()}


def _owned_garments(
    conn: psycopg.Connection, user_id: str, garment_ids: list[str]
) -> dict[str, Garment]:
    from app.db.garments import _COLUMNS, _row_to_garment

    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from garments "
            "where user_id = %s and deleted_at is null and id = any(%s)",
            (user_id, garment_ids),
        )
        return {str(row[0]): _row_to_garment(row) for row in cur.fetchall()}


# ---- 确认穿着 ----


def confirm_wear(
    conn: psycopg.Connection,
    *,
    user_id: str,
    day,
    activity_tag: str | None,
    garment_ids: list[str],
    idempotency_key: str,
) -> ConfirmResult:
    """确认一套实际穿着。

    规则甲：当日有效事件 < 3；否则抛 `DailyLimitReached`。
    幂等：同一 `(user_id, idempotency_key)` 已存在 → 原样返回旧事件。
    规则乙：同一衣物当日已有有效事件 → 不重复占用、仍写入本事件但
    不改变其状态（`wear_daily_claims` 主键保证只计一次）。
    """
    unique_ids = list(dict.fromkeys(garment_ids))
    owned = _owned_garments(conn, user_id, unique_ids)
    if len(owned) != len(unique_ids):
        raise UnknownGarment()

    _lock_day(conn, user_id, day)

    # 幂等：先查同一 key。
    with conn.cursor() as cur:
        cur.execute(
            f"select {_EVENT_COLUMNS} from wear_events "
            "where user_id = %s and idempotency_key = %s",
            (user_id, idempotency_key),
        )
        existing = cur.fetchone()
    if existing is not None:
        event = get_event(conn, user_id=user_id, event_id=str(existing[0]))
        assert event is not None
        return ConfirmResult(event=event, already_existed=True)

    # 规则甲：当日已确认事件数。
    with conn.cursor() as cur:
        cur.execute(
            "select count(*) from wear_events "
            "where user_id = %s and beijing_date = %s and status = 'confirmed'",
            (user_id, day),
        )
        if int(cur.fetchone()[0]) >= 3:
            raise DailyLimitReached()

    with conn.cursor() as cur:
        cur.execute(
            "insert into wear_events "
            "(user_id, beijing_date, activity_tag, status, idempotency_key, "
            " confirmed_at) "
            "values (%s, %s, %s, 'confirmed', %s, now()) "
            "returning id",
            (user_id, day, activity_tag, idempotency_key),
        )
        event_id = str(cur.fetchone()[0])

        # 逐件：若该衣物当天已被另一有效事件占用（claim 存在），只插事件项、
        # 不改状态；否则按 §6.3.1 建立/沿用链并置待洗。
        for garment_id in unique_ids:
            garment = owned[garment_id]
            cur.execute(
                "select event_id, wash_status_before, wash_status_source_event, "
                "chain_version_baseline from wear_event_items i "
                "join wear_events e on e.id = i.event_id "
                "where i.user_id = %s and i.garment_id = %s and e.status = 'confirmed' "
                "limit 1",
                (user_id, garment_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                # 已在同一条 needs_wash 链上：沿用链字段，不改状态。
                wash_before = WashStatus(prior[1])
                source_event = str(prior[2])
                baseline = prior[3]
            elif garment.wash_status is WashStatus.AVAILABLE:
                wash_before = WashStatus.AVAILABLE
                source_event = event_id
                baseline = garment.wash_state_version + 1
                cur.execute(
                    "update garments set wash_status = 'needs_wash', "
                    "wash_state_version = wash_state_version + 1 "
                    "where id = %s and user_id = %s",
                    (garment_id, user_id),
                )
            else:
                # 衣物当前已是 needs_wash（用户手动置的、无有效事件链）：
                # 以当前状态作为链起始，不重复 +1。
                wash_before = garment.wash_status
                source_event = event_id
                baseline = garment.wash_state_version
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " wash_status_source_event, chain_version_baseline) "
                "values (%s, %s, %s, %s, %s, %s)",
                (
                    user_id,
                    event_id,
                    garment_id,
                    str(wash_before),
                    source_event,
                    baseline,
                ),
            )
            # 当日去重：冲突说明该衣物今天已计入，忽略即可（仍保留事件项）。
            cur.execute(
                "insert into wear_daily_claims "
                "(user_id, garment_id, beijing_date, event_id) "
                "values (%s, %s, %s, %s) on conflict do nothing",
                (user_id, garment_id, day, event_id),
            )

    event = get_event(conn, user_id=user_id, event_id=event_id)
    assert event is not None
    return ConfirmResult(event=event, already_existed=False)


# ---- 撤销 ----


def revoke_event(
    conn: psycopg.Connection, *, user_id: str, event_id: str
) -> WearEvent | None:
    """撤销一条实际穿着（R4 协议 + 幂等）。

    返回撤销后的事件；不存在/不属于该用户 → `None`。
    重复撤销：事件已是 revoked → 原样返回，不改次数、不改状态。
    """
    from app.core.wear import revoke_event as decide_revocations

    event = get_event(conn, user_id=user_id, event_id=event_id)
    if event is None:
        return None
    if event.status != "confirmed":
        return event

    garments = garments_by_id(conn, user_id=user_id)
    others = [
        other
        for other in list_events(conn, user_id=user_id)
        if other.id != event.id
    ]
    changes = decide_revocations(event, others, garments)

    with conn.cursor() as cur:
        cur.execute(
            "update wear_events set status = 'revoked', revoked_at = now() "
            "where id = %s and user_id = %s and status = 'confirmed'",
            (event_id, user_id),
        )
        for change in changes:
            if not change.changed:
                continue
            cur.execute(
                "update garments set wash_status = %s, "
                "wash_state_version = wash_state_version + %s "
                "where id = %s and user_id = %s",
                (str(change.new_status), change.version_bump, change.garment_id, user_id),
            )
        # 释放当日去重名额，使该衣物当天可被另一有效事件重新计入。
        cur.execute(
            "delete from wear_daily_claims where event_id = %s and user_id = %s",
            (event_id, user_id),
        )
    return get_event(conn, user_id=user_id, event_id=event_id)


__all__ = [
    "ConfirmResult",
    "DailyLimitReached",
    "EventNotFound",
    "UnknownGarment",
    "confirm_wear",
    "garments_by_id",
    "get_event",
    "is_uuid",
    "list_events",
    "revoke_event",
]
