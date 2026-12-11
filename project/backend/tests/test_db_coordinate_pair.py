"""P1：地点坐标约束修复（迁移 003）。

原约束 `locations_coordinate_pair` 写成
`(lat is null and lng is null) or (lat between ... and lng between ...)`，
当其中一个为 NULL、另一个非 NULL 时，后半段求值为 NULL，CHECK 对 NULL 放行，
于是数据库允许「半对坐标」。应用层已拦截，但约束本身必须修好。

迁移口径：只改约束，不动数据；发现已有非法数据时整体失败回滚（Fail Closed，
与 MVD §11.5 对旧数据的处理一致）。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import apply_migrations, applied_versions, discover_migrations
from app.db.schema import load_schema_sql

MIGRATION = "003_locations_coordinate_pair.sql"
PAIR_CONSTRAINT = "locations_coordinate_pair_not_half"


def _constraint_def(dsn: str, name: str) -> str | None:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select pg_get_constraintdef(oid) from pg_constraint where conname = %s", (name,))
        row = cur.fetchone()
    return None if row is None else row[0]


def _user(conn) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('u', %s, %s, 1) returning id",
            (b"\x00", b"\x01"),
        )
        return str(cur.fetchone()[0])


def _insert_location(dsn: str, latitude, longitude) -> None:
    """直接插库，绕开应用层的校验——这里要测的正是数据库本身。"""
    with connect(dsn) as conn:
        owner = _user(conn)
        with conn.cursor() as cur:
            cur.execute(
                "insert into locations (user_id, name, latitude, longitude) "
                "values (%s, 'x', %s, %s)",
                (owner, latitude, longitude),
            )
        conn.commit()


# ---- 迁移本身 ----


def test_migration_is_discovered_and_ordered():
    versions = [m.version for m in discover_migrations()]
    assert MIGRATION in versions
    assert versions == sorted(versions)


def _seed_already_at_002(dsn: str) -> None:
    """模拟「已部署到 002 的库」：只差 003。

    `001_multi_user_integrity.sql` 是为**旧 schema** 写的（`alter table` 假定
    表已存在，且会重建被组合外键依赖的唯一键），在当前 schema.sql 之上重跑
    必然失败。真实升级路径就是「库已记录 001、002 → 只执行 003」。

    注意要显式删除 003 与它建的新约束：`schema.sql` 现在会播种全部版本，
    模拟「已到 002」必须把种子回退，不能只做 `on conflict do nothing`。
    """
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "create table if not exists schema_migrations ("
            "  version text primary key,"
            "  applied_at timestamptz not null default now())"
        )
        cur.execute(
            "insert into schema_migrations (version) values "
            "('001_multi_user_integrity.sql'), ('002_drop_session_expiry_check.sql') "
            "on conflict do nothing"
        )
        # 删除 003 **以及之后所有**迁移的记录与对象：模拟「停在 002」必须是
        # 版本列表的合法前缀，否则 _check_consistent 会正确拒绝。
        cur.execute(
            "delete from schema_migrations where version >= %s", (MIGRATION,)
        )
        cur.execute(
            "drop table if exists photo_file_deletions, photo_regions, "
            "photo_batch_images, photo_batches, garment_photos cascade"
        )
        # 把约束退回 003 之前的样子，否则 003 无事可做、断言无从验证。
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


def test_upgrading_from_002_applies_only_003(db):
    _seed_already_at_002(db)

    applied = apply_migrations(db)

    # 002 之后的全部迁移（含 003 及以后）；断言 003 在其中而不是唯一一个，
    # 这样以后新增迁移不必再改这条测试。
    assert MIGRATION in applied
    assert all(version >= MIGRATION for version in applied)
    assert _constraint_def(db, PAIR_CONSTRAINT) is not None
    assert _constraint_def(db, "locations_coordinate_pair") is None


def test_new_constraint_exists_and_old_one_is_gone(db):
    new_def = _constraint_def(db, PAIR_CONSTRAINT)
    old_def = _constraint_def(db, "locations_coordinate_pair")

    assert new_def is not None, "缺少新约束"
    assert "IS NULL" in new_def.upper()
    assert old_def is None, "旧的有缺陷约束必须被删除"


# ---- 约束语义（真实 PostgreSQL）----


def test_both_coordinates_null_is_allowed(db):
    _insert_location(db, None, None)


def test_both_valid_coordinates_are_allowed(db):
    _insert_location(db, 30.27, 120.15)


@pytest.mark.parametrize("lat,lng", [(30.27, None), (None, 120.15)])
def test_half_a_pair_is_rejected_by_the_database(db, lat, lng):
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_location(db, lat, lng)


@pytest.mark.parametrize(
    "lat,lng",
    [(91, 120.15), (-91, 120.15), (30.27, 181), (30.27, -181)],
)
def test_out_of_range_coordinates_are_rejected_by_the_database(db, lat, lng):
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_location(db, lat, lng)


@pytest.mark.parametrize("lat,lng", [(90, 180), (-90, -180)])
def test_boundary_coordinates_are_allowed(db, lat, lng):
    _insert_location(db, lat, lng)


def test_updating_an_existing_row_into_a_half_pair_is_rejected(db):
    """UPDATE 路径同样要拦，不能只拦 INSERT。"""
    with connect(db) as conn:
        owner = _user(conn)
        with conn.cursor() as cur:
            cur.execute(
                "insert into locations (user_id, name, latitude, longitude) "
                "values (%s, 'x', 30.27, 120.15) returning id",
                (owner,),
            )
            location_id = cur.fetchone()[0]
        conn.commit()

        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.cursor() as cur:
                cur.execute(
                    "update locations set longitude = null where id = %s",
                    (location_id,),
                )


# ---- 已有非法数据：Fail Closed ----


def test_migration_refuses_existing_half_pairs_and_rolls_back(db):
    """模拟「仍带旧约束、且已存在半对坐标」的库，只执行 003。

    这里直接跑 003 的 SQL 而不走 apply_migrations：001 是为旧 schema 写的，
    在这个最小库上重跑会因缺表失败，掩盖本测试真正要验的东西。
    """
    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")
        cur.execute(LEGACY_SCHEMA)
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('legacy', %s, %s, 1)",
            (b"\x00", b"\x01"),
        )
        cur.execute(
            "insert into locations (user_id, name, latitude, longitude) "
            "select id, '半对', null, 120.15 from users where username = 'legacy'"
        )

    sql = _migration_sql()
    with pytest.raises(psycopg.errors.CheckViolation):
        with psycopg.connect(db) as conn, conn.cursor() as cur:
            cur.execute(sql)

    # 失败必须整体回滚：旧数据还在、旧约束还在、没有留下新约束。
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from locations")
        assert cur.fetchone()[0] == 1
        cur.execute("select latitude, longitude from locations")
        assert cur.fetchone() == (None, 120.15)
    assert _constraint_def(db, PAIR_CONSTRAINT) is None
    assert _constraint_def(db, "locations_coordinate_pair") is not None


def _migration_sql() -> str:
    from importlib import resources

    return (
        resources.files("app.db.migrations")
        .joinpath(MIGRATION)
        .read_text(encoding="utf-8")
    )


LEGACY_SCHEMA = """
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
    deleted_at timestamptz,
    constraint locations_coordinate_pair check (
        (latitude is null and longitude is null)
        or (latitude between -90 and 90 and longitude between -180 and 180)
    )
);
"""
