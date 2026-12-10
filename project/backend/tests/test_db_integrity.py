"""P0-2 / P1-3：多用户关联完整性与来源事件外键（真实 PostgreSQL 集成测试）。

覆盖：
- 同用户关联成功。
- 跨用户关联失败（计划/事件/事件内衣物/来源事件）。
- 不存在的衣物、计划、事件 ID 失败。
- `wash_status_source_event` 外键存在，不存在的来源事件被拒绝。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect


def _user(cur, name: str) -> str:
    cur.execute(
        "insert into users (username, password_hash, salt, iterations) "
        "values (%s, %s, %s, 1) returning id",
        (name, b"\x00", b"\x00"),
    )
    return str(cur.fetchone()[0])


def _location(cur, user_id: str, name: str) -> str:
    cur.execute(
        "insert into locations (user_id, name) values (%s, %s) returning id",
        (user_id, name),
    )
    return str(cur.fetchone()[0])


def _garment(cur, user_id: str, location_id: str, name: str) -> str:
    cur.execute(
        "insert into garments (user_id, location_id, name, category, wash_status) "
        "values (%s, %s, %s, 'top', 'available') returning id",
        (user_id, location_id, name),
    )
    return str(cur.fetchone()[0])


def _plan(cur, user_id: str, location_id: str) -> str:
    cur.execute(
        "insert into outfit_plans (user_id, location_id, activity_tag) "
        "values (%s, %s, '上课') returning id",
        (user_id, location_id),
    )
    return str(cur.fetchone()[0])


def _event(cur, user_id: str, key: str) -> str:
    cur.execute(
        "insert into wear_events (user_id, beijing_date, idempotency_key) "
        "values (%s, '2026-12-10', %s) returning id",
        (user_id, key),
    )
    return str(cur.fetchone()[0])


@pytest.fixture()
def two_users(db):
    """用户 A / B 各自的当前地点与一件衣物，外加 A 的计划与事件。"""
    with connect(db) as conn, conn.cursor() as cur:
        a = _user(cur, "user-a")
        b = _user(cur, "user-b")
        a_loc = _location(cur, a, "A 宿舍")
        b_loc = _location(cur, b, "B 宿舍")
        a_garment = _garment(cur, a, a_loc, "A 的T恤")
        b_garment = _garment(cur, b, b_loc, "B 的T恤")
        a_plan = _plan(cur, a, a_loc)
        a_event = _event(cur, a, "a-key-1")
    return {
        "a": a,
        "b": b,
        "a_loc": a_loc,
        "b_loc": b_loc,
        "a_garment": a_garment,
        "b_garment": b_garment,
        "a_plan": a_plan,
        "a_event": a_event,
    }


# ---- 同用户关联成功 ----


def test_same_user_plan_item_is_accepted(db, two_users):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into outfit_plan_items (user_id, plan_id, garment_id, position) "
            "values (%s, %s, %s, 0)",
            (two_users["a"], two_users["a_plan"], two_users["a_garment"]),
        )
        cur.execute("select count(*) from outfit_plan_items")
        assert cur.fetchone()[0] == 1


def test_same_user_event_item_is_accepted(db, two_users):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into wear_event_items "
            "(user_id, event_id, garment_id, wash_status_before, "
            " chain_version_baseline, wash_status_source_event) "
            "values (%s, %s, %s, 'available', 1, %s)",
            (
                two_users["a"],
                two_users["a_event"],
                two_users["a_garment"],
                two_users["a_event"],
            ),
        )


# ---- 跨用户关联失败 ----


def test_plan_cannot_reference_another_users_garment(db, two_users):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (two_users["a"], two_users["a_plan"], two_users["b_garment"]),
            )


def test_plan_cannot_be_attached_to_another_users_plan(db, two_users):
    with connect(db) as conn, conn.cursor() as cur:
        b_plan = _plan(cur, two_users["b"], two_users["b_loc"])

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (two_users["a"], b_plan, two_users["a_garment"]),
            )


def test_event_cannot_reference_another_users_garment(db, two_users):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " chain_version_baseline) values (%s, %s, %s, 'available', 1)",
                (two_users["a"], two_users["a_event"], two_users["b_garment"]),
            )


def test_user_id_cannot_be_spoofed_to_match_other_user(db, two_users):
    """把 user_id 写成 B，却挂 A 的计划：组合外键同样拒绝。"""
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (two_users["b"], two_users["a_plan"], two_users["b_garment"]),
            )


def test_garment_cannot_live_in_another_users_location(db, two_users):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into garments "
                "(user_id, location_id, name, category, wash_status) "
                "values (%s, %s, '越界', 'top', 'available')",
                (two_users["a"], two_users["b_loc"]),
            )


def test_plan_cannot_use_another_users_location(db, two_users):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plans (user_id, location_id, activity_tag) "
                "values (%s, %s, '上课')",
                (two_users["a"], two_users["b_loc"]),
            )


# ---- 不存在的 ID ----


def test_nonexistent_garment_id_is_rejected(db, two_users):
    missing = "00000000-0000-0000-0000-000000000001"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (two_users["a"], two_users["a_plan"], missing),
            )


def test_nonexistent_plan_id_is_rejected(db, two_users):
    missing = "00000000-0000-0000-0000-000000000002"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (two_users["a"], missing, two_users["a_garment"]),
            )


def test_nonexistent_event_id_is_rejected(db, two_users):
    missing = "00000000-0000-0000-0000-000000000003"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " chain_version_baseline) values (%s, %s, %s, 'available', 1)",
                (two_users["a"], missing, two_users["a_garment"]),
            )


# ---- P1-3：wash_status_source_event ----


def test_source_event_foreign_key_exists(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conname = 'wear_event_items_source_event_user_fkey'"
        )
        row = cur.fetchone()
    assert row is not None, "缺少 wash_status_source_event 外键"
    definition = row[0]
    assert "FOREIGN KEY" in definition
    assert "wear_events" in definition
    assert "ON DELETE RESTRICT" in definition


def test_nonexistent_source_event_is_rejected(db, two_users):
    missing = "00000000-0000-0000-0000-000000000004"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " chain_version_baseline, wash_status_source_event) "
                "values (%s, %s, %s, 'available', 1, %s)",
                (
                    two_users["a"],
                    two_users["a_event"],
                    two_users["a_garment"],
                    missing,
                ),
            )


def test_cross_user_source_event_is_rejected(db, two_users):
    with connect(db) as conn, conn.cursor() as cur:
        b_event = _event(cur, two_users["b"], "b-key-1")

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into wear_event_items "
                "(user_id, event_id, garment_id, wash_status_before, "
                " chain_version_baseline, wash_status_source_event) "
                "values (%s, %s, %s, 'available', 1, %s)",
                (
                    two_users["a"],
                    two_users["a_event"],
                    two_users["a_garment"],
                    b_event,
                ),
            )


def test_source_event_referenced_by_another_event_is_restricted(db, two_users):
    """ON DELETE RESTRICT：来源事件仍被**另一条**事件引用时不能删除。

    （同一条事件的明细会随事件级联删除，因此必须有独立事件作对比。）
    """
    with connect(db) as conn, conn.cursor() as cur:
        later_event = _event(cur, two_users["a"], "a-key-2")
        cur.execute(
            "insert into wear_event_items "
            "(user_id, event_id, garment_id, wash_status_before, "
            " chain_version_baseline, wash_status_source_event) "
            "values (%s, %s, %s, 'available', 1, %s)",
            (
                two_users["a"],
                later_event,
                two_users["a_garment"],
                two_users["a_event"],
            ),
        )

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "delete from wear_events where id = %s", (two_users["a_event"],)
            )
