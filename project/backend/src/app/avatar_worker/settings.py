"""Worker configuration from environment variables only (no secrets in code)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


class WorkerSettingsError(RuntimeError):
    """Missing or invalid worker configuration; message names variables only."""


@dataclass(frozen=True)
class WorkerSettings:
    database_url: str
    worker_id: str
    max_attempts: int
    reclaim_stale_seconds: int
    poll_interval_seconds: float
    heartbeat_seconds: float
    torch_threads: int
    cache_dir: str | None
    anny_model_dir: str | None
    upload_root: str | None

    def __str__(self) -> str:  # never print the database URL
        return (
            f"WorkerSettings(worker_id={self.worker_id!r}, max_attempts={self.max_attempts}, "
            f"reclaim_stale_seconds={self.reclaim_stale_seconds})"
        )


def _int_env(source: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = (source.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise WorkerSettingsError(f"环境变量 {name} 必须是整数") from None
    if value < minimum:
        raise WorkerSettingsError(f"环境变量 {name} 不能小于 {minimum}")
    return value


def _float_env(source: Mapping[str, str], name: str, default: float, minimum: float = 0.0) -> float:
    raw = (source.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise WorkerSettingsError(f"环境变量 {name} 必须是数字") from None
    if value < minimum:
        raise WorkerSettingsError(f"环境变量 {name} 不能小于 {minimum}")
    return value


def load_worker_settings(
    env: Mapping[str, str] | None = None,
    *,
    require_database_url: bool = True,
) -> WorkerSettings:
    source = os.environ if env is None else env
    database_url = (source.get("DATABASE_URL") or "").strip()
    if require_database_url and not database_url:
        raise WorkerSettingsError(
            "缺少环境变量 DATABASE_URL：Worker 需要与 Web 共享的 PostgreSQL。"
        )
    worker_id = (source.get("AVATAR_WORKER_ID") or "").strip() or f"worker-{os.getpid()}"
    return WorkerSettings(
        database_url=database_url,
        worker_id=worker_id,
        max_attempts=_int_env(source, "AVATAR_WORKER_MAX_ATTEMPTS", 3, minimum=1),
        reclaim_stale_seconds=_int_env(
            source, "AVATAR_WORKER_STALE_SECONDS", 180, minimum=30
        ),
        poll_interval_seconds=_float_env(
            source, "AVATAR_WORKER_POLL_SECONDS", 2.0, minimum=0.1
        ),
        heartbeat_seconds=_float_env(
            source, "AVATAR_WORKER_HEARTBEAT_SECONDS", 10.0, minimum=1.0
        ),
        torch_threads=_int_env(source, "AVATAR_WORKER_TORCH_THREADS", 1, minimum=1),
        cache_dir=(source.get("ANNY_CACHE_DIR") or "").strip() or None,
        anny_model_dir=(source.get("ANNY_MODEL_DIR") or "").strip() or None,
        upload_root=(source.get("UPLOAD_ROOT") or "").strip() or None,
    )


__all__ = [
    "WorkerSettings",
    "WorkerSettingsError",
    "load_worker_settings",
]
