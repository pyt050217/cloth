"""W1 地点存储层（真实 PostgreSQL 测试库）。

T2.3 计划里 T2.3 的文件是 `db/locations.py` + `db/garments.py`，上一轮只交付了
后者；本轮补上地点存储，作为天气功能的硬前置。

重点：
- 所有查询带 `user_id`，别人的地点与不存在的地点一律 `None`。
- 当前地点互斥：同一用户只有一个 `is_current`（DB 有部分唯一索引，应用层负责切换）。
- 坐标必须成对：数据库的 CHECK 存在空隙（`latitude is null` 时整条条件为 NULL
  而被放行），所以必须在存储层挡住「只有经度」这种半对坐标。
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from app.core.models import Location
from app.db.connect import connect
from app.db.locations import (
    InvalidCoordinates,
    create_location,
    delete_location,
    get_current_location,
    get_location,
    list_locations,
    set_coordinates,
    set_current_location,
)


def _user(conn, username: str = "owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


# ---- 创建 ----


def test_create_persists_the_location(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(
            conn, user_id=owner, name="家", city="杭州", latitude=30.27, longitude=120.15
        )

    assert created.user_id == owner
    assert created.name == "家"
    assert created.city == "杭州"
    assert created.latitude == pytest.approx(30.27)
    assert created.longitude == pytest.approx(120.15)
    # 首个地点按 D16 自动成为当前地点。
    assert created.is_current is True
    assert created.has_weather_coordinates is True


def test_first_location_can_be_created_as_current(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家", is_current=True)
    assert created.is_current is True


def test_first_location_becomes_current_automatically(db):
    """MVD §12 D16：用户第一次建地点时，它自动成为当前地点。"""
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        conn.commit()

    assert created.is_current is True
    with connect(db) as conn:
        assert get_current_location(conn, user_id=owner).id == created.id


def test_a_later_location_does_not_steal_current(db):
    """已有当前地点时，新建地点保持非当前。"""
    with connect(db) as conn:
        owner = _user(conn)
        first = create_location(conn, user_id=owner, name="家")
        second = create_location(conn, user_id=owner, name="公司")
        conn.commit()

    assert first.is_current is True
    assert second.is_current is False
    with connect(db) as conn:
        assert get_current_location(conn, user_id=owner).id == first.id


def test_a_new_location_does_not_override_a_manually_switched_current(db):
    with connect(db) as conn:
        owner = _user(conn)
        create_location(conn, user_id=owner, name="家")
        office = create_location(conn, user_id=owner, name="公司")
        set_current_location(conn, user_id=owner, location_id=office.id)
        third = create_location(conn, user_id=owner, name="健身房")
        conn.commit()

    assert third.is_current is False
    with connect(db) as conn:
        assert get_current_location(conn, user_id=owner).id == office.id


def test_first_locations_are_independent_per_user(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alices = create_location(conn, user_id=alice, name="A 的家")
        bobs = create_location(conn, user_id=bob, name="B 的家")
        conn.commit()

    assert alices.is_current is True
    assert bobs.is_current is True
    with connect(db) as conn:
        assert get_current_location(conn, user_id=alice).id == alices.id
        assert get_current_location(conn, user_id=bob).id == bobs.id


def test_an_existing_current_blocks_auto_current_even_for_a_legacy_row(db):
    """历史异常状态：有地点但都没有 current 时不擅自修复，只报告。

    这里用 `create_location(..., is_current=False)` 造出「首个地点而非当前」
    的历史行；随后新建地点仍不应自动成为当前（因为已经有地点了）。
    """
    with connect(db) as conn:
        owner = _user(conn)
        create_location(conn, user_id=owner, name="旧家", is_current=False)
        created = create_location(conn, user_id=owner, name="新家")
        conn.commit()

    assert created.is_current is False
    with connect(db) as conn:
        assert get_current_location(conn, user_id=owner) is None


def test_a_failed_first_creation_leaves_no_location_and_no_current(db):
    """首个地点创建中途失败：整条插入回滚，库里既没有地点也没有 current。"""
    with connect(db) as conn:
        owner = _user(conn)
        conn.commit()

    with pytest.raises(RuntimeError):
        with connect(db) as conn:
            create_location(conn, user_id=owner, name="家")
            raise RuntimeError("模拟插入后的后续步骤失败")

    with connect(db) as conn:
        assert list_locations(conn, user_id=owner) == []
        assert get_current_location(conn, user_id=owner) is None


def test_coordinates_are_optional(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="未关联天气")
    assert created.latitude is None
    assert created.longitude is None
    assert created.has_weather_coordinates is False
    assert created.city is None


@pytest.mark.parametrize(
    "latitude,longitude",
    [(30.27, None), (None, 120.15)],
)
def test_half_a_coordinate_pair_is_rejected(db, latitude, longitude):
    """DB 的 CHECK 拦不住这一对（纬度 NULL 时条件求值为 NULL 即放行），
    所以存储层必须先挡；否则天气接口会拿到半对坐标去请求上游。"""
    with connect(db) as conn:
        owner = _user(conn)
        with pytest.raises(InvalidCoordinates):
            create_location(
                conn,
                user_id=owner,
                name="半对",
                latitude=latitude,
                longitude=longitude,
            )
        cur = conn.cursor()
        cur.execute("select count(*) from locations")
        assert cur.fetchone()[0] == 0


@pytest.mark.parametrize(
    "latitude,longitude",
    [(91, 120.15), (-91, 120.15), (30.27, 181), (30.27, -181)],
)
def test_out_of_range_coordinates_are_rejected(db, latitude, longitude):
    with connect(db) as conn:
        owner = _user(conn)
        with pytest.raises(InvalidCoordinates):
            create_location(
                conn,
                user_id=owner,
                name="越界",
                latitude=latitude,
                longitude=longitude,
            )


def test_blank_name_is_rejected(db):
    with connect(db) as conn:
        owner = _user(conn)
        with pytest.raises(ValueError):
            create_location(conn, user_id=owner, name="   ")


# ---- 读取 ----


def test_list_returns_only_the_owners_locations(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        create_location(conn, user_id=alice, name="A 的家")
        create_location(conn, user_id=bob, name="B 的家")

    with connect(db) as conn:
        rows = list_locations(conn, user_id=alice)

    assert [row.name for row in rows] == ["A 的家"]


def test_list_excludes_soft_deleted(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="旧家")
        assert delete_location(conn, user_id=owner, location_id=created.id) is True

    with connect(db) as conn:
        assert list_locations(conn, user_id=owner) == []


def test_get_returns_none_for_another_users_location(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        created = create_location(conn, user_id=alice, name="A 的家")
        assert get_location(conn, user_id=bob, location_id=created.id) is None


def test_get_returns_none_for_unknown_and_malformed_ids(db):
    with connect(db) as conn:
        owner = _user(conn)
        assert get_location(conn, user_id=owner, location_id=str(uuid.uuid4())) is None
        assert get_location(conn, user_id=owner, location_id="not-a-uuid") is None
        assert get_location(conn, user_id=owner, location_id="") is None


def test_get_returns_the_location_for_its_owner(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        found = get_location(conn, user_id=owner, location_id=created.id)
    assert found == created


# ---- 当前地点 ----


def test_switching_current_location_is_exclusive(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = create_location(conn, user_id=owner, name="家", is_current=True)
        office = create_location(conn, user_id=owner, name="公司")
        assert office.is_current is False

        switched = set_current_location(
            conn, user_id=owner, location_id=office.id
        )

        assert switched is not None
        assert switched.is_current is True
        rows = list_locations(conn, user_id=owner)

    # 列表按「当前地点优先」排序，所以公司在前。
    assert [(row.name, row.is_current) for row in rows] == [
        ("公司", True),
        ("家", False),
    ]
    assert sum(1 for row in rows if row.is_current) == 1


def test_only_one_current_row_survives_switching_back_and_forth(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = create_location(conn, user_id=owner, name="家", is_current=True)
        office = create_location(conn, user_id=owner, name="公司")
        set_current_location(conn, user_id=owner, location_id=office.id)
        set_current_location(conn, user_id=owner, location_id=home.id)

        with conn.cursor() as cur:
            cur.execute(
                "select count(*) from locations where user_id = %s and is_current",
                (owner,),
            )
            assert cur.fetchone()[0] == 1


def test_switching_to_another_users_location_is_refused(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        bobs = create_location(conn, user_id=bob, name="B 的家")
        assert set_current_location(conn, user_id=alice, location_id=bobs.id) is None


def test_current_location_is_none_only_when_no_location_exists(db):
    """有地点就一定有当前地点（D16）；只有一件地点都没有时才是 None。"""
    with connect(db) as conn:
        owner = _user(conn)
        assert get_current_location(conn, user_id=owner) is None
        created = create_location(conn, user_id=owner, name="家")
        assert get_current_location(conn, user_id=owner).id == created.id


def test_current_location_returns_the_marked_one(db):
    with connect(db) as conn:
        owner = _user(conn)
        create_location(conn, user_id=owner, name="旧家")
        marked = create_location(conn, user_id=owner, name="新家", is_current=True)
        found = get_current_location(conn, user_id=owner)

    assert found is not None
    assert found.id == marked.id


def test_soft_deleted_current_location_is_not_returned(db):
    with connect(db) as conn:
        owner = _user(conn)
        marked = create_location(conn, user_id=owner, name="家", is_current=True)
        delete_location(conn, user_id=owner, location_id=marked.id)
        assert get_current_location(conn, user_id=owner) is None


# ---- 坐标 ----


def test_set_coordinates_attaches_weather_area(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        updated = set_coordinates(
            conn,
            user_id=owner,
            location_id=created.id,
            city="杭州",
            latitude=30.27,
            longitude=120.15,
        )

    assert updated is not None
    assert updated.city == "杭州"
    assert updated.has_weather_coordinates is True


def test_set_coordinates_rejects_a_half_pair(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        with pytest.raises(InvalidCoordinates):
            set_coordinates(
                conn,
                user_id=owner,
                location_id=created.id,
                city="杭州",
                latitude=30.27,
                longitude=None,
            )


def test_set_coordinates_on_another_users_location_returns_none(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        bobs = create_location(conn, user_id=bob, name="B 的家")
        assert (
            set_coordinates(
                conn,
                user_id=alice,
                location_id=bobs.id,
                city="杭州",
                latitude=30.27,
                longitude=120.15,
            )
            is None
        )


# ---- 删除 ----


def test_delete_is_soft_and_hides_the_row(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        assert delete_location(conn, user_id=owner, location_id=created.id) is True

        with conn.cursor() as cur:
            cur.execute(
                "select deleted_at from locations where id = %s", (created.id,)
            )
            assert cur.fetchone()[0] is not None

        assert get_location(conn, user_id=owner, location_id=created.id) is None


def test_delete_twice_returns_false(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        assert delete_location(conn, user_id=owner, location_id=created.id) is True
        assert delete_location(conn, user_id=owner, location_id=created.id) is False


def test_delete_cannot_touch_another_users_location(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alices = create_location(conn, user_id=alice, name="A 的家")
        assert delete_location(conn, user_id=bob, location_id=alices.id) is False
        assert get_location(conn, user_id=alice, location_id=alices.id) is not None


def test_location_with_garments_cannot_be_physically_deleted(db):
    """RESTRICT 仍然生效：这是存储层必须用软删除的原因。"""
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(conn, user_id=owner, name="家")
        with conn.cursor() as cur:
            cur.execute(
                "insert into garments (user_id, location_id, name, category, wash_status) "
                "values (%s, %s, '衬衫', 'top', 'available')",
                (owner, created.id),
            )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            with conn.cursor() as cur:
                cur.execute("delete from locations where id = %s", (created.id,))


def test_data_survives_a_new_connection(db):
    with connect(db) as conn:
        owner = _user(conn)
        created = create_location(
            conn, user_id=owner, name="家", city="杭州", latitude=30.27, longitude=120.15
        )

    with connect(db) as conn:
        reloaded = get_location(conn, user_id=owner, location_id=created.id)

    assert reloaded == created
    assert isinstance(reloaded, Location)
