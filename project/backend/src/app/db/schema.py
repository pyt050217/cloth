"""建表：读取 schema.sql 并在目标库执行。

只应作用于测试库或项目负责人明确指定的运行库；`init-db` 幂等。
"""

from __future__ import annotations

from importlib import resources

from app.db.connect import connect


def load_schema_sql() -> str:
    return resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(dsn: str) -> None:
    """在一个事务内执行全部 DDL；语句均为 `if not exists`，可重复执行。"""
    sql = load_schema_sql()
    with connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
