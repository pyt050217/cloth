"""测试夹具。

安全底线（项目负责人 T2.1 审核 P0-1）：
1. `TEST_DATABASE_URL` 必须存在。
2. 实际连接后执行 `select current_database()`。
3. 库名必须严格等于 `ai_wardrobe_test`。
4. 不符时在**任何 DROP 之前**终止。
5. 保留「与 `DATABASE_URL` 不同」的检查。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db.connect import DatabaseConfigError, load_guarded_test_database_url
from app.db.schema import reset_public_schema


@pytest.fixture(scope="session")
def test_dsn() -> str:
    """护栏完整通过后才交给测试使用。"""
    try:
        return load_guarded_test_database_url()
    except DatabaseConfigError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture(scope="session")
def schema_sql() -> str:
    path = (
        Path(__file__).resolve().parents[1] / "src" / "app" / "db" / "schema.sql"
    )
    return path.read_text(encoding="utf-8")


@pytest.fixture()
def db(test_dsn, schema_sql):
    """每个测试一个干净的 schema；库名护栏在 DROP 之前执行。"""
    reset_public_schema(test_dsn, schema_sql)
    yield test_dsn
    reset_public_schema(test_dsn, schema_sql)
