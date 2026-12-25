"""个人形象（Stage 20C）API：私有照片上传/读取/删除、质量检查、版本与拟合任务。

契约要点：
- 身份只来自服务端会话；请求里的任何 `user_id` 不参与判定。
- 写操作依赖全局 CSRF 中间件（双提交 Cookie + X-CSRF-Token）。
- 文件只存 `$UPLOAD_ROOT/avatars/`（私有目录），只经鉴权接口读取；
  响应统一 `Cache-Control: private, no-store`。
- 别人的、不存在的、已删除的统一 404，不泄露存在性。
- 未确认版本不可用于试穿；`TRYON_ENABLED = false`，本阶段只提供当前版本读取契约。
"""

from __future__ import annotations

import hashlib
import io
import uuid
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from PIL import Image
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_CHAINED_PERSON_INPUT,
    ERROR_AVATAR_FIT_IN_PROGRESS,
    ERROR_AVATAR_NOT_CONFIRMED,
    ERROR_AVATAR_OUT_OF_RANGE,
    ERROR_AVATAR_STATE_CONFLICT,
    ERROR_AVATAR_VERSION_STALE,
    ERROR_NOT_FOUND,
    ERROR_PAYLOAD_TOO_LARGE,
    ERROR_VALIDATION,
    ApiError,
)
from app.core.avatar import (
    CALIBRATION_VERSION,
    CONSENT_NOTICES,
    MODEL_VERSION,
    PHOTO_KINDS,
    assess_photo_quality,
    consent_text_sha256,
    current_consent_version,
    validate_targets,
)
from app.db import avatar as repo
from app.logging_setup import get_logger
from app.storage.images import InvalidImage, normalize_image
from app.storage.photos import PhotoStorage, UnsafePath

router = APIRouter(prefix="/api/avatars", tags=["avatars"])

_log = get_logger()

MAX_SINGLE_BYTES = 5 * 1024 * 1024
MAX_IDEMPOTENCY_KEY = 128
MAX_PHOTO_LIST = 50


# ---- helpers ----


def _storage(request: Request) -> PhotoStorage:
    storage = getattr(request.app.state, "photo_storage", None)
    if storage is not None:
        return storage
    from app.settings import load_upload_root

    storage = PhotoStorage(root=load_upload_root())
    request.app.state.photo_storage = storage
    return storage


def _photo_metrics(image: Image.Image) -> dict[str, float]:
    """Cheap deterministic statistics on a downscaled grayscale copy."""
    max_side = 512
    scale = min(1.0, max_side / max(image.width, image.height))
    size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
    gray = image.convert("L").resize(size)
    pixels = list(gray.tobytes())
    count = len(pixels)
    mean = sum(pixels) / count
    variance = sum((p - mean) ** 2 for p in pixels) / count
    # horizontal + vertical gradient mean as a sharpness proxy
    w, h = size
    grad_sum = 0.0
    grad_n = 0
    for y in range(h):
        row = y * w
        for x in range(w - 1):
            grad_sum += abs(pixels[row + x + 1] - pixels[row + x])
            grad_n += 1
    for y in range(h - 1):
        row = y * w
        nxt = (y + 1) * w
        for x in range(w):
            grad_sum += abs(pixels[nxt + x] - pixels[row + x])
            grad_n += 1
    sharpness = grad_sum / grad_n if grad_n else 0.0
    return {
        "brightness_mean": round(mean, 2),
        "brightness_std": round(variance ** 0.5, 2),
        "sharpness": round(sharpness, 2),
    }


def _quality(image_bytes: bytes, photo_kind: str, image: Any) -> dict[str, Any]:
    with Image.open(io.BytesIO(image_bytes)) as im:
        metrics = _photo_metrics(im)
    return assess_photo_quality(
        photo_kind,
        width=image.width,
        height=image.height,
        metrics=metrics,
    )


def _public_consent() -> dict[str, Any]:
    version = current_consent_version()
    return {"version": version, "text": CONSENT_NOTICES[version]}


def _public_version(version: repo.AvatarVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "avatar_id": version.avatar_id,
        "version_no": version.version_no,
        "status": version.status,
        "is_current": version.is_current,
        "user_confirmed": version.user_confirmed,
        "model_version": version.model_version,
        "calibration_version": version.calibration_version,
        "user_inputs": version.user_inputs,
        "parameter_sources": version.parameter_sources,
        "fitted_dimensions_cm": version.fitted_dimensions_cm,
        "fitting_errors_cm": version.fitting_errors_cm,
        "measurement_caliber": version.measurement_caliber,
        "anny_parameters": version.anny_parameters,
        "appearance_config": version.appearance_config,
        "photo_reference_id": version.photo_reference_id,
        "standard_views": version.standard_views,
        "confirmed_at": version.confirmed_at.isoformat() if version.confirmed_at else None,
        "superseded_at": version.superseded_at.isoformat() if version.superseded_at else None,
        "created_at": version.created_at.isoformat(),
        "updated_at": version.updated_at.isoformat(),
    }


