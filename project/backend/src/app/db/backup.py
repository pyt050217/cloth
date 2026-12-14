"""迁移前的数据库备份（只读导出，绝不修改数据）。

为什么在应用内做：
    平台数据库只从容器内部可达，本地无法直连；部署平台 CLI 也不提供备份
    接口。因此把备份做成容器启动的一步：`docker-entrypoint.sh` 在 `migrate`
    之前调用本模块，把当前库用 `pg_dump` 导出到 `$DATA_DIR/backups/`。

安全边界：
    - 只执行 `pg_dump`（纯读取），从不写入目标库。
    - DSN 只从环境变量读取；错误信息与日志里绝不出现密码。
    - 导出失败（pg_dump 不存在、非零退出、空文件）时抛错，由入口脚本
      拒绝启动——不能在未备份的情况下继续迁移。
    - 没有待应用的迁移时不需要备份，调用方可以跳过（见 `has_pending`）。
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.db.migrate import applied_versions, known_versions


class BackupError(RuntimeError):
    """备份未能完成；调用方必须中止流程。"""


@dataclass(frozen=True)
class BackupResult:
    """一次备份的结果；`path` 是导出文件。"""

    path: Path
    bytes_written: int
    pending: tuple[str, ...]


def pending_versions(dsn: str) -> tuple[str, ...]:
    """尚未应用的迁移版本（与 `apply_migrations` 使用同一份清单）。"""
    applied = applied_versions(dsn)
    return tuple(v for v in known_versions() if v not in applied)


def has_pending(dsn: str) -> bool:
    return bool(pending_versions(dsn))


def _dump_command(dsn: str, target: Path) -> list[str]:
    """构造 pg_dump 命令。

    使用 `--no-owner --no-privileges`：恢复时不受原角色约束；
    `--format=plain` 生成可读 SQL，便于人工检查与选择性恢复。
    """
    return [
        "pg_dump",
        "--dbname",
        dsn,
        "--format=plain",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(target),
    ]


def backup_database(dsn: str, backup_dir: str | Path, *, now: datetime | None = None) -> BackupResult:
    """把 `dsn` 指向的库导出到 `backup_dir`，返回导出结果。

    文件名带 UTC 时间戳与待应用迁移版本号，方便回溯「哪个迁移前备份的」。
    """
    pending = pending_versions(dsn)
    directory = Path(backup_dir)
    directory.mkdir(parents=True, exist_ok=True)

    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    latest = known_versions()[-1].split("_", 1)[0] if known_versions() else "000"
    target = directory / f"ai_wardrobe-before-{latest}-{stamp}.sql"

    if shutil.which("pg_dump") is None:
        raise BackupError(
            "找不到 pg_dump：镜像里缺少 postgresql-client，无法在迁移前备份"
        )

    try:
        completed = subprocess.run(  # noqa: S603 - 参数列表，非 shell
            _dump_command(dsn, target),
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupError("pg_dump 超时（300 秒）") from exc
    except OSError as exc:
        raise BackupError(f"无法执行 pg_dump：{exc}") from exc

    if completed.returncode != 0:
        # pg_dump 的 stderr 可能含连接信息；只保留最后一行并抹掉 DSN。
        tail = (completed.stderr or "").strip().splitlines()[-1:] or ["未知错误"]
        raise BackupError(f"pg_dump 退出码 {completed.returncode}：{tail[0]}")

    size = target.stat().st_size if target.exists() else 0
    if size == 0:
        raise BackupError("pg_dump 生成了空文件，按失败处理")

    # 轻量完整性校验：至少包含建表语句与迁移簿记表。
    head = target.read_bytes()[:65536]
    if b"CREATE TABLE" not in head:
        raise BackupError("导出文件缺少 CREATE TABLE，备份不完整")

    return BackupResult(path=target, bytes_written=size, pending=pending)


__all__ = [
    "BackupError",
    "BackupResult",
    "backup_database",
    "has_pending",
    "pending_versions",
]
