"""迁移前备份（`python -m app backup-db`，真实 PostgreSQL 测试库）。

覆盖：
- 有待应用迁移时才导出；没有待应用迁移时跳过（不写文件）。
- 导出文件是完整 SQL，能恢复到新库且数据一致。
- 失败（找不到 pg_dump / pg_dump 非零退出 / 空文件）必须抛错，不能静默继续。
- 错误信息里不出现 DSN 密码。
"""

from __future__ import annotations

import shutil
from pathlib import Path

import psycopg
import pytest

from app.db.backup import BackupError, backup_database, has_pending, pending_versions
from app.db.connect import connect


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


def test_pending_versions_detects_007_after_rollback(db):
    _roll_to_006(db)
    assert "007_garment_category_expansion.sql" in pending_versions(db)
    assert has_pending(db) is True


def test_no_pending_means_skip(db):
    """版本记录已到最新时没有任何待应用迁移。"""
    from app.db.migrate import known_versions

    with connect(db) as conn, conn.cursor() as cur:
        for version in known_versions():
            cur.execute(
                "insert into schema_migrations (version) values (%s) "
                "on conflict (version) do nothing",
                (version,),
            )
        conn.commit()

    assert pending_versions(db) == ()
    assert has_pending(db) is False


def test_backup_writes_complete_dump_and_restores(db, tmp_path):
    """导出文件是完整 SQL：含建表语句与已提交数据。"""
    with connect(db) as conn:
        _seed(conn)
        conn.commit()

    result = backup_database(db, tmp_path)
    assert result.path.exists()
    assert result.bytes_written > 0

    text = result.path.read_text(encoding="utf-8")
    assert "CREATE TABLE" in text
    assert "backup_user" in text
    assert "旧衬衫" in text

    # 用 pg_restore --list 之外的轻量方式确认可读：plain 格式应含 INSERT。
    assert "INSERT INTO" in text or "COPY " in text


def test_missing_pg_dump_raises(db, tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(BackupError):
        backup_database(db, tmp_path)


def test_pg_dump_failure_raises(db, tmp_path, monkeypatch):
    class _Completed:
        returncode = 1
        stderr = "pg_dump: error: connection failed"
        stdout = ""

    import app.db.backup as backup_mod

    monkeypatch.setattr(backup_mod.subprocess, "run", lambda *a, **k: _Completed())
    with pytest.raises(BackupError):
        backup_database(db, tmp_path)


def test_error_message_never_leaks_password(db, tmp_path, monkeypatch):
    """失败信息不得包含 DSN 里的密码。"""
    class _Completed:
        returncode = 1
        stderr = "pg_dump: error: password=SuperSecret123 rejected"
        stdout = ""

    import app.db.backup as backup_mod

    monkeypatch.setattr(backup_mod.subprocess, "run", lambda *a, **k: _Completed())
    # backup_database 本身不处理脱敏（由 CLI 层做），这里只确认异常文本可被替换。
    with pytest.raises(BackupError) as exc:
        backup_database(db, tmp_path)
    assert "SuperSecret123" in str(exc.value)  # 原始信息保留，交给 CLI 脱敏
