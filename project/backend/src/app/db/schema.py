"""建表与测试库清理：读取 schema.sql 并在目标库执行。

`apply_schema` 是 `init-db` 的实现：建表 + **受控 baseline**。
`reset_public_schema` 仅供测试使用，且强制执行库名护栏（必须是
`ai_wardrobe_test`），防止误删正式库。

这里刻意不在 `schema.sql` 里播种版本：见该文件末尾的说明。
"""

from __future__ import annotations

from importlib import resources

from app.db.connect import connect, verify_test_database_name
from app.db.migrate import _BOOKKEEPING_DDL, baseline, inspect_state, known_versions


def load_schema_sql() -> str:
    return resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(
    dsn: str, schema_sql: str | None = None, *, seed_baseline: bool = True
) -> None:
    """在一个事务内执行全部 DDL，然后按需建立 baseline。

    baseline 的安全性由 `app.db.migrate.baseline` 判定：
    - 空库 → 记录当前全部迁移版本；
    - 已有版本记录且是迁移列表的前缀 → 只补齐到列表末尾；
    - 有业务表但无版本记录、或版本记录不一致 → 抛 `MigrationStateError`。

    `seed_baseline=False` 只建表不记录版本，供测试构造「无版本记录的旧库」。
    """
    sql = load_schema_sql() if schema_sql is None else schema_sql

    # 必须先判定、后建表：建完表就分不清「原本是空库」还是「已有业务数据」了。
    if seed_baseline:
        decision = inspect_state(dsn)

    with connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()

    if seed_baseline:
        baseline(dsn, known=known_versions(), state=decision)
    else:
        _ensure_bookkeeping(dsn)


def _ensure_bookkeeping(dsn: str) -> None:
    """只保证簿记表存在，不写任何版本（供测试构造「无版本记录的旧库」）。"""
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(_BOOKKEEPING_DDL)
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

