"""实际穿着与统计 API（第三轮；MVD §6 R7/R8）。

    POST   /api/wears        确认实际穿着（幂等 by idempotency_key）
    DELETE /api/wears/{id}   撤销一条实际穿着（幂等）
    GET    /api/wears?date=  某日的实际穿着
    GET    /api/wears/summary?sort=  衣物统计（穿着天数 / CPW / 最后穿着）

与 `/api/plans` 的边界：**只有这里**会创建实际穿着事件、更新衣物状态与
穿着次数。撤销按 Core 的 R4 协议恢复衣物状态。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi import Response

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_DAILY_LIMIT,
    ERROR_NOT_FOUND,
    ERROR_VALIDATION,
    ApiError,
)
from app.db.stats import garment_stats
from app.db.wears import (
    DailyLimitReached,
    UnknownGarment,
    confirm_wear,
    get_event,
    is_uuid,
    list_events,
    revoke_event,
)

router = APIRouter(prefix="/api/wears", tags=["wears"])


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _public_event(event) -> dict[str, Any]:
    return {
        "id": event.id,
        "date": event.beijing_date.isoformat(),
        "status": event.status,
        "idempotency_key": event.idempotency_key,
        "items": [
            {"garment_id": item.garment_id} for item in event.items
        ],
    }


def _parse_day(value: Any, *, required: bool) -> date | None:
    if value is None:
        if required:
            raise ApiError(ERROR_VALIDATION, "缺少 date（YYYY-MM-DD）")
        return None
    if not isinstance(value, str):
        raise ApiError(ERROR_VALIDATION, "date 必须是 YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError(ERROR_VALIDATION, "date 必须是 YYYY-MM-DD") from None


@router.post("", status_code=201)
async def confirm(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    day = _parse_day(payload.get("date"), required=True)
    garment_ids = payload.get("garment_ids")
    activity_tag = payload.get("activity_tag")
    key = payload.get("idempotency_key")
    if (
        not isinstance(garment_ids, list)
        or not garment_ids
        or not all(isinstance(x, str) for x in garment_ids)
    ):
        raise ApiError(ERROR_VALIDATION, "garment_ids 必须是非空字符串数组")
    if not isinstance(key, str) or not key.strip():
        raise ApiError(ERROR_VALIDATION, "缺少 idempotency_key")

    try:
        result = confirm_wear(
            conn,
            user_id=current.user.id,
            day=day,
            activity_tag=activity_tag if isinstance(activity_tag, str) else None,
            garment_ids=garment_ids,
            idempotency_key=key.strip(),
        )
    except DailyLimitReached:
        raise ApiError(
            ERROR_DAILY_LIMIT, "当天已确认 3 套穿搭，无法再确认"
        ) from None
    except UnknownGarment:
        raise ApiError(
            ERROR_VALIDATION, "穿着记录包含不存在或不属于当前用户的衣物"
        ) from None
    # 幂等命中返回 200（契约：重复请求返回同一事件）。
    from fastapi.responses import JSONResponse

    status = 200 if result.already_existed else 201
    return JSONResponse(
        status_code=status, content={"wear_event": _public_event(result.event)}
    )


@router.delete("/{event_id}")
def revoke(
    event_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    event = revoke_event(conn, user_id=current.user.id, event_id=event_id)
    if event is None:
        raise ApiError(ERROR_NOT_FOUND, "穿着记录不存在")
    return {"wear_event": _public_event(event)}


@router.get("")
def list_by_day(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    day = _parse_day(request.query_params.get("date"), required=False)
    events = list_events(conn, user_id=current.user.id)
    if day is not None:
        events = [
            event
            for event in events
            if event.beijing_date == day and event.status == "confirmed"
        ]
    return {"wear_events": [_public_event(event) for event in events]}


@router.get("/summary")
def summary(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    sort = (request.query_params.get("sort") or "").strip()
    stats = garment_stats(conn, user_id=current.user.id)

    def _order(item):
        cpw = item.cpw.value
        return (
            cpw is None,
            cpw if cpw is not None else 0,
            item.garment.name,
        )

    if sort == "cpw":
        stats.sort(key=_order)
    elif sort == "wear":
        stats.sort(key=lambda item: (-item.wear_days, item.garment.name))

    total_cents = sum(
        item.garment.price_cents
        for item in stats
        if item.garment.price_cents is not None
    )

    return {
        "items": [
            {
                "garment_id": item.garment.id,
                "name": item.garment.name,
                "category": str(item.garment.category),
                "price_cents": item.garment.price_cents,
                "wear_days": item.wear_days,
                "last_worn": (
                    item.last_worn.isoformat() if item.last_worn is not None else None
                ),
                "cpw_status": item.cpw.status,
                "cpw": item.cpw.as_display(),
                "cpw_reason": item.cpw.reason,
            }
            for item in stats
        ],
        "total_price_cents": total_cents,
    }


__all__ = ["router"]
