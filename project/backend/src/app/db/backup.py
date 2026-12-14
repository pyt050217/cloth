r"""迁移前的数据库逻辑备份（只读导出，绝不修改目标库）。

为什么用 COPY 而不是 pg_dump：
    运行镜像基于 `python:3.12-slim`，其 apt 源里的 `postgresql-client` 是
    PG15；线上服务端可能是更新的主版本，`pg_dump` 遇到比自身新的服务端会
    **直接拒绝导出**，导致备份失败、入口脚本拒绝启动。改用 psycopg 内置的
    `COPY ... TO STDOUT`（纯 SQL，无客户端版本限制），备份在任何 PG 版本上
    行为一致。

导出格式（单文件、纯文本、可 diff）：
    -- ai-wardrobe logical backup v1
    -- database / created_at / 表清单与行数
    COPY public."users" ("id", "username", ...) FROM stdin;
    <COPY text 格式的数据行>
    \.

安全边界：
    - 只执行 `COPY ... TO STDOUT`，从不写入目标库。
    - DSN 只从环境变量读取；错误信息与日志里绝不出现密码。
    - 导出失败（缺表、空结果、写入失败）抛错，入口脚本据此拒绝迁移。
    - 恢复是**手工运维工具**（`restore-db`），必须显式 `--yes`；会先
      TRUNCATE 再导入，只应在确认场景下使用。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.db.connect import connect
from app.db.migrate import applied_versions, known_versions

HEADER = "-- ai-wardrobe logical backup v1"
TERMINATOR = "\\."


class BackupError(RuntimeError):
    """备份或恢复未能完成；调用方必须中止流程。"""


@dataclass(frozen=True)
class BackupResult:
    """一次备份的结果。"""

    path: Path
    bytes_written: int
    pending: tuple[str, ...]
    tables: tuple[str, ...]
    row_counts: dict[str, int]
    sha256: str


def pending_versions(dsn: str) -> tuple[str, ...]:
    """尚未应用的迁移版本（与 `apply_migrations` 使用同一份清单）。"""
    applied = applied_versions(dsn)
    return tuple(v for v in known_versions() if v not in applied)


def has_pending(dsn: str) -> bool:
    return bool(pending_versions(dsn))


def _tables(conn) -> list[str]:
    """public 下所有普通表（按名字排序；含 schema_migrations）。"""
    with conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE' "
            "order by table_name"
        )
        return [row[0] for row in cur.fetchall()]


def _columns(conn, table: str) -> list[str]:
    """可 COPY 的列。

    排除生成列（`GENERATED ALWAYS AS ... STORED`）：PostgreSQL 不允许
    COPY 读写生成列（如 `users.username_lower`）。`GENERATED ... AS IDENTITY`
    不算生成列，可以正常 COPY，恢复后再推进序列。
    """
    with conn.cursor() as cur:
        cur.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'public' and table_name = %s "
            "and is_generated = 'NEVER' "
            "order by ordinal_position",
            (table,),
        )
        columns = [row[0] for row in cur.fetchall()]
    if not columns:
        raise BackupError(f"表 {table} 没有可备份的列")
    return columns


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _copy_out_statement(table: str, columns: list[str]) -> str:
    """COPY 语句的公共前缀（不含方向）。

    文件里写成 psql 风格的 `... FROM stdin;`；调用 psycopg 的 `cursor.copy()`
    时再分别加 `TO STDOUT` / `FROM STDIN`——驱动要求语句自带方向。
    """
    cols = ", ".join(_quote(c) for c in columns)
    return f"COPY public.{_quote(table)} ({cols})"


def backup_database(
    dsn: str, backup_dir: str | Path, *, now: datetime | None = None
) -> BackupResult:
    """把 `dsn` 指向的库导出到 `backup_dir`，返回导出结果。"""
    pending = pending_versions(dsn)
    directory = Path(backup_dir)
    directory.mkdir(parents=True, exist_ok=True)

    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    version = known_versions()[-1].split("_", 1)[0] if known_versions() else "000"
    target = directory / f"ai_wardrobe-before-{version}-{stamp}.sql"

    row_counts: dict[str, int] = {}
    sha = hashlib.sha256()

    with connect(dsn) as conn, target.open("wb") as out:
        tables = _tables(conn)

        def emit(text: str) -> None:
            data = text.encode("utf-8")
            out.write(data)
            sha.update(data)

        emit(f"{HEADER}\n")
        emit(f"-- created_at: {datetime.now(timezone.utc).isoformat()}\n")
        emit(f"-- migrations: {', '.join(known_versions())}\n")
        emit(f"-- tables: {', '.join(tables)}\n\n")

        for table in tables:
            columns = _columns(conn, table)
            statement = _copy_out_statement(table, columns)
            # 文件里写成 psql 风格的 `... FROM stdin;`，便于人工阅读与 psql 恢复。
            emit(f"{statement} FROM stdin;\n")
            count = 0
            with conn.cursor() as cur, cur.copy(f"{statement} TO STDOUT") as copy:
                for chunk in copy:
                    out.write(chunk)
                    sha.update(chunk)
                    count += bytes(chunk).count(b"\n")
            emit(f"{TERMINATOR}\n\n")
            row_counts[table] = count

        if not tables:
            raise BackupError("库里没有任何表，按失败处理")

    size = target.stat().st_size if target.exists() else 0
    if size == 0:
        raise BackupError("备份生成了空文件，按失败处理")

    return BackupResult(
        path=target,
        bytes_written=size,
        pending=pending,
        tables=tuple(tables),
        row_counts=row_counts,
        sha256=sha.hexdigest(),
    )


# ---------------------------------------------------------------- 恢复（手工运维）


@dataclass(frozen=True)
class _Block:
    statement: str
    payload: bytes


def _parse_blocks(path: Path) -> list[_Block]:
    """把备份文件拆成 (COPY 语句, 数据块) 列表；格式不对抛错。"""
    blocks: list[_Block] = []
    lines = path.read_bytes().split(b"\n")
    if not lines or not lines[0].startswith(HEADER.encode("utf-8")):
        raise BackupError("不是本工具生成的备份文件（缺少文件头）")
    index = 1
    while index < len(lines):
        line = lines[index]
        if line.startswith(b"COPY "):
            statement = line.decode("utf-8").rstrip(";")
            payload_lines: list[bytes] = []
            index += 1
            while index < len(lines) and lines[index] != TERMINATOR.encode("utf-8"):
                payload_lines.append(lines[index])
                index += 1
            if index >= len(lines):
                raise BackupError("备份文件不完整（缺少 \\\\. 结束标记）")
            payload = b"\n".join(payload_lines)
            if payload:
                payload += b"\n"
            blocks.append(_Block(statement=statement, payload=payload))
        index += 1
    if not blocks:
        raise BackupError("备份文件里没有任何数据块")
    return blocks


def _table_name(block: _Block) -> str:
    """从 `COPY public."t" (cols) FROM stdin` 里取出 `public."t"`。"""
    rest = block.statement[len("COPY "):]
    return rest.split(" ", 1)[0]


def _fk_order(conn, tables: list[str]) -> list[str]:
    """按外键依赖排序（父表先导入），同层保持原顺序。

    备份文件按表名排序，直接按顺序导入会在子表上违反外键；这里用
    pg_constraint 读取真实依赖，做一次稳定的拓扑排序。
    """
    bare = [t.split(".", 1)[1].strip('"').replace('""', '"') for t in tables]
    edges: dict[str, set[str]] = {name: set() for name in bare}
    with conn.cursor() as cur:
        cur.execute(
            "select child.relname, parent.relname "
            "from pg_constraint c "
            "join pg_class child on child.oid = c.conrelid "
            "join pg_class parent on parent.oid = c.confrelid "
            "join pg_namespace ns on ns.oid = child.relnamespace "
            "where c.contype = 'f' and ns.nspname = 'public'"
        )
        for child, parent in cur.fetchall():
            if child in edges and parent in edges and child != parent:
                edges[child].add(parent)

    ordered: list[str] = []
    remaining = list(bare)
    while remaining:
        ready = [t for t in remaining if not (edges[t] & set(remaining))]
        if not ready:
            raise BackupError("外键依赖存在环，无法确定恢复顺序")
        ordered.extend(ready)
        remaining = [t for t in remaining if t not in ready]
    return [f'public."{name}"' for name in ordered]


def apply_backup(conn, path: str | Path) -> list[str]:
    """把备份导入到 `conn` 当前事务（调用方负责提交或回滚）。

    先 TRUNCATE 全部被备份的表（CASCADE），再按外键依赖顺序逐表
    COPY FROM STDIN（父表先导入）。返回恢复的表名列表。
    只供 `restore-db` 与测试使用。
    """
    blocks = _parse_blocks(Path(path))
    by_table = {_table_name(block): block for block in blocks}
    tables = _fk_order(conn, list(by_table))

    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE " + ", ".join(tables) + " CASCADE")
        for table in tables:
            block = by_table[table]
            # 文件里的语句以 `FROM stdin` 结尾；psycopg 要求显式写出方向。
            statement = block.statement.split(" FROM stdin")[0].split(" TO STDOUT")[0]
            with cur.copy(f"{statement} FROM STDIN") as copy:
                if block.payload:
                    copy.write(block.payload)
        _resync_identity_sequences(conn, tables)
    return tables


def _resync_identity_sequences(conn, tables: list[str]) -> None:
    """COPY 会写入显式 id 但不推进序列；恢复后把序列推到最大值之后。

    否则恢复后的库在下一次 INSERT 时会撞上已存在的 id。
    """
    with conn.cursor() as cur:
        for table in tables:
            qualified = _quote(table)
            cur.execute(
                "select pg_get_serial_sequence(%s, column_name) "
                "from information_schema.columns "
                "where table_schema = 'public' and table_name = %s "
                "and is_identity = 'YES'",
                (table, table),
            )
            for (sequence,) in cur.fetchall():
                if not sequence:
                    continue
                cur.execute(
                    f"select setval(%s, coalesce((select max(id) from public.{qualified}), 0) + 1, false)",
                    (sequence,),
                )


def restore_database(dsn: str, path: str | Path) -> list[str]:
    """在一个事务里恢复备份；失败整体回滚。会清空目标库现有数据。"""
    with connect(dsn) as conn:
        tables = apply_backup(conn, path)
        conn.commit()
    return tables


__all__ = [
    "BackupError",
    "BackupResult",
    "apply_backup",
    "backup_database",
    "has_pending",
    "pending_versions",
    "restore_database",
]
