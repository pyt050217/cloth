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
from app.api.errors import ERROR_NOT_FOUND, ERROR_VALIDATION, ApiError
from app.core.garments import REQUIRED_FIELDS, validate_garment
from app.core.models import Garment
from app.db.garments import (
    UnknownLocation,
    create_garment,
    delete_garment,
    get_garment,
    list_garments,
    update_garment,
)

router = APIRouter(prefix="/api/garments", tags=["garments"])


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
    payload = _validated(await _json_body(request), partial=False)
    try:
        garment = create_garment(
            conn,
            user_id=current.user.id,
            name=str(payload["name"]).strip(),
            category=payload["category"],
            location_id=payload["location_id"],
            wash_status=payload["wash_status"],
            color=payload.get("color"),
            style_tags=payload.get("style_tags"),
            warmth_level=payload.get("warmth_level"),
            price_cents=payload.get("price_cents"),
        )
    except UnknownLocation:
        # 创建请求里的无效地点属于请求内容的问题，不是"资源没找到"。
        raise ApiError(
            ERROR_VALIDATION,
            "地点不存在或不属于当前用户",
            details={"invalid": {"location_id": "地点不存在或不属于当前用户"}},
        ) from None
    return {"garment": _public_garment(garment)}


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
    payload = _validated(await _json_body(request), partial=True)
    changes = dict(payload)
    if "name" in changes:
        changes["name"] = str(changes["name"]).strip()
    try:
        garment = update_garment(
            conn,
            user_id=current.user.id,
            garment_id=garment_id,
            changes=changes,
        )
    except UnknownLocation:
        raise ApiError(
            ERROR_VALIDATION,
            "地点不存在或不属于当前用户",
            details={"invalid": {"location_id": "地点不存在或不属于当前用户"}},
        ) from None
    if garment is None:
        raise _not_found()
    return {"garment": _public_garment(garment)}


@router.delete("/{garment_id}", status_code=204)
def remove(
    garment_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    if not delete_garment(
        conn, user_id=current.user.id, garment_id=garment_id
    ):
        raise _not_found()
    return Response(status_code=204)
