"""地点读写（W1，天气功能的硬前置）。

设计要点：
- 每条查询都带 `user_id`；别人的、已删除的、格式不对的 ID 一律 `None`。
- 当前地点互斥由组合保证：应用层先清掉同用户其他 `is_current`，再置目标；
  DB 另有部分唯一索引 `locations_one_current_per_user` 兜底。
- **坐标必须成对**：`schema.sql` 的 CHECK 写成
  `(latitude is null and longitude is null) or (lat bet... and lng bet...)`，
  当 `latitude is null` 而 `longitude` 非空时，后半段求值为 NULL，
  CHECK 对 NULL 放行——数据库拦不住「半对坐标」。存储层必须先挡。
- 删除与衣物一致走软删除（`locations` 被 `garments` / `outfit_plans`
  以 `ON DELETE RESTRICT` 引用）。
"""

from __future__ import annotations

import re

import psycopg

from app.core.models import Location

_COLUMNS = "id, user_id, name, city, latitude, longitude, is_current"

_UUID_TEXT = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"

LATITUDE_RANGE = (-90.0, 90.0)
LONGITUDE_RANGE = (-180.0, 180.0)


class InvalidCoordinates(ValueError):
    """坐标不成对或越界。"""


def _is_uuid(value: object) -> bool:
    """先挡格式不对的 ID，避免 PostgreSQL 抛 `InvalidTextRepresentation`。"""
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


def _validate_coordinates(
    latitude: float | None, longitude: float | None
) -> None:
    """成对 + 范围。`None, None` 合法（不关联天气）；其余组合必须同时给且合法。"""
    if latitude is None and longitude is None:
        return
    if latitude is None or longitude is None:
        raise InvalidCoordinates("纬度与经度必须同时提供或同时留空")
    for value, (low, high), label in (
        (latitude, LATITUDE_RANGE, "纬度"),
        (longitude, LONGITUDE_RANGE, "经度"),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidCoordinates(f"{label}必须是数字")
        if not low <= float(value) <= high:
            raise InvalidCoordinates(f"{label}必须在 {low}–{high} 之间")


def _row_to_location(row) -> Location:
    return Location(
        id=str(row[0]),
        user_id=str(row[1]),
        name=row[2],
        city=row[3],
        latitude=row[4],
        longitude=row[5],
        is_current=bool(row[6]),
    )


def create_location(
    conn: psycopg.Connection,
    *,
    user_id: str,
    name: str,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    is_current: bool = False,
) -> Location:
    """新建地点；`is_current` 为真时先清掉同用户其他当前地点。"""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("地点名称不能为空")
    _validate_coordinates(latitude, longitude)

    if is_current:
        _clear_current(conn, user_id)

    with conn.cursor() as cur:
        cur.execute(
            "insert into locations "
            "(user_id, name, city, latitude, longitude, is_current) "
            "values (%s, %s, %s, %s, %s, %s) "
            f"returning {_COLUMNS}",
            (user_id, name, city, latitude, longitude, is_current),
        )
        return _row_to_location(cur.fetchone())


def _clear_current(conn: psycopg.Connection, user_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update locations set is_current = false "
            "where user_id = %s and is_current and deleted_at is null",
            (user_id,),
        )


def list_locations(
    conn: psycopg.Connection, *, user_id: str
) -> list[Location]:
    """当前用户的全部地点（已软删除的除外），当前地点排在前面。"""
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from locations "
            "where user_id = %s and deleted_at is null "
            "order by is_current desc, created_at, id",
            (user_id,),
        )
        return [_row_to_location(row) for row in cur.fetchall()]


def get_location(
    conn: psycopg.Connection, *, user_id: str, location_id: str
) -> Location | None:
    """按用户 + ID 取一个地点；别人的 / 已删除 / 格式不对一律 `None`。"""
    if not _is_uuid(location_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from locations "
            "where id = %s and user_id = %s and deleted_at is null",
            (location_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_location(row)


def get_current_location(
    conn: psycopg.Connection, *, user_id: str
) -> Location | None:
    """当前地点；没有则 `None`（不猜测、不取第一个）。"""
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from locations "
            "where user_id = %s and is_current and deleted_at is null",
            (user_id,),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_location(row)


def set_current_location(
    conn: psycopg.Connection, *, user_id: str, location_id: str
) -> Location | None:
    """切换当前地点（互斥）；地点不属于该用户时 `None`。"""
    if not _is_uuid(location_id):
        return None
    if get_location(conn, user_id=user_id, location_id=location_id) is None:
        return None

    _clear_current(conn, user_id)
    with conn.cursor() as cur:
        cur.execute(
            "update locations set is_current = true "
            "where id = %s and user_id = %s and deleted_at is null "
            f"returning {_COLUMNS}",
            (location_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_location(row)


def set_coordinates(
    conn: psycopg.Connection,
    *,
    user_id: str,
    location_id: str,
    city: str | None,
    latitude: float | None,
    longitude: float | None,
) -> Location | None:
    """关联天气区域；地点不属于该用户时 `None`。"""
    _validate_coordinates(latitude, longitude)
    if not _is_uuid(location_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            "update locations set city = %s, latitude = %s, longitude = %s "
            "where id = %s and user_id = %s and deleted_at is null "
            f"returning {_COLUMNS}",
            (city, latitude, longitude, location_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_location(row)


def delete_location(
    conn: psycopg.Connection, *, user_id: str, location_id: str
) -> bool:
    """软删除；已删过或不属于该用户时 `False`。同时清掉当前地点标记。"""
    if not _is_uuid(location_id):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "update locations set deleted_at = now(), is_current = false "
            "where id = %s and user_id = %s and deleted_at is null",
            (location_id, user_id),
        )
        return cur.rowcount > 0
