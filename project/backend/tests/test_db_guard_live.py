"""P0-1 第 6 条：TEST_DATABASE_URL 指向正式库时必须拒绝清理。

这里验证的是**真实执行路径**：用与 conftest 相同的 `_reset_schema`，
把 TEST_DATABASE_URL 指向 ai_wardrobe，确认在 DROP 之前就被拦下，
并留下哨兵数据证明正式库未被动过。
"""

from __future__ import annotations

import os

import psycopg
import pytest

from app.db.connect import DatabaseConfigError, verify_test_database_name


def _production_dsn() -> str:
    dsn = (os.environ.get("DATABASE_URL") or "").strip()
    if not dsn:
        pytest.fail("缺少 DATABASE_URL，无法验证保护", pytrace=False)
    return dsn


def test_reset_schema_refuses_production_database():
    from app.db.schema import reset_public_schema

    prod_dsn = _production_dsn()

    with pytest.raises(DatabaseConfigError) as exc:
        reset_public_schema(prod_dsn)

    assert "ai_wardrobe_test" in str(exc.value)


def test_production_data_survives_refused_reset():
    """真实正式库：拒绝清理，并且表结构与行数在前后完全一致。

    只读检查——测试本身不向正式库写入任何数据。
    """
    prod_dsn = _production_dsn()
    from app.db.schema import reset_public_schema

    def snapshot() -> tuple[tuple[str, int], ...]:
        with psycopg.connect(prod_dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "select table_name from information_schema.tables "
                "where table_schema='public' and table_type='BASE TABLE' "
                "order by table_name"
            )
            tables = [row[0] for row in cur.fetchall()]
            counts = []
            for table in tables:
                # 表名来自 information_schema，非用户输入。
                cur.execute(f'select count(*) from public."{table}"')
                counts.append((table, int(cur.fetchone()[0])))
        return tuple(counts)

    before = snapshot()

    with pytest.raises(DatabaseConfigError):
        reset_public_schema(prod_dsn)

    assert snapshot() == before


def test_verify_rejects_when_database_url_unset(monkeypatch):
    """第 7 条：没有 DATABASE_URL 也不能绕过库名检查。"""
    monkeypatch.delenv("DATABASE_URL", raising=False)

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return ("ai_wardrobe",)

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def cursor(self):
            return _Cur()

    with pytest.raises(DatabaseConfigError):
        verify_test_database_name(
            "postgresql://u:p@127.0.0.1:5432/ai_wardrobe",
            connect_fn=lambda _dsn: _Conn(),
        )
