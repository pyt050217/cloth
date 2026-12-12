"""衣橱 CRUD（T2.3）：`/api/garments`。

约定（计划 §5 冻结契约）：
- 身份只来自服务端会话；请求体里的 `user_id` 属于未知字段，直接 400。
- 所有查询都限定当前用户；别人的 ID 与不存在的 ID 一律 404，不泄露存在性。
- 删除是软删除：历史事件/计划仍引用该衣物时也能"删除"，且不破坏引用。
- CSRF 由 `CsrfMiddleware` 统一拦截（PATCH/DELETE 都在 UNSAFE_METHODS 内），
  这里不重复实现，避免两条校验路径不一致。
"""

from __future__ import annotations

from typing import Any, Mapping

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_NOT_FOUND,
    ERROR_PHOTO_REQUIRED,
    ERROR_VALIDATION,
    ApiError,
)
from app.api.garment_deletion import delete_garment_with_photos
from app.api.garment_creation import (
    BatchConflict,
    BatchCreationItem,
    CreationRequest,
    GarmentCreationError,
    create_garment_with_photos,
    create_garments_from_batch,
)
from app.db.garment_photos import (
    MAX_PHOTOS,
    delete_photo as db_delete_photo,
    list_photos as db_list_photos,
)
from app.db.photo_batches import BatchNotFound
from app.core.garments import validate_garment
from app.core.models import Garment
from app.db.garments import (
    StaleWashVersion,
    UnknownLocation,
    create_garment,
    get_garment,
    list_garments,
    update_garment,
)

router = APIRouter(prefix="/api/garments", tags=["garments"])

#: 批量确认一次最多处理多少件衣物；与日常照片单批最多 8 张相乘留有余量。
MAX_BATCH_ITEMS = 24


def _storage_for(request: Request):
    """取存储门面：优先 `app.state.photo_storage`，否则按 UPLOAD_ROOT 构建。"""
    from app.storage.photos import PhotoStorage
    from app.settings import load_upload_root

    return getattr(request.app.state, "photo_storage", None) or PhotoStorage(
        root=load_upload_root()
    )



def _public_garment(garment: Garment) -> dict[str, Any]:
    return {
        "id": garment.id,
        "user_id": garment.user_id,
        "name": garment.name,
        "category": str(garment.category),
        "location_id": garment.location_id,
        "wash_status": str(garment.wash_status),
        "wash_state_version": garment.wash_state_version,
        "color": garment.color,
        "style_tags": list(garment.style_tags),
        "warmth_level": garment.warmth_level,
        "price_cents": garment.price_cents,
        "confirmation_status": str(garment.confirmation_status),
        "ownership_status": str(garment.ownership_status),
        "deleted_at": (
            garment.deleted_at.isoformat() if garment.deleted_at is not None else None
        ),
    }


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - 非 JSON 一律按校验错误处理
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _validated(payload: Mapping[str, Any], *, partial: bool) -> Mapping[str, Any]:
    """复用 core 的枚举/可选字段校验。

    创建时必填字段缺失由 `validate_garment` 负责；修改是部分更新，不必填齐，
    但**显式传了的**必填字段仍不能是空值——否则会撞库里的 not-null / CHECK
    约束变成 500。所以这里只过滤「传入且为空」的必填字段。
    """
    result = validate_garment(payload)
    if partial:
        missing = tuple(name for name in result.missing if name in payload)
    else:
        missing = result.missing

    if missing or result.invalid or result.unknown:
        details: dict[str, Any] = {}
        if missing:
            details["missing"] = list(missing)
        if result.invalid:
            details["invalid"] = dict(result.invalid)
        if result.unknown:
            details["unknown"] = list(result.unknown)
        raise ApiError(ERROR_VALIDATION, "衣物字段不符合要求", details=details)
    return payload


