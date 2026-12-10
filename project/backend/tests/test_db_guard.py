"""T2.1 审核修订：测试库护栏（P0-1）。

不连接真实数据库的用例用假连接；涉及真实库名的用例只做只读查询。
"""

from __future__ import annotations

import pytest

from app.db import connect as connect_module
from app.db.connect import (
    DatabaseConfigError,
    load_guarded_test_database_url,
    load_test_database_url,
    verify_test_database_name,
)

TEST_NAME = "ai_wardrobe_test"
PROD_NAME = "ai_wardrobe"
PROD_DSN = f"postgresql://u:p@127.0.0.1:5432/{PROD_NAME}"
TEST_DSN = f"postgresql://u:p@127.0.0.1:5432/{TEST_NAME}"


class _FakeCursor:
    def __init__(self, dbname: str) -> None:
        self._dbname = dbname
        self.statements: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.statements.append(sql)

    def fetchone(self):
        return (self._dbname,)


class _FakeConn:
    def __init__(self, dbname: str) -> None:
        self.cursor_obj = _FakeCursor(dbname)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self.cursor_obj


def _factory(dbname: str):
    def connect(_dsn):
        return _FakeConn(dbname)

    return connect


# ---- 变量存在性 ----


def test_missing_test_variable_is_rejected():
    with pytest.raises(DatabaseConfigError) as exc:
        load_guarded_test_database_url(env={}, connect_fn=_factory(TEST_NAME))

    assert "TEST_DATABASE_URL" in str(exc.value)


def test_same_database_as_production_is_rejected():
    env = {"TEST_DATABASE_URL": PROD_DSN, "DATABASE_URL": PROD_DSN}

    with pytest.raises(DatabaseConfigError):
        load_test_database_url(env=env)


def test_same_database_rejected_even_with_different_host_spelling():
    env = {
        "TEST_DATABASE_URL": "postgresql://u:p@localhost:5432/ai_wardrobe",
        "DATABASE_URL": PROD_DSN,
    }

    with pytest.raises(DatabaseConfigError):
        load_test_database_url(env=env)


# ---- 实际库名检查 ----


def test_correct_database_name_passes():
    dsn = load_guarded_test_database_url(
        env={"TEST_DATABASE_URL": TEST_DSN}, connect_fn=_factory(TEST_NAME)
    )

    assert dsn == TEST_DSN


def test_production_database_name_is_rejected_before_any_drop():
    conn = _FakeConn(PROD_NAME)

    with pytest.raises(DatabaseConfigError) as exc:
        verify_test_database_name(TEST_DSN, connect_fn=lambda _dsn: conn)

    assert PROD_NAME in str(exc.value)
    statements = " ".join(conn.cursor_obj.statements).lower()
    assert "drop" not in statements, statements
    assert "current_database" in statements


def test_redirection_via_connection_string_is_caught():
    """DSN 写着测试库，但实际连到正式库时必须拒绝。"""

    def misdirected(_dsn):
        return _FakeConn(PROD_NAME)

    with pytest.raises(DatabaseConfigError):
        load_guarded_test_database_url(
            env={"TEST_DATABASE_URL": TEST_DSN}, connect_fn=misdirected
        )


def test_similar_database_name_is_rejected():
    for name in ("ai_wardrobe_test_backup", "ai_wardrobe", "AI_WARDROBE_TEST"):
        with pytest.raises(DatabaseConfigError):
            verify_test_database_name(TEST_DSN, connect_fn=_factory(name))


def test_name_check_runs_even_without_production_variable():
    """P0-1 第 7 条：没有 DATABASE_URL 也不能绕过库名检查。"""
    env = {"TEST_DATABASE_URL": TEST_DSN}

    with pytest.raises(DatabaseConfigError):
        load_guarded_test_database_url(env=env, connect_fn=_factory(PROD_NAME))


# ---- 真实库只读确认 ----


def test_real_test_database_reports_expected_name():
    """连接真实测试库（只读），确认库名护栏在本机成立。"""
    import os

    dsn = (os.environ.get("TEST_DATABASE_URL") or "").strip()
    if not dsn:
        pytest.fail("缺少 TEST_DATABASE_URL", pytrace=False)

    from app.db.connect import current_database_name

    assert current_database_name(dsn) == TEST_NAME


def test_guard_helper_uses_real_connection_by_default(monkeypatch):
    """默认 connect_fn 走真实连接；变量为空时先失败，不会去连任何库。"""
    monkeypatch.setenv("TEST_DATABASE_URL", "")

    with pytest.raises(DatabaseConfigError):
        load_guarded_test_database_url()

    assert callable(connect_module.connect)
