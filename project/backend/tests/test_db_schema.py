"""T2.1 建表 DDL、连接与 init-db。

覆盖：表清单、外键、唯一约束、用户隔离相关索引、事务、init-db 幂等、
以及测试库 fail-closed。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect, load_test_database_url

EXPECTED_TABLES = {
    "users",
    "sessions",
    "locations",
    "garments",
    "outfit_plans",
    "outfit_plan_items",
    "wear_events",
    "wear_event_items",
    "model_calls",
    "event_logs",
}


def _table_names(dsn: str) -> set[str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
        return {row[0] for row in cur.fetchall()}


def _columns(dsn: str, table: str) -> dict[str, str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'public' and table_name = %s",
            (table,),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def _constraints(dsn: str, table: str) -> dict[str, str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select conname, contype from pg_constraint "
            "join pg_class on pg_class.oid = pg_constraint.conrelid "
            "where pg_class.relname = %s",
            (table,),
        )
        return dict(cur.fetchall())


# ---- 表结构 ----


def test_expected_tables_exist(db):
    assert EXPECTED_TABLES <= _table_names(db)


def test_garments_has_no_photo_column(db):
    columns = _columns(db, "garments")

    assert not any("photo" in name for name in columns), columns


def test_garments_has_wash_state_version(db):
    columns = _columns(db, "garments")

    assert columns["wash_state_version"].startswith("integer")
    assert columns["wash_status"] == "text"


def test_wear_event_items_carries_chain_fields(db):
    columns = _columns(db, "wear_event_items")

    for name in (
        "wash_status_before",
        "wash_status_source_event",
        "chain_version_baseline",
    ):
        assert name in columns, (name, sorted(columns))


def test_model_calls_has_no_free_text_columns(db):
    columns = set(_columns(db, "model_calls"))

    forbidden = {"prompt", "response", "raw_response", "prompt_text", "reply"}
    assert not (columns & forbidden), columns & forbidden


def test_wear_events_has_idempotency_key(db):
    assert "idempotency_key" in _columns(db, "wear_events")


# ---- 约束 ----


def test_unique_event_item_pair(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select count(*) from pg_indexes where tablename = 'wear_event_items' "
            "and indexdef ilike '%unique%' and indexdef ilike '%event_id%' "
            "and indexdef ilike '%garment_id%'"
        )
        assert cur.fetchone()[0] >= 1


def test_unique_user_idempotency_key(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select indexdef from pg_indexes where tablename = 'wear_events'"
        )
        defs = " ".join(row[0] for row in cur.fetchall())
        assert "unique" in defs.lower()
        assert "user_id" in defs and "idempotency_key" in defs


def test_foreign_keys_from_garments_to_users_and_locations(db):
    constraints = _constraints(db, "garments")

    assert sum(1 for kind in constraints.values() if kind == "f") >= 2


def test_sessions_store_only_token_hash(db):
    columns = _columns(db, "sessions")

    assert "token_hash" in columns
    assert "token" not in columns


def test_sessions_accept_an_expired_row_so_expiry_is_testable(db):
    """过期时间由应用层控制；数据库不得把「已过期会话」挡在 INSERT 之外。"""
    from datetime import datetime, timedelta, timezone

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('exp-y', %s, %s, 1) returning id",
            (b"\x00", b"\x00"),
        )
        user_id = cur.fetchone()[0]
        cur.execute(
            "insert into sessions (user_id, token_hash, expires_at) "
            "values (%s, %s, %s)",
            (user_id, b"expired", datetime.now(timezone.utc) - timedelta(hours=1)),
        )


def test_users_store_password_hash_not_password(db):
    columns = _columns(db, "users")

    assert "password_hash" in columns
    assert "salt" in columns
    assert "iterations" in columns
    assert "password" not in columns


def test_garments_have_user_id_everywhere_needed(db):
    for table in ("garments", "locations", "outfit_plans", "wear_events"):
        assert "user_id" in _columns(db, table), table


def _seed_user_and_location(cur) -> tuple[str, str]:
    cur.execute(
        "insert into users (username, password_hash, salt, iterations) "
        "values ('fk-user', %s, %s, 1) returning id",
        (b"\x00", b"\x00"),
    )
    user_id = cur.fetchone()[0]
    cur.execute(
        "insert into locations (user_id, name) values (%s, '宿舍') returning id",
        (user_id,),
    )
    return str(user_id), str(cur.fetchone()[0])


def test_database_enforces_foreign_key_for_garment_user(db):
    with connect(db) as conn, conn.cursor() as cur:
        _, location_id = _seed_user_and_location(cur)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into garments "
                "(user_id, name, category, location_id, wash_status) "
                "values (%s, %s, %s, %s, %s)",
                (
                    "00000000-0000-0000-0000-000000000000",
                    "t",
                    "top",
                    location_id,
                    "available",
                ),
            )


def test_category_check_constraint_rejects_unknown_value(db):
    with connect(db) as conn, conn.cursor() as cur:
        user_id, location_id = _seed_user_and_location(cur)

    with pytest.raises(psycopg.errors.CheckViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into garments "
                "(user_id, name, category, location_id, wash_status) "
                "values (%s, %s, %s, %s, %s)",
                (user_id, "帽子", "hat", location_id, "available"),
            )


def test_only_one_current_location_per_user(db):
    with connect(db) as conn, conn.cursor() as cur:
        user_id, location_id = _seed_user_and_location(cur)
        cur.execute(
            "update locations set is_current = true where id = %s", (location_id,)
        )

    with pytest.raises(psycopg.errors.UniqueViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into locations (user_id, name, is_current) "
                "values (%s, '家', true)",
                (user_id,),
            )


def test_unique_idempotency_key_per_user_blocks_duplicate_confirm(db):
    with connect(db) as conn, conn.cursor() as cur:
        user_id, _ = _seed_user_and_location(cur)
        cur.execute(
            "insert into wear_events (user_id, beijing_date, idempotency_key) "
            "values (%s, '2026-12-10', 'k-1')",
            (user_id,),
        )

    with pytest.raises(psycopg.errors.UniqueViolation):
        with connect(db) as conn, conn.cursor() as cur:
            cur.execute(
                "insert into wear_events (user_id, beijing_date, idempotency_key) "
                "values (%s, '2026-12-10', 'k-1')",
                (user_id,),
            )


# ---- init-db 幂等 ----


def test_init_db_is_idempotent(db):
    """重复 init-db 不报错、不重复记录版本。

    必须从真空库起：`db` 夹具用 `reset_public_schema` 建出了表却不写版本，
    那个状态（有业务表、无迁移记录）按 T2.4-R 的设计**必须拒绝**，
    不能拿来做幂等测试的起点。
    """
    import psycopg

    from app.db.connect import connect as _connect
    from app.db.schema import apply_schema

    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")

    apply_schema(db)
    apply_schema(db)

    assert EXPECTED_TABLES <= _table_names(db)
    with _connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*), count(distinct version) from schema_migrations")
        total, distinct = cur.fetchone()
    assert total == distinct


def test_wear_events_idempotency_key_is_required(db):
    """`(user_id, idempotency_key)` 唯一依赖 key 非空；列为 not null。"""
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select is_nullable from information_schema.columns "
            "where table_schema='public' and table_name='wear_events' "
            "and column_name='idempotency_key'"
        )
        assert cur.fetchone()[0] == "NO"


def test_category_check_constraint_lists_four_categories(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conname = 'garments_category_check'"
        )
        definition = cur.fetchone()[0]
    for category in ("top", "bottom", "dress", "shoes"):
        assert category in definition


# ---- 测试库 fail closed ----


def test_load_test_database_url_requires_variable(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe"
    )

    with pytest.raises(RuntimeError) as exc:
        load_test_database_url()

    assert "TEST_DATABASE_URL" in str(exc.value)


def test_load_test_database_url_refuses_same_database(monkeypatch):
    dsn = "postgresql://u:p@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("TEST_DATABASE_URL", dsn)
    monkeypatch.setenv("DATABASE_URL", dsn)

    with pytest.raises(RuntimeError):
        load_test_database_url()
