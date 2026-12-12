"""衣物读写（T2.3）。

规则：
- 每条查询都带 `user_id` 条件；看不到别人的行就不需要再用 403 区分「存在但无权」。
- 删除是**软删除**（写 `deleted_at`）：`wear_event_items` / `outfit_plan_items`
  对衣物是 `ON DELETE RESTRICT`，物理删除会与历史记录冲突。
- 用户手动改洗涤状态时 `wash_state_version += 1`，且**只在状态真的变化时**加
  （MVD §6.3.1）；撤销协议靠这个版本号判断「期间有没有人手动改过」。
- 地点必须属于同一用户；违反时抛 `UnknownLocation`，与「地点不存在」同一处理。
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

import psycopg

from app.core.models import (
    Category,
    ConfirmationStatus,
    Garment,
    OwnershipStatus,
    WashStatus,
)

_COLUMNS = (
    "id, user_id, name, category, location_id, wash_status, color, style_tags, "
    "warmth_level, price_cents, confirmation_status, ownership_status, "
    "wash_state_version, deleted_at"
)

#: 允许通过 `update_garment` 修改的列（白名单，防止拼进 SQL 的键失控）。
_UPDATABLE = frozenset(
    {
        "name",
        "category",
        "location_id",
        "wash_status",
        "color",
        "style_tags",
        "warmth_level",
        "price_cents",
        "confirmation_status",
        "ownership_status",
    }
)

_UUID_TEXT = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def _is_uuid(value: object) -> bool:
    """先挡住格式不对的 ID：否则 PostgreSQL 会抛 `InvalidTextRepresentation`。

    用正则而不是 `uuid.UUID()`，因为后者也接受 `urn:uuid:` 等非本系统格式。
    """
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


class UnknownLocation(Exception):
    """地点不存在，或不属于当前用户。"""


def _row_to_garment(row) -> Garment:
    return Garment(
        id=str(row[0]),
        user_id=str(row[1]),
        name=row[2],
        category=Category(row[3]),
        location_id=str(row[4]),
        wash_status=WashStatus(row[5]),
        color=row[6],
        style_tags=tuple(row[7]) if row[7] is not None else (),
        warmth_level=row[8],
        price_cents=row[9],
        confirmation_status=ConfirmationStatus(row[10]),
        ownership_status=OwnershipStatus(row[11]),
        wash_state_version=row[12],
        deleted_at=row[13],
    )


def _location_belongs_to_user(
    conn: psycopg.Connection, user_id: str, location_id: str
) -> bool:
    if not _is_uuid(location_id):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "select 1 from locations "
            "where id = %s and user_id = %s and deleted_at is null",
            (location_id, user_id),
        )
        return cur.fetchone() is not None


def create_garment(
    conn: psycopg.Connection,
    *,
    user_id: str,
    name: str,
    category: str | Category,
    location_id: str,
    wash_status: str | WashStatus,
    color: str | None = None,
    style_tags: Iterable[str] | None = None,
    warmth_level: int | None = None,
    price_cents: int | None = None,
) -> Garment:
    """插入衣物。`confirmation_status` / `ownership_status` 用表默认值。"""
    if not _location_belongs_to_user(conn, user_id, location_id):
        raise UnknownLocation(location_id)

    with conn.cursor() as cur:
        cur.execute(
            "insert into garments "
            "(user_id, name, category, location_id, wash_status, color, "
            " style_tags, warmth_level, price_cents) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            f"returning {_COLUMNS}",
            (
                user_id,
                name,
                str(Category(category)),
                location_id,
                str(WashStatus(wash_status)),
                color,
                None if style_tags is None else list(style_tags),
                warmth_level,
                price_cents,
            ),
        )
        return _row_to_garment(cur.fetchone())


def list_garments(
    conn: psycopg.Connection,
    *,
    user_id: str,
    location_id: str | None = None,
) -> list[Garment]:
    """当前用户的衣物；可按地点过滤；已软删除的不返回。"""
    sql = f"select {_COLUMNS} from garments where user_id = %s and deleted_at is null"
    params: list[Any] = [user_id]
    if location_id is not None:
        if not _is_uuid(location_id):
            return []
        sql += " and location_id = %s"
        params.append(location_id)
    sql += " order by created_at, id"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [_row_to_garment(row) for row in cur.fetchall()]


def get_garment(
    conn: psycopg.Connection, *, user_id: str, garment_id: str
) -> Garment | None:
    """按用户 + ID 取一件；别人的、已删除的、格式不对的一律 `None`。"""
    if not _is_uuid(garment_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from garments "
            "where id = %s and user_id = %s and deleted_at is null",
            (garment_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_garment(row)


class StaleWashVersion(Exception):
    """调用方基于的洗涤状态版本已过期（并发修改，D28）。"""


def update_garment(
    conn: psycopg.Connection,
    *,
    user_id: str,
    garment_id: str,
    changes: Mapping[str, Any],
    expected_wash_version: int | None = None,
) -> Garment | None:
    """部分更新：只改传入的列；不存在/不属于该用户时返回 `None`。

    `wash_status` 与当前值不同时 `wash_state_version += 1`，由 SQL 原子完成。

    `expected_wash_version`（可选）用于**乐观并发**：若提供且与当前
    `wash_state_version` 不符，说明用户基于的是过期快照，抛
    `StaleWashVersion`，调用方返回 409，绝不覆盖更新的选择。
    """
    if not _is_uuid(garment_id):
        return None

    keys = [key for key in changes if key in _UPDATABLE]
    unknown = [key for key in changes if key not in _UPDATABLE]
    if unknown:
        raise ValueError(f"不可修改的字段：{', '.join(sorted(unknown))}")

    if "location_id" in keys:
        target = changes["location_id"]
        if not isinstance(target, str) or not _location_belongs_to_user(
            conn, user_id, target
        ):
            raise UnknownLocation(str(target))

    assignments: list[str] = []
    params: list[Any] = []
    for key in keys:
        value = changes[key]
        if key == "category":
            value = str(Category(value))
        elif key == "wash_status":
            value = str(WashStatus(value))
        elif key == "confirmation_status":
            value = str(ConfirmationStatus(value))
        elif key == "ownership_status":
            value = str(OwnershipStatus(value))
        elif key == "style_tags" and value is not None:
            value = list(value)
        assignments.append(f"{key} = %s")
        params.append(value)

    if "wash_status" in keys:
        assignments.append(
            "wash_state_version = wash_state_version "
            "+ case when wash_status is distinct from %s then 1 else 0 end"
        )
        params.append(str(WashStatus(changes["wash_status"])))

    if not assignments:
        return get_garment(conn, user_id=user_id, garment_id=garment_id)

    params.extend([garment_id, user_id])
    version_guard = ""
    if expected_wash_version is not None:
        version_guard = " and wash_state_version = %s"
        params.append(expected_wash_version)
    with conn.cursor() as cur:
        cur.execute(
            f"update garments set {', '.join(assignments)} "
            f"where id = %s and user_id = %s and deleted_at is null{version_guard} "
            f"returning {_COLUMNS}",
            params,
        )
        row = cur.fetchone()
        if row is None and expected_wash_version is not None:
            # 冲突与「不存在」区分开：确认行仍存在时才判定为版本过期。
            cur.execute(
                "select 1 from garments "
                "where id = %s and user_id = %s and deleted_at is null",
                (garment_id, user_id),
            )
            if cur.fetchone() is not None:
                raise StaleWashVersion()
    return None if row is None else _row_to_garment(row)


def delete_garment(
    conn: psycopg.Connection, *, user_id: str, garment_id: str
) -> bool:
    """软删除；已经删过或不属于该用户时返回 `False`。"""
    if not _is_uuid(garment_id):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "update garments set deleted_at = now() "
            "where id = %s and user_id = %s and deleted_at is null",
            (garment_id, user_id),
        )
        return cur.rowcount > 0
