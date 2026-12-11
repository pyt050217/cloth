"""地点读写（W1；T5.1-R 补首个地点规则与并发安全）。

设计要点：
- 每条查询都带 `user_id`；别人的、已删除的、格式不对的 ID 一律 `None`。
- **首个地点自动成为当前地点**（MVD D16）：创建时若该用户还没有任何地点，
  新行直接带 `is_current = true`；已有地点则一律不夺走 current。
  「尚无地点」的判断与插入必须处于同一事务，并由用户级 advisory lock
  串行化，否则并发首次创建会各自看到「空」而同时插入两行 current。
- 当前地点互斥由组合保证：应用层先清掉同用户其他 `is_current`，再置目标；
  DB 另有部分唯一索引 `locations_one_current_per_user` 兜底。
- **并发保护**：所有会改动 `is_current` 的入口（创建、切换、软删除）先取
  `pg_advisory_xact_lock(<用户>)`。事务级锁在提交/回滚时自动释放，
  不需要显式解锁，也不会在异常路径上泄漏；键按用户区分，不会把不同用户
  全局串行化。刻意**不**用进程内 `threading.Lock`：多 worker / 多进程时
  它保护不了数据库。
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

#: advisory lock 的命名空间。PostgreSQL 的 advisory lock 只有一个 64 位键空间，
#: 不同用途必须用不同的前缀派生，避免和将来的「按日穿戴事件锁」等互相撞键。
_CURRENT_LOCK_NAMESPACE = "ai-wardrobe:location-current:"


class InvalidCoordinates(ValueError):
    """坐标不成对或越界。"""


def _is_uuid(value: object) -> bool:
    """先挡格式不对的 ID，避免 PostgreSQL 抛 `InvalidTextRepresentation`。"""
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


def _lock_current_location(conn: psycopg.Connection, user_id: str) -> None:
    """串行化同一用户的 `is_current` 变更（事务级，提交/回滚即释放）。

    `pg_advisory_xact_lock(bigint)` 只接受 int8；用户 ID 是 UUID，所以先用
    `hashtextextended(前缀 || user_id, 0)` 映射成稳定的大整数。加前缀是必须的：
    advisory lock 的键空间是全库共享的，裸 UUID 哈希会与其它用途碰键。
    """
    with conn.cursor() as cur:
        cur.execute(
            "select pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"{_CURRENT_LOCK_NAMESPACE}{user_id}",),
        )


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
    is_current: bool | None = None,
) -> Location:
    """新建地点。

    `is_current=None`（默认）→ MVD D16 自动规则：该用户**还没有任何地点**时
    新地点成为当前地点，否则保持非当前。显式传 `True/False` 时按调用方要求，
    但仍走同一把锁、同一事务（`True` 会先清掉旧 current）。

    「是否首个」的判断、清旧 current、插入三者都在调用方事务内完成；
    advisory lock 保证并发首次创建时只有一个事务看到「空」。
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("地点名称不能为空")
    _validate_coordinates(latitude, longitude)

    _lock_current_location(conn, user_id)

    if is_current is None:
        is_current = not _user_has_active_locations(conn, user_id)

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


def _user_has_active_locations(conn: psycopg.Connection, user_id: str) -> bool:
    """该用户是否存在未删除的地点。必须与插入同处一个事务、且在锁内调用。"""
    with conn.cursor() as cur:
        cur.execute(
            "select 1 from locations "
            "where user_id = %s and deleted_at is null limit 1",
            (user_id,),
        )
        return cur.fetchone() is not None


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
    """切换当前地点（互斥）；地点不属于该用户时 `None`。

    先取用户级 advisory lock 再校验归属：否则两个并发请求会各自看到
    「旧 current」，都执行「清旧 + 置新」，后提交者撞唯一索引。
    """
    if not _is_uuid(location_id):
        return None

    _lock_current_location(conn, user_id)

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
    """软删除；已删过或不属于该用户时 `False`。同时清掉当前地点标记。

    也取同一把用户锁：删除与切换并发时，删除方若不参与锁协议，
    切换方清旧 current 的语句可能正好清掉一个已被软删除的行，留下
    「有地点但无 current」的中间态。
    """
    if not _is_uuid(location_id):
        return False

    _lock_current_location(conn, user_id)

    with conn.cursor() as cur:
        cur.execute(
            "update locations set deleted_at = now(), is_current = false "
            "where id = %s and user_id = %s and deleted_at is null",
            (location_id, user_id),
        )
        return cur.rowcount > 0