def _public_photo(photo: repo.AvatarPhoto) -> dict[str, Any]:
    return {
        "id": photo.id,
        "photo_kind": photo.photo_kind,
        "url": f"/api/avatars/photos/{photo.id}",
        "mime_type": photo.mime_type,
        "width": photo.width,
        "height": photo.height,
        "byte_size": photo.byte_size,
        "sha256": photo.sha256.hex(),
        "quality_report": photo.quality_report,
        "consent_third_party_ai": photo.consent_third_party_ai,
        "consent_text_version": photo.consent_text_version,
        "consent_recorded_at": (
            photo.consent_recorded_at.isoformat() if photo.consent_recorded_at else None
        ),
        "created_at": photo.created_at.isoformat(),
    }


def _public_asset(asset: repo.AvatarAsset) -> dict[str, Any]:
    return {
        "id": asset.id,
        "avatar_version_id": asset.avatar_version_id,
        "asset_kind": asset.asset_kind,
        "url": f"/api/avatars/assets/{asset.id}",
        "mime_type": asset.mime_type,
        "width": asset.width,
        "height": asset.height,
        "byte_size": asset.byte_size,
        "sha256": asset.sha256.hex(),
        "view_evidence": asset.view_evidence,
        "model_version": asset.model_version,
        "prompt_version": asset.prompt_version,
        "created_at": asset.created_at.isoformat(),
    }


