"""地点 API（T5.1）：`/api/locations`。

只实现计划 §5「接口契约（先冻结）」里列出的三条：

| 方法 | 路径 | 成功 | 失败 |
|---|---|---|---|
| GET  | `/api/locations`            | 200 `{locations}` | 401 |
| POST | `/api/locations`            | 201 `{location}`  | 400 |
| PUT  | `/api/locations/{id}/current` | 200 `{location}` | 404 |

契约里**没有**地点详情、改名、删除，这里也不加（AGENTS.md：不在 brief /
契约里的功能先问，不擅自增加）。天气路由 `GET /{id}/weather` 已由
`api/weather.py` 注册在同一前缀下，不重复实现。

约定：
- 身份只来自服务端会话；请求体里的 `user_id` / `is_current` 是未知字段，
  直接 400（与 `api/garments.py` 一致）。
- 别人的地点与不存在的地点一律 404，不泄露存在性。
- 新建地点遵循 MVD D16：用户**首个**地点自动成为当前地点，之后新建不夺走
  current；主动切换仍只由 `PUT /{id}/current` 完成。`db.locations` 用
  事务级 advisory lock 串行化同一用户的 current 变更。
- CSRF 由 `CsrfMiddleware` 统一拦截（POST/PUT 都在 `UNSAFE_METHODS` 里）。
"""
from __future__ import annotations

from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import ERROR_NOT_FOUND, ERROR_VALIDATION, ApiError
from app.core.locations import (
    clean_city,
    clean_coordinate,
    clean_name,
    validate_location,
)
from app.core.models import Location
from app.db.locations import (
    create_location,
    list_locations,
    set_current_location,
)

router = APIRouter(prefix="/api/locations", tags=["locations"])


def _public_location(location: Location) -> dict[str, Any]:
    return {
        "id": location.id,
        "user_id": location.user_id,
        "name": location.name,
        "city": location.city,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "is_current": location.is_current,
    }


def _not_found() -> ApiError:
    return ApiError(ERROR_NOT_FOUND, "地点不存在")


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - 非 JSON 一律按校验错误处理
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


@router.get("")
def list_all(
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """当前用户的全部地点（已软删除的除外），当前地点排在前面。"""
    locations = list_locations(conn, user_id=current.user.id)
    return {"locations": [_public_location(item) for item in locations]}


@router.post("", status_code=201)
async def create(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    result = validate_location(payload)
    if not result.is_valid:
        details: dict[str, Any] = {}
        if result.missing:
            details["missing"] = list(result.missing)
        if result.invalid:
            details["invalid"] = dict(result.invalid)
        if result.unknown:
            details["unknown"] = list(result.unknown)
        raise ApiError(ERROR_VALIDATION, "地点字段不符合要求", details=details)

    location = create_location(
        conn,
        user_id=current.user.id,
        name=clean_name(payload["name"]),
        city=clean_city(payload.get("city")),
        latitude=clean_coordinate(payload.get("latitude")),
        longitude=clean_coordinate(payload.get("longitude")),
    )

    return {"location": _public_location(location)}


@router.put("/{location_id}/current")
def set_current(
    location_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """切换当前地点；互斥由 `db.locations` 保证（应用层清旧 + DB 部分唯一索引）。"""
    location = set_current_location(
        conn, user_id=current.user.id, location_id=location_id
    )
    if location is None:
        # 别人的、不存在的、已删除的、格式不对的，一律同一 404。
        raise _not_found()
    return {"location": _public_location(location)}


__all__ = ["router"]
