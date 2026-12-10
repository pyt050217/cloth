"""建表与测试库清理：读取 schema.sql 并在目标库执行。

`apply_schema` 幂等，可用于初始化；`reset_public_schema` 仅供测试使用，
且强制执行库名护栏（必须是 `ai_wardrobe_test`），防止误删正式库。
"""

from __future__ import annotations

from importlib import resources

from app.db.connect import connect, verify_test_database_name


def load_schema_sql() -> str:
    return resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(dsn: str) -> None:
    """在一个事务内执行全部 DDL；语句均为 `if not exists`，可重复执行。"""
    sql = load_schema_sql()
    with connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def reset_public_schema(dsn: str, schema_sql: str | None = None) -> None:
    """清空并重建 public schema，仅限测试库。

    顺序是「先验证库名，再 DROP」：库名不是 `ai_wardrobe_test` 时抛错，
    调用方拿不到执行 DROP 的机会。
    """
    verify_test_database_name(dsn)
    sql = load_schema_sql() if schema_sql is None else schema_sql
    with connect(dsn) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("drop schema if exists public cascade")
            cur.execute("create schema public")
            cur.execute(sql)

