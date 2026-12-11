"""T2.4-R：初始化与迁移的安全审查（真实 PostgreSQL）。

暴露的 P0 缺陷：`schema.sql` **无条件**播种全部迁移版本。这使得
- 在已到 002 的库上执行 `init-db`，会把尚未执行的 003 登记为已应用，
  而库里根本没有 003 的约束——版本记录与结构脱节，且 `migrate` 再也不会补。
- 在「有业务表但没有版本记录」的库上执行 `init-db`，会静默假定这是全新库。

已批准的设计要求（项目负责人 T2.4-R）：
- 全新数据库可以建立 baseline。
- 已有迁移记录的数据库**不能**自动补齐版本。
- 有业务表但没有迁移记录时必须**安全拒绝**自动 baseline。
- 未知或不一致版本必须**安全拒绝**。
- baseline 必须与实际 migration 发现结果一致。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import (
    MigrationStateError,
    apply_migrations,
    applied_versions,
    discover_migrations,
)
from app.db.schema import apply_schema, load_schema_sql

ALL_VERSIONS = [m.version for m in discover_migrations()]
CURRENT = ALL_VERSIONS[-1]
def _up_to(prefix: str) -> list[str]:
    """返回版本号以 `prefix` 开头的那个迁移及之前的所有版本。

    用前缀而不是字符串大小比较：`"002_drop_..."` 按字典序大于 `"002"`，
    直接比较会把 002 本身排除掉。
    """
    index = next(i for i, v in enumerate(ALL_VERSIONS) if v.startswith(prefix))
    return ALL_VERSIONS[: index + 1]


#: 已到 002 的旧库应有的版本记录（随新增迁移自动跟随）
THROUGH_002 = _up_to("002")
#: 002 之后待补的迁移（随新增迁移自动跟随）
PENDING_AFTER_002 = ALL_VERSIONS[len(THROUGH_002):]
BUSINESS_TABLES = (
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
)


def _fresh(db: str) -> None:
    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")


def _versions(db: str) -> list[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select version from schema_migrations order by version")
        return [row[0] for row in cur.fetchall()]


def _constraints(db: str, prefix: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select conname from pg_constraint "
            "where connamespace = 'public'::regnamespace and conname like %s",
            (prefix + "%",),
        )
        return {row[0] for row in cur.fetchall()}


def _tables(db: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
        return {row[0] for row in cur.fetchall()}


def _roll_back_to_002(db: str) -> None:
    """把一个完整的库退回到「已应用 001、002」的真实状态。

    新增迁移后，模拟旧库要同时撤销**所有** 003 之后迁移的版本记录与结构，
    否则版本列表不再是前缀，`_check_consistent` 会正确地拒绝。
    """
    later = [v for v in ALL_VERSIONS if v >= "003"]
    with connect(db) as conn, conn.cursor() as cur:
        for version in later:
            cur.execute("delete from schema_migrations where version = %s", (version,))
        cur.execute(
            "drop table if exists photo_file_deletions, photo_regions, "
            "photo_batch_images, photo_batches, garment_photos cascade"
        )
        cur.execute(
            "alter table locations drop constraint if exists "
            "locations_coordinate_pair_not_half"
        )
        cur.execute(
            "alter table locations drop constraint if exists locations_coordinate_pair"
        )
        cur.execute(
            "alter table locations add constraint locations_coordinate_pair "
            "check ((latitude is null and longitude is null) "
            "or (latitude between -90 and 90 and longitude between -180 and 180))"
        )
        conn.commit()


# ---- 场景 A：全新数据库 ----


def test_fresh_database_gets_a_baseline_and_migrate_is_a_noop(db):
    _fresh(db)

    apply_schema(db)
    assert _versions(db) == ALL_VERSIONS
    assert _tables(db) >= set(BUSINESS_TABLES)

    assert apply_migrations(db) == []
    assert apply_migrations(db) == []
    assert _versions(db) == ALL_VERSIONS


def test_baseline_equals_the_discovered_migrations(db):
    _fresh(db)
    apply_schema(db)
    assert _versions(db) == sorted(ALL_VERSIONS)


# ---- 场景 B：已到 002 的库执行 init-db ----


def test_init_db_does_not_register_migrations_that_were_never_applied(db):
    """P0 回归：init-db 不得把未执行的 003 标记为已应用。"""
    _fresh(db)
    apply_schema(db)
    _roll_back_to_002(db)
    assert _versions(db) == THROUGH_002
    assert "locations_coordinate_pair" in _constraints(db, "locations_coordinate")

    apply_schema(db)

    assert _versions(db) == THROUGH_002, (
        "init-db 不得补齐缺失的版本记录"
    )
    assert "locations_coordinate_pair_not_half" not in _constraints(
        db, "locations_coordinate"
    ), "结构没变，版本就不该变"


def test_init_db_leaves_an_existing_database_migratable(db):
    """init-db 之后，migrate 仍然能把 002 库升级到 003。"""
    _fresh(db)
    apply_schema(db)
    _roll_back_to_002(db)
    apply_schema(db)

    applied = apply_migrations(db)

    assert applied == PENDING_AFTER_002
    assert "locations_coordinate_pair_not_half" in _constraints(
        db, "locations_coordinate"
    )


# ---- 场景 C：002 库直接 migrate ----


def test_migrate_on_a_002_database_applies_only_the_missing_one(db):
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('kept', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude) "
            "select id, '旧地点', 30.27, 120.15 from users where username = 'kept'"
        )
        conn.commit()
    _roll_back_to_002(db)

    applied = apply_migrations(db)

    assert applied == PENDING_AFTER_002
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select name, latitude, longitude from locations")
        assert cur.fetchall() == [("旧地点", 30.27, 120.15)]
        cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conname = 'locations_coordinate_pair_not_half'"
        )
        definition = cur.fetchone()[0]
    assert "IS NOT NULL" in definition.upper()


# ---- 场景 D：有业务表但没有版本记录 ----


def test_init_db_refuses_a_database_with_tables_but_no_migration_history(db):
    """有业务表却没有版本记录，不能静默当作全新库。"""
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("drop table schema_migrations")
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('biz', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        conn.commit()

    with pytest.raises(MigrationStateError):
        apply_schema(db)

    # 拒绝的关键是「没有假装应用过任何迁移」；簿记表本身可以存在。
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select to_regclass('public.schema_migrations')")
        assert cur.fetchone()[0] is not None
    assert _versions(db) == []


def test_init_db_still_works_on_a_truly_empty_database(db):
    """拒绝只针对「已有表」；真空库必须仍能初始化。"""
    _fresh(db)
    apply_schema(db)
    assert _tables(db) >= set(BUSINESS_TABLES)


# ---- 场景 E：版本不一致 ----


def test_migrate_refuses_an_unknown_recorded_version(db):
    """库里记录了不存在的迁移版本 → 安全拒绝，不静默忽略。"""
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into schema_migrations (version) values ('999_ghost.sql')"
        )
        conn.commit()

    with pytest.raises(MigrationStateError):
        apply_migrations(db)


def test_migrate_refuses_a_missing_intermediate_version(db):
    """缺了中间版本而后续版本已记录 → 顺序被破坏，安全拒绝。"""
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "delete from schema_migrations where version = %s", (ALL_VERSIONS[1],)
        )
        conn.commit()

    with pytest.raises(MigrationStateError):
        apply_migrations(db)


def test_schema_sql_has_no_hardcoded_version_list_to_drift(db):
    """版本事实只能来自 `discover_migrations()`。

    旧实现把版本号硬编码进 schema.sql，于是「新增迁移但忘了同步列表」
    成为一颗静默炸弹。现在 schema.sql 一个版本字面量都没有，
    这类漂移在结构上不可能发生。
    """
    sql = load_schema_sql()

    for version in ALL_VERSIONS:
        assert version not in sql, (
            f"schema.sql 不应出现迁移版本字面量 {version}；"
            "版本列表必须只来自 discover_migrations()"
        )


def test_baseline_records_exactly_the_discovered_migrations(db):
    _fresh(db)
    apply_schema(db)
    assert _versions(db) == sorted(ALL_VERSIONS)


def test_init_db_refuses_when_a_recorded_version_does_not_exist_on_disk(db):
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into schema_migrations (version) values ('999_ghost.sql')"
        )
        conn.commit()

    with pytest.raises(MigrationStateError):
        apply_schema(db)


# ---- 场景 F：迁移失败 ----


def test_failed_migration_rolls_back_and_stays_recoverable(db):
    import os
    from importlib import resources

    _fresh(db)
    apply_schema(db)
    _roll_back_to_002(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('dirty', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude) "
            "select id, '半对', null, 120.15 from users where username = 'dirty'"
        )
        conn.commit()

    with pytest.raises(psycopg.errors.CheckViolation):
        apply_migrations(db)

    assert _versions(db) == THROUGH_002
    assert "locations_coordinate_pair_not_half" not in _constraints(
        db, "locations_coordinate"
    )
    # 修好脏数据后仍可继续升级
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("delete from locations where name = '半对'")
        conn.commit()
    assert apply_migrations(db) == PENDING_AFTER_002


# ---- 场景 G：正式库护栏 ----


def test_init_db_refuses_the_production_database_name():
    import os

    from app.db.connect import DatabaseConfigError
    from app.db.schema import reset_public_schema

    prod = (os.environ.get("DATABASE_URL") or "").strip()
    if not prod:
        pytest.skip("没有 DATABASE_URL")

    with pytest.raises(DatabaseConfigError):
        reset_public_schema(prod)
