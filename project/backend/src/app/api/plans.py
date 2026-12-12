"""每日穿搭计划 API（第三轮 Daily Outfit）。

    GET    /api/plans?date=YYYY-MM-DD   当日全部计划（最多 3 套）
    POST   /api/plans                   新建一套计划
    PUT    /api/plans/{id}              编辑/替换计划单品
    DELETE /api/plans/{id}              删除一套计划

计划 ≠ 实际穿着：本路由**从不**写 `wear_events`、不改衣物洗涤状态、
不产生穿着次数。确认实际穿着在 `/api/wears`。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_DAILY_LIMIT,
    ERROR_NOT_FOUND,
    ERROR_VALIDATION,
    ApiError,
)
from app.core.models import Category
from app.db.plans import (
    DAILY_PLAN_LIMIT,
    Plan,
    PlanLimitReached,
    UnknownLocation,
    UnknownPlanItem,
    create_plan,
    delete_plan,
    list_plans,
    replace_plan_items,
)

router = APIRouter(prefix="/api/plans", tags=["plans"])


def _public(plan: Plan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "date": plan.plan_date.isoformat(),
        "slot": plan.plan_slot,
        "activity_tag": plan.activity_tag,
        "reason": plan.reason,
        "location_id": plan.location_id,
        "items": [
            {"garment_id": item.garment_id, "category": str(item.category)}
            for item in plan.items
        ],
    }


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _parse_day(value: Any) -> date:
    if not isinstance(value, str):
        raise ApiError(ERROR_VALIDATION, "date 必须是 YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError(ERROR_VALIDATION, "date 必须是 YYYY-MM-DD") from None


def _garment_ids(payload: dict[str, Any], *, required: bool) -> list[str] | None:
    raw = payload.get("garment_ids")
    if raw is None:
        if required:
            raise ApiError(
                ERROR_VALIDATION, "缺少 garment_ids", details={"missing": ["garment_ids"]}
            )
        return None
    if not isinstance(raw, list) or not raw or not all(isinstance(x, str) for x in raw):
        raise ApiError(ERROR_VALIDATION, "garment_ids 必须是非空字符串数组")
    return raw


@router.get("")
def list_for_day(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    day = _parse_day(request.query_params.get("date"))
    plans = list_plans(conn, user_id=current.user.id, day=day)
    return {"date": day.isoformat(), "plans": [_public(plan) for plan in plans]}


@router.post("", status_code=201)
async def create(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    day = _parse_day(payload.get("date"))
    location_id = payload.get("location_id")
    activity_tag = payload.get("activity_tag")
    garment_ids = _garment_ids(payload, required=True)
    reason = payload.get("reason")
    if not isinstance(location_id, str) or not location_id.strip():
        raise ApiError(ERROR_VALIDATION, "缺少 location_id")
    if not isinstance(activity_tag, str) or not activity_tag.strip():
        raise ApiError(ERROR_VALIDATION, "缺少 activity_tag")

    try:
        plan = create_plan(
            conn,
            user_id=current.user.id,
            day=day,
            location_id=location_id.strip(),
            activity_tag=activity_tag.strip(),
            garment_ids=garment_ids or [],
            reason=reason if isinstance(reason, str) else None,
        )
    except PlanLimitReached:
        raise ApiError(
            ERROR_DAILY_LIMIT,
            f"当天已保存 {DAILY_PLAN_LIMIT} 套穿搭计划",
        ) from None
    except UnknownLocation:
        raise ApiError(ERROR_VALIDATION, "地点不存在或不属于当前用户") from None
    except UnknownPlanItem:
        raise ApiError(
            ERROR_VALIDATION, "穿搭包含不存在或不属于当前用户的衣物"
        ) from None
    return {"plan": _public(plan)}


@router.put("/{plan_id}")
async def update(
    plan_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    garment_ids = _garment_ids(payload, required=True)
    activity_tag = payload.get("activity_tag")
    reason = payload.get("reason")
    try:
        plan = replace_plan_items(
            conn,
            user_id=current.user.id,
            plan_id=plan_id,
            garment_ids=garment_ids or [],
            reason=reason if isinstance(reason, str) else None,
            activity_tag=activity_tag
            if isinstance(activity_tag, str) and activity_tag.strip()
            else None,
        )
    except UnknownPlanItem:
        raise ApiError(
            ERROR_VALIDATION, "穿搭包含不存在或不属于当前用户的衣物"
        ) from None
    if plan is None:
        raise ApiError(ERROR_NOT_FOUND, "计划不存在")
    return {"plan": _public(plan)}


@router.delete("/{plan_id}", status_code=204)
def remove(
    plan_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
):
    from fastapi import Response

    if not delete_plan(conn, user_id=current.user.id, plan_id=plan_id):
        raise ApiError(ERROR_NOT_FOUND, "计划不存在")
    return Response(status_code=204)


__all__ = ["router"]
