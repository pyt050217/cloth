"""版本化迁移：`schema.sql` 只负责**初次**初始化，之后的 DDL 变更一律走这里。

规则（MVD §11.4）：
- 迁移文件按文件名升序执行，文件名格式 `NNN_描述.sql`。
- 已执行记录在 `schema_migrations` 表；重复运行不会重放。
- 每个迁移在单个事务内执行，失败即整体回滚。
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources

from app.db.connect import connect

MIGRATIONS_PACKAGE = "app.db.migrations"

_BOOKKEEPING_DDL = """
create table if not exists schema_migrations (
    version     text primary key,
    applied_at  timestamptz not null default now()
)
"""


@dataclass(frozen=True)
class Migration:
    version: str
    sql: str


def discover_migrations() -> tuple[Migration, ...]:
    """按文件名顺序返回全部迁移；忽略非 `.sql` 文件。"""
    package = resources.files(MIGRATIONS_PACKAGE)
    migrations = [
        Migration(version=entry.name, sql=entry.read_text(encoding="utf-8"))
        for entry in sorted(package.iterdir(), key=lambda item: item.name)
        if entry.name.endswith(".sql")
    ]
    return tuple(migrations)


def applied_versions(dsn: str) -> set[str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(_BOOKKEEPING_DDL)
        conn.commit()
        cur.execute("select version from schema_migrations")
        return {row[0] for row in cur.fetchall()}


def apply_migrations(dsn: str) -> list[str]:
    """执行尚未应用的迁移，返回本次实际应用的版本列表。"""
    applied = applied_versions(dsn)
    newly_applied: list[str] = []

    for migration in discover_migrations():
        if migration.version in applied:
            continue
        with connect(dsn) as conn, conn.cursor() as cur:
            try:
                cur.execute(migration.sql)
                cur.execute(
                    "insert into schema_migrations (version) values (%s)",
                    (migration.version,),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        newly_applied.append(migration.version)

    return newly_applied
