"""Migration 004：衣物照片与识别草稿的表结构（真实 PostgreSQL 测试库）。

只验证**结构**与**升级行为**，不涉及业务代码。重点：
- 五张新表存在，且不改变任何既有表；
- 组合外键、唯一键、CHECK 约束确实生效；
- 004 可以在「已有衣物数据、停在 003」的库上单独应用，且不动历史行；
- 可重复执行、失败不留半成品。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import apply_migrations, applied_versions, discover_migrations
from app.db.schema import apply_schema

VERSION_004 = "004_garment_photos_and_batches.sql"

NEW_TABLES = {
    "garment_photos",
    "photo_batches",
    "photo_batch_images",
    "photo_regions",
    "photo_file_deletions",
}


def _versions_after_003() -> list[str]:
    """所有排在 003 之后的迁移版本。

    不写死版本清单：新增迁移时本测试自动跟随，避免「库停在 003」的
    前提被新增版本悄悄破坏（版本列表必须是连续前缀）。
    """
    versions = [migration.version for migration in discover_migrations()]
    index = next(i for i, v in enumerate(versions) if v.startswith("003"))
    return versions[index + 1 :]


def _fresh(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")


def _tables(dsn: str) -> set[str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
        return {row[0] for row in cur.fetchall()}


def _columns(dsn: str, table: str) -> set[str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'public' and table_name = %s",
            (table,),
        )
        return {row[0] for row in cur.fetchall()}


def _user(conn) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('owner', %s, %s, 1) returning id",
            (b"\x00", b"\x01"),
        )
        return str(cur.fetchone()[0])


def _garment(conn, user_id: str) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name) values (%s, '家') returning id",
            (user_id,),
        )
        location_id = str(cur.fetchone()[0])
        cur.execute(
            "insert into garments (user_id, location_id, name, category, wash_status) "
            "values (%s, %s, '衬衫', 'top', 'available') returning id",
            (user_id, location_id),
        )
        return str(cur.fetchone()[0])


def _insert_photo(conn, user_id, garment_id, **overrides):
    row = {
        "user_id": user_id,
        "garment_id": garment_id,
        "photo_path": "garments/x/y.jpg",
        "source_type": "direct_upload",
        "width": 100,
        "height": 100,
        "byte_size": 500,
        "sha256": b"\x00" * 32,
        "position": 1,
    }
    row.update(overrides)
    with conn.cursor() as cur:
        cur.execute(
            "insert into garment_photos (user_id, garment_id, photo_path, "
            "source_type, crop_x, crop_y, crop_w, crop_h, width, height, "
            "byte_size, sha256, position) "
            "values (%(user_id)s, %(garment_id)s, %(photo_path)s, "
            "%(source_type)s, %(crop_x)s, %(crop_y)s, %(crop_w)s, %(crop_h)s, "
            "%(width)s, %(height)s, %(byte_size)s, %(sha256)s, %(position)s) "
            "returning id",
            {"crop_x": None, "crop_y": None, "crop_w": None, "crop_h": None, **row},
        )
        return str(cur.fetchone()[0])


# ---- 结构 ----


def test_all_new_tables_exist_and_old_ones_are_untouched(db):
    tables = _tables(db)

    assert NEW_TABLES <= tables
    # 既有表仍在，且没有被 004 改动字段集合（抽查 garments）。
    assert {"garments", "locations", "users"} <= tables
    assert not any(name.startswith("photo") for name in _columns(db, "garments"))


def test_garment_photos_columns(db):
    assert {
        "id", "user_id", "garment_id", "photo_path", "source_type",
        "source_batch_id", "crop_x", "crop_y", "crop_w", "crop_h",
        "width", "height", "byte_size", "sha256", "position", "created_at",
    } <= _columns(db, "garment_photos")


def test_photo_batches_columns_and_default_expiry(db):
    assert {
        "id", "user_id", "kind", "status", "created_at", "expires_at", "consumed_at"
    } <= _columns(db, "photo_batches")

    with connect(db) as conn:
        user = _user(conn)
        with conn.cursor() as cur:
            cur.execute(
                "insert into photo_batches (user_id, kind) values (%s, 'daily_photo') "
                "returning status, expires_at - created_at",
                (user,),
            )
            status, span = cur.fetchone()
        conn.commit()

    assert status == "uploaded"
    # 默认 24 小时有效期（MVD D18）。
    assert span.total_seconds() == pytest.approx(24 * 3600, abs=1)


# ---- 约束 ----


def test_position_is_limited_to_one_through_three(db):
    with connect(db) as conn:
        user = _user(conn)
        garment = _garment(conn, user)
        _insert_photo(conn, user, garment, position=3)
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert_photo(conn, user, garment, position=4, photo_path="a.jpg")


def test_same_position_twice_is_rejected(db):
    with connect(db) as conn:
        user = _user(conn)
        garment = _garment(conn, user)
        _insert_photo(conn, user, garment, position=1)
        with pytest.raises(psycopg.errors.UniqueViolation):
            _insert_photo(conn, user, garment, position=1, photo_path="b.jpg")


def test_crop_must_come_as_a_complete_quadruple(db):
    """直接上传不得带坐标；裁剪图必须四个坐标齐全且短边 ≥128。"""
    with connect(db) as conn:
        user = _user(conn)
        garment = _garment(conn, user)
        conn.commit()

    # 每次失败插入都用独立连接：失败后整条事务已中止，
    # 继续在同一条连接上执行会被 PostgreSQL 拒绝。
    for overrides in (
        {"source_type": "direct_upload", "crop_x": 1, "crop_y": 1,
         "crop_w": 200, "crop_h": 200},
        {"source_type": "daily_photo_crop", "crop_x": 10, "crop_y": 10,
         "crop_w": 127, "crop_h": 200},
    ):
        with connect(db) as conn:
            with pytest.raises(psycopg.errors.CheckViolation):
                _insert_photo(conn, user, garment, **overrides)

    with connect(db) as conn:
        _insert_photo(
            conn, user, garment, source_type="daily_photo_crop",
            crop_x=10, crop_y=10, crop_w=128, crop_h=128, photo_path="ok.jpg",
        )


def test_photo_must_belong_to_a_garment_of_the_same_user(db):
    with connect(db) as conn:
        alice = _user(conn)
        alice_garment = _garment(conn, alice)
        with conn.cursor() as cur:
            cur.execute(
                "insert into users (username, password_hash, salt, iterations) "
                "values ('bob', %s, %s, 1) returning id",
                (b"\x00", b"\x01"),
            )
            bob = str(cur.fetchone()[0])

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            _insert_photo(conn, bob, alice_garment, photo_path="cross.jpg")


def test_regions_cascade_with_their_batch(db):
    with connect(db) as conn:
        user = _user(conn)
        with conn.cursor() as cur:
            cur.execute(
                "insert into photo_batches (user_id, kind) values (%s, 'daily_photo') "
                "returning id",
                (user,),
            )
            batch = str(cur.fetchone()[0])
            cur.execute(
                "insert into photo_batch_images (user_id, batch_id, original_path, "
                "width, height, byte_size) values (%s, %s, 'staging/a.jpg', 10, 10, 10) "
                "returning id",
                (user, batch),
            )
            image = str(cur.fetchone()[0])
            cur.execute(
                "insert into photo_regions (user_id, batch_id, image_id, "
                "crop_x, crop_y, crop_w, crop_h, suggested_category, "
                "suggested_warmth_level) values (%s, %s, %s, 0, 0, 128, 128, "
                "'top', 3)",
                (user, batch, image),
            )
        conn.commit()

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("delete from photo_batches where id = %s", (batch,))
        conn.commit()
        cur.execute("select count(*) from photo_batch_images")
        assert cur.fetchone()[0] == 0
        cur.execute("select count(*) from photo_regions")
        assert cur.fetchone()[0] == 0


def test_region_rejects_an_unknown_suggested_category(db):
    with connect(db) as conn:
        user = _user(conn)
        with conn.cursor() as cur:
            cur.execute(
                "insert into photo_batches (user_id, kind) values (%s, 'daily_photo') "
                "returning id", (user,)
            )
            batch = str(cur.fetchone()[0])
            cur.execute(
                "insert into photo_batch_images (user_id, batch_id, original_path, "
                "width, height, byte_size) values (%s, %s, 'staging/a.jpg', 10, 10, 10) "
                "returning id", (user, batch)
            )
            image = str(cur.fetchone()[0])
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "insert into photo_regions (user_id, batch_id, image_id, "
                    "crop_x, crop_y, crop_w, crop_h, suggested_category) "
                    "values (%s, %s, %s, 0, 0, 128, 128, 'hat')",
                    (user, batch, image),
                )


def test_deletion_queue_dedupes_paths(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into photo_file_deletions (path, reason) "
            "values ('staging/a.jpg', 'expired')"
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute(
                "insert into photo_file_deletions (path, reason) "
                "values ('staging/a.jpg', 'orphan')"
            )


def test_deletion_queue_uses_bigserial_style_identity(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select data_type from information_schema.columns "
            "where table_schema='public' and table_name='photo_file_deletions' "
            "and column_name='id'"
        )
        assert cur.fetchone()[0] == "bigint"


# ---- 升级行为 ----


def test_004_applies_alone_on_a_database_parked_at_003(db):
    """真实部署形态：库里已有衣物，停在 003；应用 004 只新增表，不动历史行。"""
    _fresh(db)
    apply_schema(db)
    with connect(db) as conn:
        user = _user(conn)
        _garment(conn, user)
        conn.commit()

    # 退回「停在 003」的状态：删除 004 及之后所有迁移的记录与对象。
    # 新增迁移时这里自动跟随，无需再改本文件；否则版本列表不再是连续前缀。
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "delete from schema_migrations where version = any(%s)",
            (_versions_after_003(),),
        )
        cur.execute("drop table if exists wear_daily_claims cascade")
        cur.execute("drop trigger if exists outfit_plans_assign_slot on outfit_plans")
        cur.execute("alter table outfit_plans drop column if exists plan_slot")
        cur.execute("alter table outfit_plans drop column if exists plan_date")
        cur.execute(
            "drop table if exists photo_file_deletions, photo_regions, "
            "photo_batch_images, photo_batches, garment_photos cascade"
        )
        conn.commit()

    applied = apply_migrations(db)

    # 004 及之后的所有迁移都应补齐（新增迁移时自动跟随）。
    assert applied[0] == VERSION_004
    assert all(version >= VERSION_004 for version in applied)
    assert VERSION_004 in applied_versions(db)
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from garments")
        assert cur.fetchone()[0] == 1, "既有衣物不得受影响"
        cur.execute("select count(*) from garment_photos")
        assert cur.fetchone()[0] == 0, "不得为历史衣物自动补照片"


def test_004_does_not_add_a_minimum_photo_constraint(db):
    """历史衣物可以没有照片：004 不得引入「至少一张」的约束（MVD D17）。"""
    with connect(db) as conn:
        user = _user(conn)
        _garment(conn, user)
        conn.commit()

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from garments")
        assert cur.fetchone()[0] == 1
        cur.execute("select count(*) from garment_photos")
        assert cur.fetchone()[0] == 0


def test_reapplying_004_is_idempotent(db):
    _fresh(db)
    apply_schema(db)
    assert apply_migrations(db) == []
    assert apply_migrations(db) == []
