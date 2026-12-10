"""T2.3 衣物存储层（真实 PostgreSQL 测试库）。

全部断言都直接查库，不使用 Mock：验证用户隔离、软删除、状态版本与 RESTRICT。
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from app.core.models import Category, ConfirmationStatus, OwnershipStatus, WashStatus
from app.db.connect import connect
from app.db.garments import (
    UnknownLocation,
    create_garment,
    delete_garment,
    get_garment,
    list_garments,
    update_garment,
)


def _user(conn, username: str = "owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


def _location(conn, user_id: str, name: str = "home") -> str:
    """同用户至多一个当前地点，所以只有第一个地点带 is_current。"""
    with conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, is_current) "
            "values (%s, %s, not exists ("
            "  select 1 from locations where user_id = %s and is_current"
            ")) returning id",
            (user_id, name, user_id),
        )
        return str(cur.fetchone()[0])


def _garment(conn, user_id: str, location_id: str, name: str = "蓝衬衫", **extra):
    payload = {
        "user_id": user_id,
        "name": name,
        "category": "top",
        "location_id": location_id,
        "wash_status": "available",
    }
    payload.update(extra)
    return create_garment(conn, **payload)


# ---- 创建 ----


def test_create_persists_every_field(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(
            conn,
            owner,
            home,
            name="  蓝衬衫  ",
            category="top",
            color="navy",
            style_tags=["casual", "work"],
            warmth_level=2,
            price_cents=19900,
        )

    assert created.user_id == owner
    assert created.name == "  蓝衬衫  "
    assert created.category is Category.TOP
    assert created.wash_status is WashStatus.AVAILABLE
    assert created.confirmation_status is ConfirmationStatus.CONFIRMED
    assert created.ownership_status is OwnershipStatus.ACTIVE
    assert created.color == "navy"
    assert created.style_tags == ("casual", "work")
    assert created.warmth_level == 2
    assert created.price_cents == 19900
    assert created.wash_state_version == 0
    assert created.deleted_at is None

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select price_cents, pg_typeof(price_cents)::text from garments where id = %s",
            (created.id,),
        )
        price, price_type = cur.fetchone()
    assert price == 19900
    assert price_type == "bigint"


def test_price_is_optional_and_null_by_default(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
    assert created.price_cents is None


def test_create_rejects_a_location_of_another_user(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        bobs_home = _location(conn, bob)
        with pytest.raises(UnknownLocation):
            _garment(conn, alice, bobs_home)
        cur = conn.cursor()
        cur.execute("select count(*) from garments")
        assert cur.fetchone()[0] == 0


def test_create_rejects_an_unknown_location(db):
    with connect(db) as conn:
        owner = _user(conn)
        with pytest.raises(UnknownLocation):
            _garment(conn, owner, str(uuid.uuid4()))


# ---- 读取 ----


def test_list_returns_only_the_owners_garments(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = _location(conn, alice)
        bob_home = _location(conn, bob)
        _garment(conn, alice, alice_home, name="A")
        _garment(conn, bob, bob_home, name="B")

    with connect(db) as conn:
        rows = list_garments(conn, user_id=alice)
    assert [row.name for row in rows] == ["A"]
    assert all(row.user_id == alice for row in rows)


def test_list_filters_by_location(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner, "home")
        office = _location(conn, owner, "office")
        _garment(conn, owner, home, name="在家")
        _garment(conn, owner, office, name="在公司")

        at_home = list_garments(conn, user_id=owner, location_id=home)
        at_office = list_garments(conn, user_id=owner, location_id=office)

    assert [row.name for row in at_home] == ["在家"]
    assert [row.name for row in at_office] == ["在公司"]


def test_list_excludes_soft_deleted(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        assert delete_garment(conn, user_id=owner, garment_id=created.id) is True

    with connect(db) as conn:
        assert list_garments(conn, user_id=owner) == []


def test_get_returns_none_for_another_users_garment(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = _location(conn, alice)
        created = _garment(conn, alice, alice_home)
        assert get_garment(conn, user_id=bob, garment_id=created.id) is None


def test_get_returns_none_for_unknown_and_malformed_ids(db):
    with connect(db) as conn:
        owner = _user(conn)
        assert get_garment(conn, user_id=owner, garment_id=str(uuid.uuid4())) is None
        assert get_garment(conn, user_id=owner, garment_id="not-a-uuid") is None
        assert get_garment(conn, user_id=owner, garment_id="") is None


def test_get_returns_the_garment_for_its_owner(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        found = get_garment(conn, user_id=owner, garment_id=created.id)
    assert found == created


# ---- 修改 ----


def test_update_changes_only_the_given_fields(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home, color="navy", warmth_level=2)
        updated = update_garment(
            conn, user_id=owner, garment_id=created.id, changes={"color": "grey"}
        )

    assert updated is not None
    assert updated.color == "grey"
    assert updated.warmth_level == 2
    assert updated.name == created.name
    assert updated.wash_state_version == created.wash_state_version


def test_update_rejects_another_users_garment(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = _location(conn, alice)
        created = _garment(conn, alice, alice_home)

        assert (
            update_garment(
                conn, user_id=bob, garment_id=created.id, changes={"name": "被改了"}
            )
            is None
        )
        still = get_garment(conn, user_id=alice, garment_id=created.id)

    assert still is not None
    assert still.name == created.name


def test_update_bumps_version_when_wash_status_changes(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        assert created.wash_status is WashStatus.AVAILABLE
        assert created.wash_state_version == 0

        updated = update_garment(
            conn,
            user_id=owner,
            garment_id=created.id,
            changes={"wash_status": "needs_wash"},
        )

    assert updated is not None
    assert updated.wash_status is WashStatus.NEEDS_WASH
    assert updated.wash_state_version == 1


def test_update_does_not_bump_version_when_status_is_unchanged(db):
    """MVD §6.3.1：只有状态**实际**变化才 +1。"""
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home, wash_status="needs_wash")
        updated = update_garment(
            conn,
            user_id=owner,
            garment_id=created.id,
            changes={"wash_status": "needs_wash", "color": "grey"},
        )

    assert updated is not None
    assert updated.wash_state_version == created.wash_state_version
    assert updated.color == "grey"


def test_update_can_move_a_garment_to_another_owned_location(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner, "home")
        office = _location(conn, owner, "office")
        created = _garment(conn, owner, home)
        moved = update_garment(
            conn, user_id=owner, garment_id=created.id, changes={"location_id": office}
        )

    assert moved is not None
    assert moved.location_id == office


def test_update_rejects_another_users_location(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = _location(conn, alice)
        bobs_home = _location(conn, bob)
        created = _garment(conn, alice, alice_home)

        with pytest.raises(UnknownLocation):
            update_garment(
                conn,
                user_id=alice,
                garment_id=created.id,
                changes={"location_id": bobs_home},
            )
        moved = get_garment(conn, user_id=alice, garment_id=created.id)

    assert moved is not None
    assert moved.location_id == alice_home


# ---- 删除 ----


def test_delete_is_soft_and_keeps_the_row(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)

        assert delete_garment(conn, user_id=owner, garment_id=created.id) is True

        with conn.cursor() as cur:
            cur.execute(
                "select deleted_at, name from garments where id = %s", (created.id,)
            )
            deleted_at, name = cur.fetchone()

    assert deleted_at is not None
    assert name == created.name


def test_delete_twice_returns_false(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        assert delete_garment(conn, user_id=owner, garment_id=created.id) is True
        assert delete_garment(conn, user_id=owner, garment_id=created.id) is False


def test_delete_cannot_touch_another_users_garment(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = _location(conn, alice)
        created = _garment(conn, alice, alice_home)

        assert delete_garment(conn, user_id=bob, garment_id=created.id) is False
        still = get_garment(conn, user_id=alice, garment_id=created.id)

    assert still is not None
    assert still.deleted_at is None


def test_delete_of_a_malformed_id_is_false(db):
    with connect(db) as conn:
        owner = _user(conn)
        assert delete_garment(conn, user_id=owner, garment_id="nope") is False


def test_referenced_garment_cannot_be_physically_deleted(db):
    """RESTRICT 仍然生效：这正是接口层必须用软删除的原因。"""
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        with conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plans (user_id, location_id, activity_tag) "
                "values (%s, %s, 'walk') returning id",
                (owner, home),
            )
            plan_id = cur.fetchone()[0]
            cur.execute(
                "insert into outfit_plan_items (user_id, plan_id, garment_id, position) "
                "values (%s, %s, %s, 0)",
                (owner, plan_id, created.id),
            )

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            with conn.cursor() as cur:
                cur.execute("delete from garments where id = %s", (created.id,))


def test_soft_delete_keeps_history_references_intact(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home)
        with conn.cursor() as cur:
            cur.execute(
                "insert into wear_events (user_id, beijing_date, idempotency_key) "
                "values (%s, current_date, 'once') returning id",
                (owner,),
            )
            event_id = cur.fetchone()[0]
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " wash_status_source_event, chain_version_baseline) "
                "values (%s, %s, %s, 'available', %s, 0)",
                (owner, event_id, created.id, event_id),
            )

        assert delete_garment(conn, user_id=owner, garment_id=created.id) is True

        with conn.cursor() as cur:
            cur.execute(
                "select count(*) from wear_event_items where garment_id = %s",
                (created.id,),
            )
            assert cur.fetchone()[0] == 1


# ---- 持久化 ----


def test_data_survives_a_new_connection(db):
    with connect(db) as conn:
        owner = _user(conn)
        home = _location(conn, owner)
        created = _garment(conn, owner, home, price_cents=12345)

    with connect(db) as conn:
        reloaded = get_garment(conn, user_id=owner, garment_id=created.id)

    assert reloaded is not None
    assert reloaded == created
    assert reloaded.price_cents == 12345
