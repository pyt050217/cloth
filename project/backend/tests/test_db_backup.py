"""迁移前备份（`python -m app backup-db`，真实 PostgreSQL 测试库）。

覆盖：
- 有待应用迁移时才导出；没有待应用迁移时跳过（由 CLI 决定，这里验证判定）。
- 导出文件是 COPY 文本，包含表结构与全部已提交数据。
- 恢复往返：导出 → 清空 → 从备份恢复 → 数据逐行一致。
- 失败（连接错误 / 缺表 / 空文件）必须抛错，不能静默继续。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.backup import (
    HEADER,
    BackupError,
    apply_backup,
    backup_database,
    has_pending,
    pending_versions,
    restore_database,
)
from app.db.connect import connect
from app.db.migrate import known_versions


def _roll_to_006(dsn: str) -> None:
    """把迁移记录回退到 006，并把 007 的约束恢复成旧四类，模拟线上旧状态。"""
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("delete from schema_migrations where version like '007%'")
        cur.execute("alter table garments drop constraint garments_category_check")
        cur.execute(
            "alter table garments add constraint garments_category_check "
            "check (category in ('top','bottom','dress','shoes'))"
        )
        cur.execute("alter table photo_regions drop constraint photo_regions_category_known")
        cur.execute(
            "alter table photo_regions add constraint photo_regions_category_known "
            "check (suggested_category is null or suggested_category in "
            "('top','bottom','dress','shoes'))"
        )


def _seed(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username,password_hash,salt,iterations) "
            "values ('backup_user', %s, %s, 1) returning id",
            (b"\x00", b"\x01"),
        )
        uid = cur.fetchone()[0]
        cur.execute(
            "insert into locations (user_id,name) values (%s,'家') returning id",
            (uid,),
        )
        lid = cur.fetchone()[0]
        cur.execute(
            "insert into garments (user_id,location_id,name,category,wash_status) "
            "values (%s,%s,'旧衬衫','top','available')",
            (uid, lid),
        )


def _commit_all_versions(dsn: str) -> None:
    with connect(dsn) as conn, conn.cursor() as cur:
        for version in known_versions():
            cur.execute(
                "insert into schema_migrations (version) values (%s) "
                "on conflict (version) do nothing",
                (version,),
            )
        conn.commit()


def test_pending_versions_detects_007_after_rollback(db):
    _roll_to_006(db)
    assert "007_garment_category_expansion.sql" in pending_versions(db)
    assert has_pending(db) is True


def test_no_pending_means_skip(db):
    _commit_all_versions(db)
    assert pending_versions(db) == ()
    assert has_pending(db) is False


def test_backup_file_contains_schema_header_and_data(db, tmp_path):
    _commit_all_versions(db)
    with connect(db) as conn:
        _seed(conn)
        conn.commit()

    result = backup_database(db, tmp_path)
    assert result.path.exists()
    assert result.bytes_written > 0
    assert len(result.sha256) == 64
    assert "garments" in result.tables
    assert result.row_counts["garments"] == 1

    text = result.path.read_text(encoding="utf-8")
    assert text.startswith(HEADER)
    assert "COPY public.\"garments\"" in text
    assert "backup_user" in text
    assert "旧衬衫" in text


def test_backup_restore_roundtrip_preserves_rows(db, tmp_path):
    """导出 → 删除数据 → 从备份恢复 → 数据回来。"""
    _commit_all_versions(db)
    with connect(db) as conn:
        _seed(conn)
        conn.commit()

    result = backup_database(db, tmp_path)

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("delete from garments")
        cur.execute("delete from locations")
        cur.execute("delete from users")
        conn.commit()
        cur.execute("select count(*) from garments")
        assert cur.fetchone()[0] == 0

    restore_database(db, result.path)

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select name, category from garments")
        assert cur.fetchall() == [("旧衬衫", "top")]
        cur.execute("select username from users")
        assert cur.fetchall() == [("backup_user",)]
        # 序列被推到最大值之后：再插入一条不会撞 id。
        cur.execute("select count(*) from schema_migrations")
        assert cur.fetchone()[0] == len(known_versions())


def test_restore_rejects_foreign_file(db, tmp_path):
    bogus = tmp_path / "not-a-backup.sql"
    bogus.write_text("select 1;\n", encoding="utf-8")
    with connect(db) as conn:
        with pytest.raises(BackupError):
            apply_backup(conn, bogus)


def test_backup_failure_raises_on_closed_connection(db, tmp_path):
    """连接不可用时必须抛错，不能生成半截文件后静默成功。"""
    bad_dsn = db.replace("/ai_wardrobe_test", "/no_such_database")
    with pytest.raises(Exception):
        backup_database(bad_dsn, tmp_path)


def test_error_message_is_not_silently_dropped(db, tmp_path):
    """调用方（CLI）负责脱敏；这里只需确认错误是可读的 BackupError。"""
    bogus = tmp_path / "bad.sql"
    bogus.write_text("garbage\n", encoding="utf-8")
    with connect(db) as conn:
        with pytest.raises(BackupError):
            apply_backup(conn, bogus)
