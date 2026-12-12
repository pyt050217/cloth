"""每日穿搭计划读写（第三轮 Daily Outfit）。

`outfit_plans` 代表**计划穿着**，与 `wear_events`（实际穿着）严格分离：
保存计划不产生穿着次数、不影响 CPW、不改衣物洗涤状态。

规则（MVD §6.1 规则甲）：
- 同一用户同一天最多 3 套计划；名额由数据库触发器分配（`plan_slot`）。
- 计划不占「有效穿着事件」名额——那是确认穿着时才计数的东西。
- 删除计划不影响任何历史穿着记录。

所有查询都带 `user_id`；别人的、不存在的、格式不对的一律表示「不存在」。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import psycopg

from app.core.models import Category, Look, LookItem

_UUID_TEXT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

DAILY_PLAN_LIMIT = 3


def is_uuid(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


class PlanLimitReached(Exception):
    """当天已有 3 套计划，不能再新增。"""


class UnknownPlanItem(Exception):
    """计划里引用了不属于当前用户、或已删除的衣物。"""


class UnknownLocation(Exception):
    """地点不存在或不属于当前用户。"""


@dataclass(frozen=True)
class Plan:
    id: str
    user_id: str
    location_id: str
    activity_tag: str
    reason: str | None
    plan_date: date
    plan_slot: int
    items: tuple[LookItem, ...]
    created_at: object

    def as_look(self) -> Look:
        return Look(items=self.items, reason=self.reason)


_PLAN_COLUMNS = (
    "id, user_id, location_id, activity_tag, reason, plan_date, plan_slot, created_at"
)


def _plan_row(row) -> Plan:
    return Plan(
        id=str(row[0]),
        user_id=str(row[1]),
        location_id=str(row[2]),
        activity_tag=row[3],
        reason=row[4],
        plan_date=row[5],
        plan_slot=row[6],
        items=(),
        created_at=row[7],
    )


def _items(conn, user_id: str, plan_ids: list[str]) -> dict[str, tuple[LookItem, ...]]:
    if not plan_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "select i.plan_id, i.garment_id, g.category "
            "from outfit_plan_items i "
            "join garments g on g.id = i.garment_id and g.user_id = i.user_id "
            "where i.user_id = %s and i.plan_id = any(%s) "
            "order by i.position, i.garment_id",
            (user_id, plan_ids),
        )
        grouped: dict[str, list[LookItem]] = {}
        for plan_id, garment_id, category in cur.fetchall():
            grouped.setdefault(str(plan_id), []).append(
                LookItem(garment_id=str(garment_id), category=Category(category))
            )
    return {key: tuple(values) for key, values in grouped.items()}


def _garments_owned(conn, user_id: str, garment_ids: list[str]) -> dict[str, Category]:
    if not garment_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "select id, category from garments "
            "where user_id = %s and deleted_at is null and id = any(%s)",
            (user_id, garment_ids),
        )
        return {str(row[0]): Category(row[1]) for row in cur.fetchall()}


def _location_owned(conn, user_id: str, location_id: str) -> bool:
    if not is_uuid(location_id):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "select 1 from locations "
            "where id = %s and user_id = %s and deleted_at is null",
            (location_id, user_id),
        )
        return cur.fetchone() is not None


def list_plans(
    conn: psycopg.Connection, *, user_id: str, day: date
) -> list[Plan]:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_PLAN_COLUMNS} from outfit_plans "
            "where user_id = %s and plan_date = %s order by plan_slot",
            (user_id, day),
        )
        plans = [_plan_row(row) for row in cur.fetchall()]
    items = _items(conn, user_id, [plan.id for plan in plans])
    return [
        Plan(**{**plan.__dict__, "items": items.get(plan.id, ())}) for plan in plans
    ]


def get_plan(
    conn: psycopg.Connection, *, user_id: str, plan_id: str
) -> Plan | None:
    if not is_uuid(plan_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_PLAN_COLUMNS} from outfit_plans "
            "where id = %s and user_id = %s",
            (plan_id, user_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    plan = _plan_row(row)
    items = _items(conn, user_id, [plan.id])
    return Plan(**{**plan.__dict__, "items": items.get(plan.id, ())})


def create_plan(
    conn: psycopg.Connection,
    *,
    user_id: str,
    day: date,
    location_id: str,
    activity_tag: str,
    garment_ids: list[str],
    reason: str | None = None,
) -> Plan:
    """新建一套计划。第 4 套抛 `PlanLimitReached`（由 DB 触发器保证）。"""
    if not _location_owned(conn, user_id, location_id):
        raise UnknownLocation(location_id)
    owned = _garments_owned(conn, user_id, garment_ids)
    if len(owned) != len(set(garment_ids)):
        raise UnknownPlanItem()

    # 用 SAVEPOINT 包住插入：触发器拒绝第 4 套时只回滚这一段，
    # 调用方的事务（以及后续查询）仍然可用。
    with conn.cursor() as cur:
        try:
            cur.execute("savepoint create_plan")
            cur.execute(
                "insert into outfit_plans "
                "(user_id, location_id, activity_tag, reason, plan_date) "
                "values (%s, %s, %s, %s, %s) "
                f"returning {_PLAN_COLUMNS}",
                (user_id, location_id, activity_tag, reason, day),
            )
            plan = _plan_row(cur.fetchone())
            for position, garment_id in enumerate(dict.fromkeys(garment_ids)):
                cur.execute(
                    "insert into outfit_plan_items "
                    "(user_id, plan_id, garment_id, position) "
                    "values (%s, %s, %s, %s)",
                    (user_id, plan.id, garment_id, position),
                )
            cur.execute("release savepoint create_plan")
        except psycopg.errors.CheckViolation:
            cur.execute("rollback to savepoint create_plan")
            raise PlanLimitReached() from None

    items = _items(conn, user_id, [plan.id])
    return Plan(**{**plan.__dict__, "items": items.get(plan.id, ())})


def replace_plan_items(
    conn: psycopg.Connection,
    *,
    user_id: str,
    plan_id: str,
    garment_ids: list[str],
    reason: str | None = None,
    activity_tag: str | None = None,
) -> Plan | None:
    """整体替换一套计划的衣物（编辑/替换单品）。

    **不影响**任何已确认的 `wear_events`：实际穿着是另一张表，
    编辑计划永远不会改动历史次数或衣物状态。
    """
    plan = get_plan(conn, user_id=user_id, plan_id=plan_id)
    if plan is None:
        return None

    owned = _garments_owned(conn, user_id, garment_ids)
    if len(owned) != len(set(garment_ids)):
        raise UnknownPlanItem()

    with conn.cursor() as cur:
        cur.execute(
            "delete from outfit_plan_items where plan_id = %s and user_id = %s",
            (plan_id, user_id),
        )
        for position, garment_id in enumerate(dict.fromkeys(garment_ids)):
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) "
                "values (%s, %s, %s, %s)",
                (user_id, plan_id, garment_id, position),
            )
        assignments = ["reason = %s"]
        params: list[object] = [reason]
        if activity_tag is not None:
            assignments.append("activity_tag = %s")
            params.append(activity_tag)
        params.extend([plan_id, user_id])
        cur.execute(
            f"update outfit_plans set {', '.join(assignments)} "
            "where id = %s and user_id = %s",
            params,
        )
    return get_plan(conn, user_id=user_id, plan_id=plan_id)


def delete_plan(
    conn: psycopg.Connection, *, user_id: str, plan_id: str
) -> bool:
    """删除一套计划；已确认的实际穿着记录不受影响。"""
    if not is_uuid(plan_id):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "delete from outfit_plans where id = %s and user_id = %s",
            (plan_id, user_id),
        )
        return cur.rowcount > 0


__all__ = [
    "DAILY_PLAN_LIMIT",
    "Plan",
    "PlanLimitReached",
    "UnknownLocation",
    "UnknownPlanItem",
    "create_plan",
    "delete_plan",
    "get_plan",
    "is_uuid",
    "list_plans",
    "replace_plan_items",
]
