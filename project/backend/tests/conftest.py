"""测试夹具。

安全底线（项目负责人 T2.1 要求）：
- 数据库测试**只**使用 `TEST_DATABASE_URL`；缺失即 fail closed，绝不回退到
  `DATABASE_URL`。
- 若两个地址指向同一个库且不在本机回环地址，直接拒跑。
- 每个测试前重建 schema，只清理测试库。
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import psycopg
import pytest

TEST_DSN_ENV = "TEST_DATABASE_URL"
PRODUCTION_DSN_ENV = "DATABASE_URL"


def _dsn_identity(dsn: str) -> tuple[str, int, str]:
    parts = urlsplit(dsn)
    return (parts.hostname or "", parts.port or 5432, (parts.path or "").lstrip("/"))


def require_test_dsn() -> str:
    """取测试库连接串；缺失或与正式库相同则 fail closed。"""
    dsn = (os.environ.get(TEST_DSN_ENV) or "").strip()
    if not dsn:
        pytest.fail(
            f"缺少 {TEST_DSN_ENV}：数据库测试拒绝运行（不会回退到 {PRODUCTION_DSN_ENV}）",
            pytrace=False,
        )

    production = (os.environ.get(PRODUCTION_DSN_ENV) or "").strip()
    if production and _dsn_identity(production) == _dsn_identity(dsn):
        pytest.fail(
            f"{TEST_DSN_ENV} 与 {PRODUCTION_DSN_ENV} 指向同一个库，拒绝运行",
            pytrace=False,
        )

    return dsn


@pytest.fixture(scope="session")
def test_dsn() -> str:
    return require_test_dsn()


@pytest.fixture()
def db(test_dsn, schema_sql):
    """每个测试一个干净的 schema（drop + create），只作用于测试库。

    开始时重建、结束时再清空，避免残留影响下一次运行。
    """
    _reset_schema(test_dsn)
    with psycopg.connect(test_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
    yield test_dsn
    _reset_schema(test_dsn)


def _reset_schema(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("drop schema if exists public cascade")
            cur.execute("create schema public")


@pytest.fixture(scope="session")
def schema_sql() -> str:
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1] / "src" / "app" / "db" / "schema.sql"
    )
    return path.read_text(encoding="utf-8")
