"""版本化迁移测试（MVD §12）。

初始 schema.sql 是「幂等初始化」；之后的 DDL 变更必须走 migrations。
这里在**测试库**上模拟旧结构（T2.1 初版），再执行迁移，确认升级结果。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import apply_migrations, applied_versions, discover_migrations

OLD_SCHEMA_SQL = """
create table users (
    id uuid primary key default gen_random_uuid(),
    username text not null,
    username_lower text generated always as (lower(username)) stored,
    password_hash bytea not null,
    salt bytea not null,
    iterations integer not null,
    created_at timestamptz not null default now(),
    constraint users_username_unique unique (username_lower)
);
create table locations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references users (id) on delete cascade,
    name text not null,
    city text, latitude double precision, longitude double precision,
    is_current boolean not null default false,
    created_at timestamptz not null default now(),
    deleted_at timestamptz
);
create table garments (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references users (id) on delete cascade,
    location_id uuid not null references locations (id) on delete restrict,
    name text not null,
    category text not null,
    wash_status text not null,
    wash_state_version integer not null default 0,
    confirmation_status text not null default 'confirmed',
    ownership_status text not null default 'active',
    color text, style_tags text[], warmth_level integer, price_cents bigint,
    created_at timestamptz not null default now(),
    deleted_at timestamptz
);
create table outfit_plans (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references users (id) on delete cascade,
    location_id uuid not null references locations (id) on delete restrict,
    activity_tag text not null, reason text,
    created_at timestamptz not null default now()
);
create table outfit_plan_items (
    plan_id uuid not null references outfit_plans (id) on delete cascade,
    garment_id uuid not null references garments (id) on delete restrict,
    position integer not null,
    primary key (plan_id, garment_id)
);
create table wear_events (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references users (id) on delete cascade,
    beijing_date date not null, activity_tag text,
    status text not null default 'confirmed',
    idempotency_key text not null,
    created_at timestamptz not null default now(),
    confirmed_at timestamptz, revoked_at timestamptz,
    constraint wear_events_idempotency_unique unique (user_id, idempotency_key)
);
create table wear_event_items (
    event_id uuid not null references wear_events (id) on delete cascade,
    garment_id uuid not null references garments (id) on delete restrict,
    wash_status_before text not null,
    wash_status_source_event uuid,
    chain_version_baseline integer not null,
    primary key (event_id, garment_id)
);
"""


def _reset_to_old_schema(db):
    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")
        cur.execute(OLD_SCHEMA_SQL)


def _has_constraint(dsn: str, name: str) -> bool:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select 1 from pg_constraint where conname = %s", (name,))
        return cur.fetchone() is not None


def _has_column(dsn: str, table: str, column: str) -> bool:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select 1 from information_schema.columns "
            "where table_name = %s and column_name = %s",
            (table, column),
        )
        return cur.fetchone() is not None


def test_migrations_are_discovered_in_order():
    versions = [m.version for m in discover_migrations()]

    assert versions == sorted(versions)
    assert "001_multi_user_integrity.sql" in versions


def test_migration_upgrades_old_schema(db):
    _reset_to_old_schema(db)

    applied = apply_migrations(db)

    assert "001_multi_user_integrity.sql" in applied
    assert _has_column(db, "outfit_plan_items", "user_id")
    assert _has_column(db, "wear_event_items", "user_id")
    assert _has_constraint(db, "outfit_plan_items_plan_user_fkey")
    assert _has_constraint(db, "outfit_plan_items_garment_user_fkey")
    assert _has_constraint(db, "wear_event_items_event_user_fkey")
    assert _has_constraint(db, "wear_event_items_garment_user_fkey")
    assert _has_constraint(db, "wear_event_items_source_event_user_fkey")


def test_migration_is_not_reapplied(db):
    _reset_to_old_schema(db)
    first = apply_migrations(db)

    second = apply_migrations(db)

    assert first == ["001_multi_user_integrity.sql"]
    assert second == []
    assert "001_multi_user_integrity.sql" in applied_versions(db)


def test_migration_backfills_user_id_from_parent(db):
    _reset_to_old_schema(db)
    with psycopg.connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('legacy', %s, %s, 1) returning id",
            (b"\x00", b"\x00"),
        )
        user_id = cur.fetchone()[0]
        cur.execute(
            "insert into locations (user_id, name) values (%s, '宿舍') returning id",
            (user_id,),
        )
        location_id = cur.fetchone()[0]
        cur.execute(
            "insert into garments (user_id, location_id, name, category, wash_status) "
            "values (%s, %s, '旧数据', 'top', 'available') returning id",
            (user_id, location_id),
        )
        garment_id = cur.fetchone()[0]
        cur.execute(
            "insert into outfit_plans (user_id, location_id, activity_tag) "
            "values (%s, %s, '上课') returning id",
            (user_id, location_id),
        )
        plan_id = cur.fetchone()[0]
        cur.execute(
            "insert into outfit_plan_items (plan_id, garment_id, position) "
            "values (%s, %s, 0)",
            (plan_id, garment_id),
        )
        cur.execute(
            "insert into wear_events (user_id, beijing_date, idempotency_key) "
            "values (%s, '2026-12-10', 'legacy-key') returning id",
            (user_id,),
        )
        event_id = cur.fetchone()[0]
        cur.execute(
            "insert into wear_event_items "
            "(event_id, garment_id, wash_status_before, chain_version_baseline) "
            "values (%s, %s, 'available', 0)",
            (event_id, garment_id),
        )

    apply_migrations(db)

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select distinct user_id from outfit_plan_items")
        assert cur.fetchall() == [(user_id,)]
        cur.execute("select distinct user_id from wear_event_items")
        assert cur.fetchall() == [(user_id,)]


def test_migration_rejects_legacy_data_that_already_violates_ownership(db):
    """旧库里已存在的跨用户关联无法在升级时静默保留：迁移必须失败回滚。"""
    _reset_to_old_schema(db)
    with psycopg.connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('a', %s, %s, 1), ('b', %s, %s, 1) returning id",
            (b"\x00", b"\x00", b"\x00", b"\x00"),
        )
        a, b = [row[0] for row in cur.fetchall()]
        cur.execute(
            "insert into locations (user_id, name) values (%s, 'A'), (%s, 'B') "
            "returning id",
            (a, b),
        )
        a_loc, b_loc = [row[0] for row in cur.fetchall()]
        cur.execute(
            "insert into garments (user_id, location_id, name, category, wash_status) "
            "values (%s, %s, 'B 衣', 'top', 'available') returning id",
            (b, b_loc),
        )
        b_garment = cur.fetchone()[0]
        # 旧结构允许：A 的计划挂在 B 的地点下。
        cur.execute(
            "insert into outfit_plans (user_id, location_id, activity_tag) "
            "values (%s, %s, '上课') returning id",
            (a, b_loc),
        )
        a_plan = cur.fetchone()[0]

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        apply_migrations(db)

    assert "001_multi_user_integrity.sql" not in applied_versions(db)


def test_migration_enforces_cross_user_rejection_after_upgrade(db):
    _reset_to_old_schema(db)
    with psycopg.connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('a', %s, %s, 1), ('b', %s, %s, 1) returning id",
            (b"\x00", b"\x00", b"\x00", b"\x00"),
        )
        a, b = [row[0] for row in cur.fetchall()]
        cur.execute(
            "insert into locations (user_id, name) values (%s, 'A'), (%s, 'B') "
            "returning id",
            (a, b),
        )
        a_loc, b_loc = [row[0] for row in cur.fetchall()]
        cur.execute(
            "insert into garments (user_id, location_id, name, category, wash_status) "
            "values (%s, %s, 'B 衣', 'top', 'available') returning id",
            (b, b_loc),
        )
        b_garment = cur.fetchone()[0]
        cur.execute(
            "insert into outfit_plans (user_id, location_id, activity_tag) "
            "values (%s, %s, '上课') returning id",
            (a, a_loc),
        )
        a_plan = cur.fetchone()[0]

    apply_migrations(db)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into outfit_plan_items "
                "(user_id, plan_id, garment_id, position) values (%s, %s, %s, 0)",
                (a, a_plan, b_garment),
            )
