"""迁移 007：衣物品类扩展为 7 类（真实 PostgreSQL）。

覆盖：约束放宽、旧四类仍然合法、非法类别仍被拒绝、重复执行安全。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect

NEW_CATEGORIES = ("outerwear", "bag", "accessories")
OLD_CATEGORIES = ("top", "bottom", "dress", "shoes")


@pytest.fixture()
def user_id(db) -> str:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values ('cat007', %s, %s, 1) returning id",
            (b"\x00", b"\x01"),
        )
        created = str(cur.fetchone()[0])
        cur.execute(
            "insert into locations (user_id, name) values (%s, '家') returning id",
            (created,),
        )
        location = str(cur.fetchone()[0])
        conn.commit()
    return created, location


def _insert(cur, user_id: str, location_id: str, category: str) -> None:
    cur.execute(
        "insert into garments "
        "(user_id, name, category, location_id, wash_status) "
        "values (%s, %s, %s, %s, 'available')",
        (user_id, "衣物-" + category, category, location_id),
    )


def test_all_seven_categories_are_accepted(db, user_id):
    uid, lid = user_id
    with connect(db) as conn, conn.cursor() as cur:
        for category in OLD_CATEGORIES + NEW_CATEGORIES:
            _insert(cur, uid, lid, category)
        conn.commit()
        cur.execute("select category from garments order by category")
        stored = {row[0] for row in cur.fetchall()}
    assert stored == set(OLD_CATEGORIES + NEW_CATEGORIES)


def test_unknown_category_is_still_rejected(db, user_id):
    uid, lid = user_id
    with connect(db) as conn, conn.cursor() as cur:
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert(cur, uid, lid, "hat")
        conn.rollback()


def test_the_constraint_is_named_and_reapplying_is_safe(db, user_id):
    """迁移可重复执行：再跑一次 007 的 SQL 不应报错。"""
    from importlib import resources

    sql = resources.files("app.db.migrations").joinpath(
        "007_garment_category_expansion.sql"
    ).read_text(encoding="utf-8")

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(sql)
        cur.execute(sql)
        conn.commit()
        cur.execute(
            "select conname from pg_constraint "
            "where connamespace = 'public'::regnamespace "
            "and conname = 'garments_category_check'"
        )
        assert cur.fetchone() is not None


def test_photo_regions_accepts_the_new_categories(db):
    """识别草稿的建议类别同步放宽（表结构不比正式衣物更严格）。"""
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conname = 'photo_regions_category_known'"
        )
        definition = cur.fetchone()[0]
    for category in NEW_CATEGORIES:
        assert category in definition
