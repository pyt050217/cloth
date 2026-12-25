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
    # Stage 20C-2 Phase 1: cross-project HTTP bridge (Option A).
    # When `web_base_url` is set the worker talks to the Web app's
    # service-token-authenticated internal API instead of PostgreSQL/files.
    web_base_url: str | None = None
    worker_token: str | None = None
    health_port: int | None = None

    @property
    def transport(self) -> str:
        return "http" if self.web_base_url else "db"

    def __str__(self) -> str:  # never print the database URL or token
        return (
            f"WorkerSettings(worker_id={self.worker_id!r}, transport={self.transport!r}, "
            f"max_attempts={self.max_attempts}, "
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
    web_base_url = (source.get("AVATAR_WEB_BASE_URL") or "").strip().rstrip("/") or None
    worker_token = (source.get("AVATAR_WORKER_TOKEN") or "").strip() or None
    if web_base_url and not worker_token:
        raise WorkerSettingsError(
            "设置了 AVATAR_WEB_BASE_URL 时必须同时设置 AVATAR_WORKER_TOKEN。"
        )
    if require_database_url and not database_url and not web_base_url:
        raise WorkerSettingsError(
            "缺少环境变量 DATABASE_URL（或跨项目 HTTP 桥的 AVATAR_WEB_BASE_URL）："
            "Worker 需要数据库或 Web 桥接接口。"
        )
    # Platform injects PORT for every project; the worker exposes only a minimal
    # HTTP /health endpoint so the platform healthcheck passes (no business API).
    raw_port = (source.get("AVATAR_WORKER_HEALTH_PORT") or source.get("PORT") or "").strip()
    health_port: int | None = None
    if raw_port:
        if (source.get("AVATAR_WORKER_HEALTH") or "").strip().lower() in ("0", "false", "no"):
            health_port = None
        else:
            try:
                health_port = int(raw_port)
            except ValueError:
                raise WorkerSettingsError("AVATAR_WORKER_HEALTH_PORT/PORT 必须是整数") from None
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
        web_base_url=web_base_url,
        worker_token=worker_token,
        health_port=health_port,
    )


__all__ = [
    "WorkerSettings",
    "WorkerSettingsError",
    "load_worker_settings",
]
