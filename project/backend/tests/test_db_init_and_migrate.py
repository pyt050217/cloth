"""初始化与升级的统一：全新库 `init-db` 后再 `migrate` 必须干净通过。

根因：`schema.sql` 已经包含 001 的全部成果（组合外键与 `(user_id, id)` 唯一键），
但 `init-db` 不写 `schema_migrations`。于是新库「结构 = 001 之后，版本记录 = 空」，
再跑 `migrate` 会重放 001，在
`alter table locations drop constraint locations_user_id_id_key` 处撞上
子表组合外键的依赖而失败。

修复口径（方案 A）：`schema.sql` 末尾播种当前的迁移版本，使 `init-db`
如实产出「结构已到此版本」的库。配套一条一致性测试，防止以后新增迁移
却忘了同步播种列表。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import apply_migrations, applied_versions, discover_migrations
from app.db.schema import apply_schema, load_schema_sql


def _all_versions() -> list[str]:
    return [m.version for m in discover_migrations()]


def _up_to(prefix: str) -> list[str]:
    """版本号以 `prefix` 开头的那一个及之前的所有版本（含本身）。

    不能直接用字符串比较：`"002_drop_..."` 按字典序大于 `"002"`。
    """
    versions = _all_versions()
    index = next(i for i, v in enumerate(versions) if v.startswith(prefix))
    return versions[: index + 1]


def _fresh_database(db: str) -> None:
    """模拟「空数据库」：清掉 public 与簿记表。"""
    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")


def _seeded_versions(db: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select version from schema_migrations order by version")
        return {row[0] for row in cur.fetchall()}


def _tables(db: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
        return {row[0] for row in cur.fetchall()}


# ---- 一致性：播种列表必须覆盖全部迁移 ----


def test_schema_seeds_every_discovered_migration(db):
    """`schema.sql` 的播种列表必须等于全部迁移文件。

    以后新增 `004_*.sql` 却忘了同步 `schema.sql` 时，这条会立刻失败——
    这正是方案 A 唯一的维护耦合点，用测试兜住。
    """
    discovered = {m.version for m in discover_migrations()}

    _fresh_database(db)
    apply_schema(db)

    assert _seeded_versions(db) == discovered


# ---- A：全新数据库 ----


def test_init_db_on_a_fresh_database_creates_the_schema(db):
    _fresh_database(db)

    apply_schema(db)

    assert _tables(db) >= {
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
    assert "sessions_expiry_after_creation" not in _constraint_names(db, "sessions")


def test_migrate_after_init_db_on_a_fresh_database_is_a_noop(db):
    """关键回归：这条在修复前会抛 DependentObjectsStillExist。"""
    _fresh_database(db)
    apply_schema(db)

    applied = apply_migrations(db)

    assert applied == []
    assert _seeded_versions(db) == {m.version for m in discover_migrations()}


def test_structure_after_init_db_matches_a_migrated_database(db):
    """`init-db` 产出的结构必须与「旧库跑完全部迁移」的结构一致。

    比对范围限定在 001 负责的多用户完整性结构（组合外键与 `(user_id, id)`
    唯一键）。不能比对全库：`OLD_SCHEMA_SQL` 是子集，它本来就没有
    `sessions` / `model_calls` / `event_logs` 以及各 CHECK 约束，
    升级路径也从未补这些——那是既存差异，与本修复无关。
    """
    _fresh_database(db)
    apply_schema(db)
    from_init = _integrity_fingerprint(db)

    _fresh_database(db)
    _build_legacy_then_migrate(db)
    from_migrate = _integrity_fingerprint(db)

    assert from_init == from_migrate
    assert from_init, "指纹为空说明比对没有真正生效"


INTEGRITY_CONSTRAINTS = frozenset(
    {
        "locations_user_id_id_key",
        "garments_user_id_id_key",
        "outfit_plans_user_id_id_key",
        "wear_events_user_id_id_key",
        "garments_user_location_fkey",
        "outfit_plans_user_location_fkey",
        "outfit_plan_items_plan_user_fkey",
        "outfit_plan_items_garment_user_fkey",
        "wear_event_items_event_user_fkey",
        "wear_event_items_garment_user_fkey",
        "wear_event_items_source_event_user_fkey",
    }
)


def _build_legacy_then_migrate(db: str) -> None:
    """把库造成旧结构，再走 001→002→003。"""
    from tests.test_db_migrate import OLD_SCHEMA_SQL

    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(OLD_SCHEMA_SQL)
    apply_migrations(db)


def _integrity_fingerprint(db: str) -> set[tuple[str, str]]:
    """多用户完整性约束的「名字 + 定义」指纹。"""
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select conname, pg_get_constraintdef(oid) "
            "from pg_constraint where connamespace = 'public'::regnamespace"
        )
        return {
            (name, definition)
            for name, definition in cur.fetchall()
            if name in INTEGRITY_CONSTRAINTS
        }


def _constraint_names(db: str, table: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select conname from pg_constraint where conrelid = %s::regclass",
            (f"public.{table}",),
        )
        return {row[0] for row in cur.fetchall()}


# ---- B：已有数据库（已到 002）----


def _roll_back_to_002(db: str) -> None:
    """把完整的库退回「已应用 001、002」的真实状态。

    新迁移加入后，模拟旧库必须同时撤销该迁移的版本记录与结构，
    否则版本列表不再是前缀，`_check_consistent` 会（正确地）拒绝。
    """
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "delete from schema_migrations "
            "where version in ("
            "  '003_locations_coordinate_pair.sql',"
            "  '004_garment_photos_and_batches.sql',"
            "  '005_garment_photo_deletion_reason.sql',"
            "  '006_daily_outfits_and_wear_unique.sql')"
        )
        cur.execute(
            "drop table if exists photo_file_deletions, photo_regions, "
            "photo_batch_images, photo_batches, garment_photos cascade"
        )
        cur.execute("drop table if exists wear_daily_claims cascade")
        cur.execute("drop trigger if exists outfit_plans_assign_slot on outfit_plans")
        cur.execute("alter table outfit_plans drop column if exists plan_slot")
        cur.execute("alter table outfit_plans drop column if exists plan_date")
        cur.execute(
            "alter table locations drop constraint if exists "
            "locations_coordinate_pair_not_half"
        )
        cur.execute(
            "alter table locations add constraint locations_coordinate_pair "
            "check ((latitude is null and longitude is null) "
            "or (latitude between -90 and 90 and longitude between -180 and 180))"
        )
        conn.commit()


def test_existing_002_database_upgrades_to_003(db):
    _fresh_database(db)
    apply_schema(db)
    # 退回到「只应用到 002」的状态，模拟真实已部署库
    _roll_back_to_002(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('existing', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude) "
            "select id, '旧地点', 30.27, 120.15 from users where username = 'existing'"
        )
        conn.commit()

    applied = apply_migrations(db)

    # 002 之后的每个迁移都应在此补齐（新增迁移时本断言自动跟随，不必再改）。
    assert applied == _all_versions()[len(_up_to("002")):]
    # 已有数据必须原样保留
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select name, latitude, longitude from locations")
        assert cur.fetchall() == [("旧地点", 30.27, 120.15)]


# ---- C：幂等性 ----


def test_init_db_is_idempotent(db):
    _fresh_database(db)
    apply_schema(db)
    before = _seeded_versions(db)

    apply_schema(db)

    assert _seeded_versions(db) == before


def test_migrate_is_idempotent_after_init_db(db):
    _fresh_database(db)
    apply_schema(db)

    assert apply_migrations(db) == []
    assert apply_migrations(db) == []


def test_repeated_init_then_migrate_keeps_version_rows_unique(db):
    _fresh_database(db)
    for _ in range(3):
        apply_schema(db)
    apply_migrations(db)

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*), count(distinct version) from schema_migrations")
        total, distinct = cur.fetchone()
    assert total == distinct


# ---- 失败回滚 ----


def test_failed_migration_rolls_back_and_records_nothing(db):
    """003 在一个含半对坐标的库上必然失败：数据与版本都不得被改动。"""
    _fresh_database(db)
    apply_schema(db)
    _roll_back_to_002(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('dirty', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        # 旧约束放行的半对坐标
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude) "
            "select id, '半对', null, 120.15 from users where username = 'dirty'"
        )
        conn.commit()

    with pytest.raises(psycopg.errors.CheckViolation):
        apply_migrations(db)

    assert "003_locations_coordinate_pair.sql" not in applied_versions(db)
    assert "locations_coordinate_pair_not_half" not in _constraint_names(db, "locations")
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from locations")
        assert cur.fetchone()[0] == 1


# ---- 护栏 ----


def test_reset_guard_still_refuses_the_production_database():
    """D 安全：破坏性操作仍被库名护栏拦在 DROP 之前。"""
    import os

    from app.db.connect import DatabaseConfigError
    from app.db.schema import reset_public_schema

    prod = (os.environ.get("DATABASE_URL") or "").strip()
    if not prod:
        pytest.skip("没有 DATABASE_URL，无法验证护栏")

    with pytest.raises(DatabaseConfigError):
        reset_public_schema(prod)
