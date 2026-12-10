"""版本化迁移：`schema.sql` 负责建表，`init-db` 在**受控条件**下建立 baseline。

规则（MVD §11.4 + T2.4-R 已批准设计）：
- 迁移文件按文件名升序执行，文件名格式 `NNN_描述.sql`。
- 已执行记录在 `schema_migrations` 表；重复运行不会重放。
- 每个迁移在单个事务内执行，失败即整体回滚，失败时不写版本记录。
- **baseline 只在安全时建立**：
  * 库是空的（没有任何业务表）→ 可以建立 baseline；
  * 已有版本记录且恰是当前迁移列表的前缀 → 只补齐到列表末尾（正常升级）；
  * 有业务表但没有版本记录 → 拒绝（`MigrationStateError`）；
  * 记录了不存在的版本、或缺失中间版本 → 拒绝（`MigrationStateError`）。
- 已批准设计明确要求：已有迁移记录的库**不能**自动补齐未知版本；
  未知或不一致版本必须安全拒绝，不得静默跳过。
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


class MigrationStateError(RuntimeError):
    """版本记录与实际结构/迁移文件不一致。调用方必须中止，不得继续。"""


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


def known_versions() -> list[str]:
    return [migration.version for migration in discover_migrations()]


def _bookkeeping_table_exists(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("select to_regclass('public.schema_migrations')")
        return cur.fetchone()[0] is not None


def _business_tables(conn) -> set[str]:
    """除簿记表以外的用户表。空集表示「结构上是个全新的库」。"""
    with conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE' "
            "and table_name <> 'schema_migrations'"
        )
        return {row[0] for row in cur.fetchall()}


def applied_versions(dsn: str) -> set[str]:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(_BOOKKEEPING_DDL)
        conn.commit()
        cur.execute("select version from schema_migrations")
        return {row[0] for row in cur.fetchall()}


def recorded_versions(conn) -> list[str]:
    """已记录的版本（升序）；簿记表不存在时返回空列表。"""
    if not _bookkeeping_table_exists(conn):
        return []
    with conn.cursor() as cur:
        cur.execute("select version from schema_migrations order by version")
        return [row[0] for row in cur.fetchall()]


def _check_consistent(recorded: list[str], known: list[str]) -> None:
    """版本记录必须是迁移列表的前缀，否则说明库处于不一致状态。"""
    unknown = [version for version in recorded if version not in known]
    if unknown:
        raise MigrationStateError(
            "数据库记录了未知的迁移版本："
            f"{', '.join(unknown)}；拒绝继续，请先核实这些迁移的来源。"
        )
    expected_prefix = known[: len(recorded)]
    if recorded != expected_prefix:
        raise MigrationStateError(
            "数据库的迁移版本不是连续前缀（缺少中间版本或顺序被破坏）："
            f"已记录 {recorded}，期望 {expected_prefix}。"
        )


@dataclass(frozen=True)
class DatabaseState:
    """建表**之前**的库状态；baseline 的判定依据。"""

    has_business_tables: bool
    recorded: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not self.has_business_tables and not self.recorded


def inspect_state(dsn: str) -> DatabaseState:
    """在建表之前读取库状态。必须早于任何 DDL 调用。"""
    with connect(dsn) as conn:
        return DatabaseState(
            has_business_tables=bool(_business_tables(conn)),
            recorded=tuple(recorded_versions(conn)),
        )


def baseline(
    dsn: str,
    *,
    known: list[str] | None = None,
    state: DatabaseState | None = None,
) -> list[str]:
    """为**真空库**建立 baseline，返回写入的版本列表。

    已批准设计（T2.4-R）的判定：
    1. 库是空的（无业务表、无版本记录）→ 记录当前全部迁移版本。
    2. 有版本记录 → **不补写任何版本**，只做一致性校验后原样返回。
       已有库的版本推进只能靠 `migrate` 真正执行迁移，不能靠记录版本假装执行过。
    3. 有业务表但无版本记录 → 拒绝（无法判断这些表从哪来）。
    """
    versions = known if known is not None else known_versions()
    if state is None:
        state = inspect_state(dsn)

    recorded = list(state.recorded)
    if recorded:
        # 已有记录的库：只校验，绝不补写。
        _check_consistent(recorded, versions)
        return []
    if state.has_business_tables:
        raise MigrationStateError(
            "数据库已有业务表但没有迁移记录：拒绝自动建立 baseline，"
            "请确认这些表的来源后再决定如何处理。"
        )

    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(_BOOKKEEPING_DDL)
        for version in versions:
            cur.execute(
                "insert into schema_migrations (version) values (%s) "
                "on conflict (version) do nothing",
                (version,),
            )
        conn.commit()
    return list(versions)


def apply_migrations(dsn: str) -> list[str]:
    """执行尚未应用的迁移，返回本次实际应用的版本列表。

    先做一致性校验：未知版本或缺失中间版本一律拒绝，不静默跳过。
    """
    known = known_versions()
    applied = applied_versions(dsn)

    with connect(dsn) as conn:
        recorded = recorded_versions(conn)
    _check_consistent(recorded, known)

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