def _coerce_form_numbers(payload: dict[str, Any]) -> dict[str, Any]:
    """multipart 的字段都是字符串；把数字字段还原成 int，非法值原样留给校验。

    不在这里做业务判断——`core.garments` 才是唯一校验入口，这里只做类型转换。
    """
    for name in ("warmth_level", "price_cents"):
        if name not in payload:
            continue
        raw = payload[name]
        if isinstance(raw, str):
            try:
                payload[name] = int(raw.strip())
            except ValueError:
                # 保留原字符串，交给 validate_garment 报可读错误
                payload[name] = raw
    return payload


def _public_photo(photo) -> dict[str, Any]:
    return {
        "id": photo.id,
        "url": f"/api/photos/garment/{photo.id}",
        "position": photo.position,
        "source_type": photo.source_type,
        "created_at": (
            photo.created_at.isoformat()
            if hasattr(photo.created_at, "isoformat")
            else photo.created_at
        ),
    }


def _not_found() -> ApiError:
    return ApiError(ERROR_NOT_FOUND, "衣物不存在")


@router.get("")
def list_all(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    location_id = request.query_params.get("location_id") or None
    garments = list_garments(
        conn, user_id=current.user.id, location_id=location_id
    )
    return {"garments": [_public_garment(g) for g in garments]}


@router.post("", status_code=201)
async def create(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """新建正式衣物（multipart，P2 已批准 A 方案）。

    必须带 1–3 张照片：单件流程给批次原图 id，日常流程给已裁剪区域 id。
    全部校验、插入、文件迁移、批次 consumed 在**同一事务**内完成。
    从 `app.state.photo_storage` 取存储门面，测试可替换。
    """
    from starlette.concurrency import run_in_threadpool

    form = await request.form()
    created = await run_in_threadpool(
        _create_from_form, conn, current, request, form
    )
    return created


def _create_from_form(
    conn: psycopg.Connection,
    current: CurrentUser,
    request: Request,
    form: Any,
) -> dict[str, Any]:
    batch_id = str(form.get("batch_id") or "").strip()
    photo_ids = [str(value) for value in form.getlist("photo_ids")]

    if not photo_ids:
        raise ApiError(
            ERROR_PHOTO_REQUIRED,
            "新建衣物必须带 1–3 张照片",
            details={"missing": ["photo_ids"]},
        )
    if len(photo_ids) > MAX_PHOTOS:
        raise ApiError(
            ERROR_VALIDATION,
            "照片最多 3 张",
            details={"invalid": {"photo_ids": f"最多 {MAX_PHOTOS} 张"}},
        )
    if not batch_id:
        raise ApiError(
            ERROR_VALIDATION,
            "缺少 batch_id",
            details={"missing": ["batch_id"]},
        )

    payload: dict[str, Any] = {
        key: form.get(key)
        for key in (
            "name", "category", "location_id", "wash_status",
            "color", "warmth_level", "price_cents",
        )
        if form.get(key) not in (None, "")
    }
    if "style_tags" in form:
        payload["style_tags"] = [
            tag for tag in str(form.get("style_tags")).split(",") if tag.strip()
        ]
    # 非白名单字段不能被静默丢弃：交给 core 的 unknown 检查报 400。
    # batch_id / photo_ids / style_tags 是接口自身的字段，不算衣物属性。
    interface_keys = {"batch_id", "photo_ids", "style_tags"}
    for key in form.keys():
        if key not in interface_keys and key not in payload:
            payload[key] = form.get(key)

    payload = _coerce_form_numbers(payload)

    from app.storage.photos import PhotoStorage
    from app.settings import load_upload_root

    storage = getattr(request.app.state, "photo_storage", None) or PhotoStorage(
        root=load_upload_root()
    )
    try:
        result = create_garment_with_photos(
            conn,
            storage,
            CreationRequest(
                user_id=current.user.id,
                batch_id=batch_id,
                fields=payload,
                photo_ids=tuple(photo_ids),
            ),
        )
    except BatchNotFound:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在") from None
    except BatchConflict:
        raise ApiError(
            ERROR_VALIDATION, "该批次已被确认或已失效"
        ) from None
    except UnknownLocation:
        raise ApiError(
            ERROR_VALIDATION,
            "地点不存在或不属于当前用户",
            details={"invalid": {"location_id": "地点不存在或不属于当前用户"}},
        ) from None
    except GarmentCreationError as exc:
        details = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
        if details.get("photo_ids") == "photo_required":
            raise ApiError(ERROR_PHOTO_REQUIRED, "新建衣物必须带 1–3 张照片") from None
        raise ApiError(ERROR_VALIDATION, "衣物字段不符合要求", details=details) from None

    return {
        "garment": _public_garment(result.garment),
        "photos": [_public_photo(photo) for photo in result.photos],
    }


@router.post("/batch", status_code=201)
async def create_batch(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """一次确认多件正式衣物（JSON，D23 批量审核）。

    请求体：`{batch_id, items: [{fields: {...}, photo_ids: [...]}, ...]}`。
    每件衣物带走自己那组照片/区域；批次在全部建好后置 consumed。
    任一件失败整体回滚，不产生半批衣物。
    """
    from starlette.concurrency import run_in_threadpool

    payload = await _json_body(request)
    return await run_in_threadpool(
        _create_batch_from_json, conn, current, request, payload
    )


def _create_batch_from_json(
    conn: psycopg.Connection,
    current: CurrentUser,
    request: Request,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    batch_id = payload.get("batch_id")
    raw_items = payload.get("items")
    if not isinstance(batch_id, str) or not batch_id.strip():
        raise ApiError(
            ERROR_VALIDATION,
            "缺少 batch_id",
            details={"missing": ["batch_id"]},
        )
    if not isinstance(raw_items, list) or not raw_items:
        raise ApiError(
            ERROR_VALIDATION,
            "items 必须是非空数组",
            details={"invalid": {"items": "必须是非空数组"}},
        )
    if len(raw_items) > MAX_BATCH_ITEMS:
        raise ApiError(
            ERROR_VALIDATION,
            f"一次最多确认 {MAX_BATCH_ITEMS} 件衣物",
            details={"invalid": {"items": f"最多 {MAX_BATCH_ITEMS} 件"}},
        )

    items: list[BatchCreationItem] = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, Mapping):
            raise ApiError(
                ERROR_VALIDATION,
                f"items[{index}] 必须是对象",
                details={"invalid": {"items": f"第 {index + 1} 项不是对象"}},
            )
        fields = raw.get("fields")
        photo_ids = raw.get("photo_ids")
        if not isinstance(fields, Mapping):
            raise ApiError(
                ERROR_VALIDATION,
                f"items[{index}].fields 必须是对象",
                details={"invalid": {"fields": f"第 {index + 1} 项缺少 fields"}},
            )
        if not isinstance(photo_ids, list) or not all(
            isinstance(pid, str) for pid in photo_ids
        ):
            raise ApiError(
                ERROR_VALIDATION,
                f"items[{index}].photo_ids 必须是字符串数组",
                details={"invalid": {"photo_ids": f"第 {index + 1} 项 photo_ids 非法"}},
            )
        items.append(
            BatchCreationItem(fields=dict(fields), photo_ids=tuple(photo_ids))
        )

    storage = _storage_for(request)
    try:
        result = create_garments_from_batch(
            conn,
            storage,
            user_id=current.user.id,
            batch_id=batch_id.strip(),
            items=tuple(items),
        )
    except BatchNotFound:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在") from None
    except BatchConflict:
        raise ApiError(ERROR_VALIDATION, "该批次已被确认或已失效") from None
    except UnknownLocation:
        raise ApiError(
            ERROR_VALIDATION,
            "地点不存在或不属于当前用户",
            details={"invalid": {"location_id": "地点不存在或不属于当前用户"}},
        ) from None
    except GarmentCreationError as exc:
        details = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
        if details.get("photo_ids") == "photo_required":
            raise ApiError(ERROR_PHOTO_REQUIRED, "每件衣物必须带照片") from None
        raise ApiError(ERROR_VALIDATION, "衣物字段不符合要求", details=details) from None

    return {
        "garments": [
            {
                "garment": _public_garment(item.garment),
                "photos": [_public_photo(photo) for photo in item.photos],
            }
            for item in result.created
        ]
    }


@router.get("/{garment_id}")
def detail(
    garment_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    garment = get_garment(conn, user_id=current.user.id, garment_id=garment_id)
    if garment is None:
        raise _not_found()
    return {"garment": _public_garment(garment)}


@router.patch("/{garment_id}")
async def patch(
    garment_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    raw = await _json_body(request)
    # 乐观并发令牌：不是衣物字段，先摘下再校验，避免被判为 unknown。
    expected_wash_version = raw.pop("expected_wash_version", None)
    if expected_wash_version is not None and (
        isinstance(expected_wash_version, bool)
        or not isinstance(expected_wash_version, int)
        or expected_wash_version < 0
    ):
        raise ApiError(
            ERROR_VALIDATION,
            "expected_wash_version 必须是非负整数",
            details={"invalid": {"expected_wash_version": "必须是非负整数"}},
        )
    payload = _validated(raw, partial=True)
    changes = dict(payload)
    if "name" in changes:
        changes["name"] = str(changes["name"]).strip()
    try:
        garment = update_garment(
            conn,
            user_id=current.user.id,
            garment_id=garment_id,
            changes=changes,
            expected_wash_version=expected_wash_version,
        )
    except UnknownLocation:
        raise ApiError(
            ERROR_VALIDATION,
            "地点不存在或不属于当前用户",
            details={"invalid": {"location_id": "地点不存在或不属于当前用户"}},
        ) from None
    except StaleWashVersion:
        raise ApiError(
            ERROR_VALIDATION,
            "洗涤状态已被其他操作修改，请刷新后重试",
            details={"invalid": {"wash_state_version": "版本已过期"}},
        ) from None
    if garment is None:
        raise _not_found()
    return {"garment": _public_garment(garment)}


@router.get("/{garment_id}/photos")
def list_photos(
    garment_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """历史衣物没有照片行：返回 `{"photos": []}`，不是 404。"""
    garment = get_garment(conn, user_id=current.user.id, garment_id=garment_id)
    if garment is None:
        raise _not_found()
    photos = db_list_photos(conn, user_id=current.user.id, garment_id=garment.id)
    return {"photos": [_public_photo(photo) for photo in photos]}


@router.delete("/{garment_id}/photos/{photo_id}", status_code=204)
def delete_photo(
    garment_id: str,
    photo_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    """删除一张照片；剩 0 张时 422（除非同事务里衣物也被软删除）。"""
    garment = get_garment(conn, user_id=current.user.id, garment_id=garment_id)
    if garment is None:
        raise _not_found()
    photos = db_list_photos(conn, user_id=current.user.id, garment_id=garment.id)
    if not any(photo.id == photo_id for photo in photos):
        raise _not_found()
    if len(photos) <= 1:
        raise ApiError(
            ERROR_PHOTO_REQUIRED, "每件衣物至少保留 1 张照片"
        )
    db_delete_photo(
        conn, user_id=current.user.id, garment_id=garment.id, photo_id=photo_id
    )
    return Response(status_code=204)


@router.delete("/{garment_id}", status_code=204)
def remove(
    garment_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    """软删除衣物，并清理它的正式照片（先入删除队列，提交后再删文件）。

    历史引用（计划/穿着事件）不受影响；照片文件不会成为永久孤儿。
    """
    result = delete_garment_with_photos(
        conn,
        _storage_for(request),
        user_id=current.user.id,
        garment_id=garment_id,
    )
    if result is None:
        raise _not_found()
    return Response(status_code=204)