def _public_job(job: repo.FitJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "avatar_version_id": job.avatar_version_id,
        "idempotency_key": job.idempotency_key,
        "status": job.status,
        "input_payload": job.input_payload,
        "result_summary": job.result_summary,
        "error_code": job.error_code,
        "attempts": job.attempts,
        "model_version": job.model_version,
        "calibration_version": job.calibration_version,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def _version_or_404(
    conn: psycopg.Connection, *, user_id: str, version_id: str
) -> repo.AvatarVersion:
    version = repo.get_version(conn, user_id=user_id, version_id=version_id)
    if version is None:
        raise ApiError(ERROR_NOT_FOUND, "形象版本不存在")
    return version


def _asset_payload(conn: psycopg.Connection, version: repo.AvatarVersion) -> dict[str, Any]:
    assets = repo.list_assets(conn, user_id=version.user_id, version_id=version.id)
    return {"assets": [_public_asset(a) for a in assets]}


def _private_headers(mime_type: str) -> dict[str, str]:
    return {
        "Cache-Control": "private, no-store",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Type": mime_type,
    }


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _reject_unknown_user_fields(payload: dict[str, Any]) -> None:
    for key in payload:
        if key == "user_id" or key == "userId":
            raise ApiError(
                ERROR_VALIDATION,
                "不接受客户端传入 user_id",
                details={"invalid": {key: "身份只来自服务端会话"}},
            )


def _idempotency_key(payload: dict[str, Any]) -> str:
    key = payload.get("idempotency_key")
    if not isinstance(key, str) or not key.strip():
        raise ApiError(ERROR_VALIDATION, "缺少 idempotency_key")
    key = key.strip()
    if len(key) > MAX_IDEMPOTENCY_KEY:
        raise ApiError(ERROR_VALIDATION, "idempotency_key 过长")
    return key


# ---- consent notice ----


@router.get("/consent-notice")
def consent_notice() -> dict[str, Any]:
    return _public_consent()


# ---- photos ----


@router.post("/photos", status_code=201)
def upload_photo(
    request: Request,
    photo_kind: str = Form(default=""),
    consent_third_party_ai: bool = Form(default=False),
    consent_version: str = Form(default=""),
    image: UploadFile | None = File(default=None),
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    if photo_kind not in PHOTO_KINDS:
        raise ApiError(
            ERROR_VALIDATION,
            "photo_kind 只能是 face / front_full_body / side_full_body / back_full_body",
        )
    if image is None:
        raise ApiError(ERROR_VALIDATION, "缺少照片文件")
    data = image.file.read(MAX_SINGLE_BYTES + 1)
    if len(data) > MAX_SINGLE_BYTES:
        raise ApiError(ERROR_VALIDATION, "单张图片超过 5 MB 上限")
    try:
        normalized = normalize_image(data)
    except InvalidImage as exc:
        raise ApiError(ERROR_VALIDATION, f"图片不可用：{exc}") from None

    report = _quality(normalized.data, photo_kind, normalized)

    if consent_third_party_ai:
        version = consent_version.strip() or current_consent_version()
        text_hash = consent_text_sha256(version)
        if text_hash is None:
            raise ApiError(ERROR_VALIDATION, "未知的授权文本版本")
    else:
        version = None
        text_hash = None

    storage = _storage(request)
    user_id = current.user.id
    photo_id = str(uuid.uuid4())
    relative = storage.avatar_photo_path(
        user_id=user_id, photo_id=photo_id, extension=normalized.extension
    )
    try:
        storage.write_bytes(relative, normalized.data)
    except (OSError, UnsafePath):
        raise ApiError(ERROR_VALIDATION, "图片保存失败，请稍后重试") from None

    digest = hashlib.sha256(normalized.data).digest()
    try:
        photo = repo.insert_photo(
            conn,
            user_id=user_id,
            photo_id=photo_id,
            photo_kind=photo_kind,
            photo_path=relative,
            mime_type=normalized.mime_type,
            width=normalized.width,
            height=normalized.height,
            byte_size=normalized.byte_size,
            sha256=digest,
            quality_report=report,
            consent_third_party_ai=consent_third_party_ai,
            consent_text_version=version,
            consent_text_sha256=text_hash,
        )
    except Exception:
        try:
            storage.delete_avatar_photo(relative)
        except OSError:
            pass
        raise
    return {"photo": _public_photo(photo)}


@router.get("/photos")
def list_photos(
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    photos = repo.list_photos(conn, user_id=current.user.id)[:MAX_PHOTO_LIST]
    return {"photos": [_public_photo(p) for p in photos]}


@router.get("/photos/{photo_id}")
def read_photo(
    photo_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    photo = repo.get_photo(conn, user_id=current.user.id, photo_id=photo_id)
    if photo is None:
        raise ApiError(ERROR_NOT_FOUND, "照片不存在")
    storage = _storage(request)
    try:
        data = storage.resolve_inside(photo.photo_path).read_bytes()
    except (OSError, UnsafePath):
        raise ApiError(ERROR_NOT_FOUND, "照片不存在") from None
    return Response(content=data, headers=_private_headers(photo.mime_type))


@router.delete("/photos/{photo_id}")
def delete_photo(
    photo_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    try:
        photo = repo.soft_delete_photo(
            conn, user_id=current.user.id, photo_id=photo_id
        )
    except repo.NotFound:
        raise ApiError(ERROR_NOT_FOUND, "照片不存在") from None
    return {"photo": {"id": photo.id, "deleted_at": photo.deleted_at.isoformat()}}


# ---- versions ----


@router.get("/versions")
def list_versions(
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    versions = repo.list_versions(conn, user_id=current.user.id)
    return {"versions": [_public_version(v) for v in versions]}


@router.post("/versions", status_code=201)
async def create_version(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    raw_inputs = payload.get("user_inputs")
    if not isinstance(raw_inputs, dict):
        raise ApiError(ERROR_VALIDATION, "user_inputs 必须是对象")
    appearance = payload.get("appearance_config") or {}
    if not isinstance(appearance, dict):
        raise ApiError(ERROR_VALIDATION, "appearance_config 必须是对象")
    photo_refs = payload.get("photos") or []
    if not isinstance(photo_refs, list):
        raise ApiError(ERROR_VALIDATION, "photos 必须是数组")

    links: list[tuple[str, str]] = []
    seen_photos: set[str] = set()
    for item in photo_refs:
        if not isinstance(item, dict):
            raise ApiError(ERROR_VALIDATION, "photos 项必须是对象")
        role = item.get("role")
        photo_id = item.get("photo_id")
        if not isinstance(role, str) or not isinstance(photo_id, str):
            raise ApiError(ERROR_VALIDATION, "photos 项需要 role 与 photo_id")
        if photo_id in seen_photos:
            raise ApiError(ERROR_VALIDATION, "同一张照片不能在一个版本中重复引用")
        seen_photos.add(photo_id)
        links.append((role, photo_id))

    # Every referenced photo must exist and belong to the current user.
    for _role, photo_id in links:
        if repo.get_photo(conn, user_id=current.user.id, photo_id=photo_id) is None:
            raise ApiError(ERROR_NOT_FOUND, "照片不存在")

    validation = validate_targets(raw_inputs)
    if validation.status != "ok":
        raise ApiError(
            ERROR_AVATAR_OUT_OF_RANGE,
            validation.message,
            details={"errors": validation.errors, "raw_inputs": validation.raw_inputs},
        )

    photo_reference_id = links[0][1] if links else None
    try:
        version = repo.create_version(
            conn,
            user_id=current.user.id,
            raw_inputs=validation.raw_inputs,
            parameter_sources=validation.parameter_sources,
            appearance_config=appearance,
            photo_links=links,
            photo_reference_id=photo_reference_id,
        )
    except repo.StateConflict as exc:
        raise ApiError(ERROR_VALIDATION, str(exc)) from None
    except repo.DuplicateVersion:
        raise ApiError(ERROR_AVATAR_STATE_CONFLICT, "请重试创建版本") from None
    return {"version": _public_version(version)}


@router.get("/versions/{version_id}")
def read_version(
    version_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    version = _version_or_404(conn, user_id=current.user.id, version_id=version_id)
    jobs = repo.list_jobs(conn, user_id=current.user.id, version_id=version.id)
    return {
        "version": _public_version(version),
        **_asset_payload(conn, version),
        "jobs": [_public_job(j) for j in jobs],
    }


@router.patch("/versions/{version_id}")
async def update_version(
    version_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    version = _version_or_404(conn, user_id=current.user.id, version_id=version_id)
    raw_inputs = payload.get("user_inputs", version.user_inputs)
    appearance = payload.get("appearance_config", version.appearance_config)
    if not isinstance(raw_inputs, dict) or not isinstance(appearance, dict):
        raise ApiError(ERROR_VALIDATION, "user_inputs / appearance_config 必须是对象")
    validation = validate_targets(raw_inputs)
    if validation.status != "ok":
        raise ApiError(
            ERROR_AVATAR_OUT_OF_RANGE,
            validation.message,
            details={"errors": validation.errors, "raw_inputs": validation.raw_inputs},
        )
    try:
        updated = repo.update_version_draft(
            conn,
            user_id=current.user.id,
            version_id=version_id,
            raw_inputs=validation.raw_inputs,
            parameter_sources=validation.parameter_sources,
            appearance_config=appearance,
        )
    except repo.StateConflict:
        raise ApiError(
            ERROR_AVATAR_STATE_CONFLICT,
            "当前状态不允许编辑（仅草稿或拟合失败版本可改）",
        ) from None
    return {"version": _public_version(updated)}


@router.post("/versions/{version_id}/fit", status_code=202)
async def submit_fit(
    version_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    key = _idempotency_key(payload)

    # Existing idempotent request returns the same job (no new computation).
    existing = repo.get_job_by_idempotency(
        conn, user_id=current.user.id, idempotency_key=key
    )
    if existing is not None:
        return {"job": _public_job(existing), "idempotent_replay": True}

    version = _version_or_404(conn, user_id=current.user.id, version_id=version_id)
    validation = validate_targets(version.user_inputs)
    if validation.status != "ok":
        raise ApiError(
            ERROR_AVATAR_OUT_OF_RANGE,
            validation.message,
            details={"errors": validation.errors, "raw_inputs": validation.raw_inputs},
        )
    try:
        job, created = repo.create_fit_job(
            conn,
            user_id=current.user.id,
            version_id=version.id,
            idempotency_key=key,
            input_payload={
                "targets": validation.targets_cm,
                "parameter_sources": validation.parameter_sources,
                "weight_kg": validation.weight_kg,
            },
        )
    except repo.NotFound:
        raise ApiError(ERROR_NOT_FOUND, "形象版本不存在") from None
    except repo.StateConflict as exc:
        if "active" in str(exc) or "status: fitting" in str(exc):
            raise ApiError(ERROR_AVATAR_FIT_IN_PROGRESS, "该版本已有进行中的拟合任务") from None
        raise ApiError(ERROR_AVATAR_STATE_CONFLICT, str(exc)) from None
    return {"job": _public_job(job), "idempotent_replay": not created}


@router.post("/versions/{version_id}/confirm")
async def confirm_version(
    version_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    try:
        version = repo.confirm_version(
            conn, user_id=current.user.id, version_id=version_id
        )
    except repo.NotFound:
        raise ApiError(ERROR_NOT_FOUND, "形象版本不存在") from None
    except repo.StateConflict as exc:
        raise ApiError(
            ERROR_AVATAR_STATE_CONFLICT,
            f"当前状态不能确认：{exc}",
        ) from None
    return {"version": _public_version(version)}


@router.post("/versions/{version_id}/discard")
async def discard_version(
    version_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    try:
        version = repo.discard_version(
            conn, user_id=current.user.id, version_id=version_id
        )
    except repo.NotFound:
        raise ApiError(ERROR_NOT_FOUND, "形象版本不存在") from None
    except repo.StateConflict as exc:
        raise ApiError(ERROR_AVATAR_STATE_CONFLICT, str(exc)) from None
    return {"version": _public_version(version)}


# ---- assets ----


@router.get("/assets/{asset_id}")
def read_asset(
    asset_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    asset = repo.get_asset(conn, user_id=current.user.id, asset_id=asset_id)
    if asset is None:
        raise ApiError(ERROR_NOT_FOUND, "资产不存在")
    storage = _storage(request)
    try:
        data = storage.resolve_inside(asset.storage_path).read_bytes()
    except (OSError, UnsafePath):
        raise ApiError(ERROR_NOT_FOUND, "资产不存在") from None
    return Response(content=data, headers=_private_headers(asset.mime_type))


# ---- jobs ----


@router.get("/jobs/{job_id}")
def read_job(
    job_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    job = repo.get_job(conn, user_id=current.user.id, job_id=job_id)
    if job is None:
        raise ApiError(ERROR_NOT_FOUND, "拟合任务不存在")
    return {"job": _public_job(job)}


# ---- current confirmed avatar (read-only contract for try-on) ----


@router.get("/current")
def read_current(
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    version = repo.get_current_confirmed(conn, user_id=current.user.id)
    if version is None:
        raise ApiError(ERROR_AVATAR_NOT_CONFIRMED, "还没有已确认的个人形象")
    assets = repo.list_assets(conn, user_id=current.user.id, version_id=version.id)
    person_reference = next(
        (a for a in assets if a.asset_kind == "realistic_standard_image"), None
    )
    return {
        "avatar_id": version.avatar_id,
        "avatar_version_id": version.id,
        "avatar_version_no": version.version_no,
        "is_current": True,
        "model_version": version.model_version,
        "calibration_version": version.calibration_version,
        "measurement_caliber": version.measurement_caliber,
        "fitted_dimensions_cm": version.fitted_dimensions_cm,
        "appearance_config": version.appearance_config,
        "person_reference": (
            _public_asset(person_reference) if person_reference is not None else None
        ),
        "assets": [_public_asset(a) for a in assets],
    }


@router.post("/tryon/validate")
async def validate_tryon_binding(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """Validate a try-on request's avatar binding without generating anything.

    - Only the user's current confirmed version is accepted.
    - A request carrying a previous try-on output as its person input is
      rejected (no chained try-on references).
    - `TRYON_ENABLED` is false; this endpoint never calls a paid model.
    """
    payload = await _json_body(request)
    _reject_unknown_user_fields(payload)
    for forbidden in ("person_image", "person_image_url", "previous_tryon_id", "source_tryon_id"):
        if payload.get(forbidden):
            raise ApiError(
                ERROR_CHAINED_PERSON_INPUT,
                "试穿人物参考只能使用当前已确认版本的固定人物图，禁止使用上一次试穿结果",
            )
    version_id = payload.get("avatar_version_id")
    if not isinstance(version_id, str) or not version_id:
        raise ApiError(ERROR_VALIDATION, "缺少 avatar_version_id")
    version = repo.get_current_confirmed(conn, user_id=current.user.id)
    if version is None:
        raise ApiError(ERROR_AVATAR_NOT_CONFIRMED, "还没有已确认的个人形象")
    if version.id != version_id:
        raise ApiError(
            ERROR_AVATAR_VERSION_STALE,
            "试穿请求绑定的形象版本已不是当前已确认版本",
        )
    assets = repo.list_assets(conn, user_id=current.user.id, version_id=version.id)
    person_reference = next(
        (a for a in assets if a.asset_kind == "realistic_standard_image"), None
    )
    if person_reference is None:
        raise ApiError(
            ERROR_AVATAR_STATE_CONFLICT,
            "当前版本尚无可用的标准人物参考图（需要先完成写实标准人物图）",
        )
    return {
        "accepted": True,
        "tryon_enabled": False,
        "avatar_id": version.avatar_id,
        "avatar_version_id": version.id,
        "avatar_version_no": version.version_no,
        "person_reference_asset_id": person_reference.id,
        "person_reference_sha256": person_reference.sha256.hex(),
    }


@router.get("/health-contract")
def health_contract() -> dict[str, Any]:
    return {
        "model_version": MODEL_VERSION,
        "calibration_version": CALIBRATION_VERSION,
        "tryon_enabled": False,
    }
