"""统一错误响应与稳定错误码（MVD §5 契约、计划 §5）。

响应体固定：`{"error": "<稳定代码>", "message": "<可读中文>", "details"?: {...}}`
错误码集合固定；新增代码必须先更新契约。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

ERROR_VALIDATION = "validation_error"
ERROR_UNAUTHORIZED = "unauthorized"
ERROR_NOT_FOUND = "not_found"
ERROR_DAILY_LIMIT = "daily_limit_reached"
ERROR_MODEL_UNAVAILABLE = "model_unavailable"
ERROR_MODEL_OUTPUT_INVALID = "model_output_invalid"
ERROR_WEATHER_UNAVAILABLE = "weather_unavailable"
ERROR_USERNAME_TAKEN = "username_taken"
ERROR_CSRF = "csrf_failed"
#: 单次上传合计超 20 MB（MVD 1.6 P3 已批准）。
ERROR_PAYLOAD_TOO_LARGE = "payload_too_large"
#: 新建衣物无照片，或删除后剩 0 张（MVD 1.6 P3 已批准）。
ERROR_PHOTO_REQUIRED = "photo_required"
#: 模型接口被按访客限流（部署准备：成本保护）。
ERROR_RATE_LIMITED = "rate_limited"
#: 个人形象：当前没有已确认的 avatar_version（不能试穿/读取当前形象）。
ERROR_AVATAR_NOT_CONFIRMED = "avatar_not_confirmed"
#: 个人形象：请求绑定的 avatar_version 已不是当前已确认版本（旧缓存/旧页面）。
ERROR_AVATAR_VERSION_STALE = "avatar_version_stale"
#: 个人形象：请求试图使用上一次试穿结果作为人物参考（禁止链式换装）。
ERROR_CHAINED_PERSON_INPUT = "rejected_chained_person_input"
#: 个人形象：版本状态不允许该操作（例如未拟合完成就确认）。
ERROR_AVATAR_STATE_CONFLICT = "avatar_state_conflict"
#: 个人形象：目标尺寸超出支持范围（明确拒绝，不静默裁剪）。
ERROR_AVATAR_OUT_OF_RANGE = "avatar_out_of_range"
#: 个人形象：同一版本已有进行中的拟合任务。
ERROR_AVATAR_FIT_IN_PROGRESS = "avatar_fit_in_progress"

#: 契约内的固定集合。
ERROR_CODES = frozenset(
    {
        ERROR_VALIDATION,
        ERROR_UNAUTHORIZED,
        ERROR_NOT_FOUND,
        ERROR_DAILY_LIMIT,
        ERROR_MODEL_UNAVAILABLE,
        ERROR_MODEL_OUTPUT_INVALID,
        ERROR_WEATHER_UNAVAILABLE,
        ERROR_USERNAME_TAKEN,
        ERROR_CSRF,
        ERROR_PAYLOAD_TOO_LARGE,
        ERROR_PHOTO_REQUIRED,
        ERROR_RATE_LIMITED,
        ERROR_AVATAR_NOT_CONFIRMED,
        ERROR_AVATAR_VERSION_STALE,
        ERROR_CHAINED_PERSON_INPUT,
        ERROR_AVATAR_STATE_CONFLICT,
        ERROR_AVATAR_OUT_OF_RANGE,
        ERROR_AVATAR_FIT_IN_PROGRESS,
    }
)

STATUS_BY_CODE = {
    ERROR_VALIDATION: 400,
    ERROR_UNAUTHORIZED: 401,
    ERROR_CSRF: 403,
    ERROR_NOT_FOUND: 404,
    ERROR_USERNAME_TAKEN: 409,
    ERROR_DAILY_LIMIT: 409,
    ERROR_MODEL_OUTPUT_INVALID: 502,
    ERROR_MODEL_UNAVAILABLE: 503,
    ERROR_WEATHER_UNAVAILABLE: 503,
    ERROR_PAYLOAD_TOO_LARGE: 413,
    ERROR_PHOTO_REQUIRED: 422,
    ERROR_RATE_LIMITED: 429,
    ERROR_AVATAR_NOT_CONFIRMED: 409,
    ERROR_AVATAR_VERSION_STALE: 409,
    ERROR_CHAINED_PERSON_INPUT: 400,
    ERROR_AVATAR_STATE_CONFLICT: 409,
    ERROR_AVATAR_OUT_OF_RANGE: 422,
    ERROR_AVATAR_FIT_IN_PROGRESS: 409,
}


class ApiError(Exception):
    """路由内抛出的业务错误；由处理器转成统一错误体。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"未登记的错误码：{code}")
        self.code = code
        self.message = message
        self.status = STATUS_BY_CODE.get(code, 400) if status is None else status
        self.details = details
        super().__init__(message)


def error_body(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"error": code, "message": message}
    if details:
        body["details"] = details
    return body


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content=error_body(exc.code, exc.message, exc.details),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, api_error_handler)
