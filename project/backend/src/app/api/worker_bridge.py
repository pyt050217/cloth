"""内部 Worker 桥接接口（Stage 20C-2 Phase 1，方案 A：独立 Worker + Web 认证文件传输）。

背景：appdeploy 是「单项目单容器」平台，Worker 作为第二个项目无法直接使用 Web 的
`DATABASE_URL`，也无法共享 `$DATA_DIR`。方案 A 让 Worker 通过 HTTPS 调用 Web 的
内部接口完成：领取任务、心跳、上传真实 GLB、写回测量结果/失败状态。Web 仍是
数据库与私有文件的唯一所有者；Worker 只持有服务令牌，不接触数据库或文件系统。

安全边界：
- 认证只认环境变量 `AVATAR_WORKER_TOKEN`（≥16 字符）→ 请求头 `X-Worker-Token`，
  恒定时间比较；未配置或错误一律 404（不泄露端点存在）。
- 路径前缀 `/api/internal/worker/`，不经过普通用户会话；全局 CSRF 中间件对该前缀
  在令牌正确时放行（见 middleware.py）。
- 不信任 Worker 传入的 user_id 以外的任意路径/文件名：GLB 只写服务端为 (user,
  avatar, version) 计算出的标准路径 `avatars/<u>/<a>/<v>/mesh/mesh.glb`。
- 任务更新仍经过 `db/avatar.py` 的状态条件（job 必须 running 且属于该 user/version）。
- 服务令牌、GLB 内容、私有路径都不写入日志。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from app.api.deps import get_db
from app.api.errors import ERROR_NOT_FOUND, ERROR_VALIDATION, ApiError
from app.api.middleware import WORKER_TOKEN_HEADER
from app.core.avatar import CALIBRATION_VERSION, MODEL_VERSION
from app.db import avatar as repo
from app.logging_setup import get_logger
from app.settings import load_worker_bridge_token
from app.storage.photos import PhotoStorage, UnsafePath

router = APIRouter(prefix="/api/internal/worker", tags=["worker-bridge"])

_log = get_logger()

MAX_GLB_BYTES = 4 * 1024 * 1024


def _require_worker(request: Request) -> None:
    token = load_worker_bridge_token()
    supplied = request.headers.get(WORKER_TOKEN_HEADER) or ""
    import hmac

    if not token or not supplied or not hmac.compare_digest(supplied, token):
        raise ApiError(ERROR_NOT_FOUND, "接口不存在")


def _storage(request: Request) -> PhotoStorage:
    storage = getattr(request.app.state, "photo_storage", None)
    if storage is not None:
        return storage
    from app.settings import load_upload_root

    storage = PhotoStorage(root=load_upload_root())
    request.app.state.photo_storage = storage
    return storage


def _job_payload(job: repo.FitJob, version: repo.AvatarVersion | None) -> dict[str, Any]:
    return {
        "id": job.id,
        "user_id": job.user_id,
        "avatar_version_id": job.avatar_version_id,
        "idempotency_key": job.idempotency_key,
        "attempts": job.attempts,
        "input_payload": job.input_payload,
        "model_version": job.model_version,
        "calibration_version": job.calibration_version,
        "version": {
            "id": version.id,
            "avatar_id": version.avatar_id,
            "version_no": version.version_no,
            "status": version.status,
            "user_inputs": version.user_inputs,
            "parameter_sources": version.parameter_sources,
        }
        if version is not None
        else None,
    }


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


@router.get("/health")
def bridge_health(request: Request) -> dict[str, Any]:
    _require_worker(request)
    return {
        "ok": True,
        "model_version": MODEL_VERSION,
        "calibration_version": CALIBRATION_VERSION,
        "tryon_enabled": False,
    }


@router.post("/jobs/claim")
def claim_job(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_worker(request)
    payload = _parse_claim_query(request)
    try:
        max_attempts = max(1, int(payload["max_attempts"]))
        stale = max(30, int(payload["reclaim_stale_seconds"]))
    except ValueError:
        raise ApiError(ERROR_VALIDATION, "参数必须是整数") from None
    job = repo.claim_next_job(
        conn,
        worker_id=str(payload["worker_id"])[:80],
        max_attempts=max_attempts,
        reclaim_stale_seconds=stale,
    )
    if job is None:
        return {"job": None}
    version = repo.job_input_version(conn, job=job)
    if version is None:
        repo.fail_job(conn, job=job, error_code="version_missing")
        return {"job": None, "failed": "version_missing"}
    _log.info(
        "worker bridge claimed job=%s version=%s attempt=%s",
        job.id,
        job.avatar_version_id,
        job.attempts,
    )
    return {"job": _job_payload(job, version)}


def _parse_claim_query(request: Request) -> dict[str, str]:
    return {
        "worker_id": request.query_params.get("worker_id", "worker"),
        "max_attempts": request.query_params.get("max_attempts", "3"),
        "reclaim_stale_seconds": request.query_params.get("reclaim_stale_seconds", "180"),
    }


@router.post("/jobs/{job_id}/heartbeat")
async def heartbeat_job(
    job_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_worker(request)
    body = await _json_body(request)
    worker_id = body.get("worker_id")
    if not isinstance(worker_id, str) or not worker_id:
        raise ApiError(ERROR_VALIDATION, "缺少 worker_id")
    ok = repo.heartbeat_job(conn, job_id=job_id, worker_id=worker_id)
    return {"ok": bool(ok)}


@router.post("/jobs/{job_id}/glb")
async def upload_glb(
    job_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_worker(request)
    worker_id = request.query_params.get("worker_id", "")
    data = await request.body()
    if len(data) > MAX_GLB_BYTES:
        raise ApiError(ERROR_VALIDATION, "GLB 超过大小上限")
    if data[:4] != b"glTF":
        raise ApiError(ERROR_VALIDATION, "不是合法的 GLB 文件")
    job = _find_running_job(conn, job_id=job_id, worker_id=worker_id)
    if job is None:
        raise ApiError(ERROR_NOT_FOUND, "任务不存在或不是运行中")
    version = repo.job_input_version(conn, job=job)
    if version is None:
        raise ApiError(ERROR_NOT_FOUND, "版本不存在")
    storage = _storage(request)
    try:
        relative = storage.avatar_asset_path(
            user_id=job.user_id,
            avatar_id=version.avatar_id,
            version_no=version.version_no,
            subdir="mesh",
            filename="mesh.glb",
        )
        storage.write_bytes(relative, data)
    except (OSError, UnsafePath):
        raise ApiError(ERROR_VALIDATION, "GLB 保存失败") from None
    digest = hashlib.sha256(data).digest()
    stored = _upsert_mesh_asset(
        conn,
        job=job,
        storage_relative=relative,
        byte_size=len(data),
        sha256=digest,
    )
    return {
        "asset": {
            "id": stored.id,
            "asset_kind": stored.asset_kind,
            "byte_size": stored.byte_size,
            "sha256": stored.sha256.hex(),
        }
    }


def _find_running_job(conn, *, job_id: str, worker_id: str) -> repo.FitJob | None:
    with conn.cursor() as cur:
        cur.execute(
            "select user_id from avatar_fit_jobs where id = %s and status = 'running' "
            "and worker_id = %s",
            (job_id, worker_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return repo.get_job(conn, user_id=str(row[0]), job_id=job_id)


def _upsert_mesh_asset(conn, *, job: repo.FitJob, storage_relative: str, byte_size: int, sha256: bytes) -> repo.AvatarAsset:
    with conn.cursor() as cur:
        cur.execute(
            "select id from avatar_assets where user_id = %s and avatar_version_id = %s "
            "and asset_kind = 'mesh_glb' and deleted_at is null",
            (job.user_id, job.avatar_version_id),
        )
        existing = cur.fetchone()
    if existing is not None:
        with conn.cursor() as cur:
            cur.execute(
                "update avatar_assets set storage_path = %s, mime_type = %s, "
                "byte_size = %s, sha256 = %s, deleted_at = null where id = %s and user_id = %s",
                (storage_relative, "model/gltf-binary", byte_size, sha256, existing[0], job.user_id),
            )
        conn.commit()
        asset = repo.get_asset(conn, user_id=job.user_id, asset_id=str(existing[0]))
        assert asset is not None
        return asset
    return repo.insert_asset(
        conn,
        user_id=job.user_id,
        version_id=job.avatar_version_id,
        asset_kind="mesh_glb",
        storage_path=storage_relative,
        mime_type="model/gltf-binary",
        width=None,
        height=None,
        byte_size=byte_size,
        sha256=sha256,
        view_evidence=None,
        model_version=MODEL_VERSION,
        prompt_version=None,
    )


@router.post("/jobs/{job_id}/complete")
async def complete_job(
    job_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_worker(request)
    body = await _json_body(request)
    worker_id = body.get("worker_id")
    if not isinstance(worker_id, str) or not worker_id:
        raise ApiError(ERROR_VALIDATION, "缺少 worker_id")
    job = _find_running_job(conn, job_id=job_id, worker_id=worker_id)
    if job is None:
        raise ApiError(ERROR_NOT_FOUND, "任务不存在或不是运行中")
    fitted = body.get("fitted_dimensions_cm")
    errors = body.get("fitting_errors_cm")
    anny = body.get("anny_parameters")
    summary = body.get("result_summary")
    if not all(isinstance(x, dict) for x in (fitted, errors, anny, summary)):
        raise ApiError(ERROR_VALIDATION, "拟合结果字段必须是对象")
    try:
        repo.complete_job(
            conn,
            job=job,
            fitted_dimensions_cm=fitted,
            fitting_errors_cm=errors,
            anny_parameters=anny,
            result_summary=summary,
        )
    except repo.StateConflict:
        raise ApiError(ERROR_NOT_FOUND, "任务状态已变化") from None
    _log.info("worker bridge completed job=%s version=%s", job.id, job.avatar_version_id)
    return {"ok": True}


@router.post("/jobs/{job_id}/fail")
async def fail_job(
    job_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_worker(request)
    body = await _json_body(request)
    worker_id = body.get("worker_id")
    error_code = body.get("error_code")
    if not isinstance(worker_id, str) or not worker_id:
        raise ApiError(ERROR_VALIDATION, "缺少 worker_id")
    if not isinstance(error_code, str) or not error_code.strip():
        raise ApiError(ERROR_VALIDATION, "缺少 error_code")
    job = _find_running_job(conn, job_id=job_id, worker_id=worker_id)
    if job is None:
        raise ApiError(ERROR_NOT_FOUND, "任务不存在或不是运行中")
    summary = body.get("result_summary")
    repo.fail_job(
        conn,
        job=job,
        error_code=error_code.strip()[:80],
        result_summary=summary if isinstance(summary, dict) else {},
    )
    _log.info("worker bridge failed job=%s code=%s", job.id, error_code.strip()[:40])
    return {"ok": True}
