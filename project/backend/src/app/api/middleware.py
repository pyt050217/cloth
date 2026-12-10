"""请求中间件：CSRF 前置校验与统一 JSON 错误。

CSRF 放在中间件而不是依赖里，是为了在**认证之前**拒绝跨站写请求：
否则跨站请求能靠 401/403 的差异探测用户是否已登录。
"""

from __future__ import annotations

import hmac

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.api.deps import CSRF_COOKIE, CSRF_HEADER, UNSAFE_METHODS
from app.api.errors import ERROR_CSRF, error_body

CSRF_FAILED_BODY = error_body(ERROR_CSRF, "CSRF 校验失败，请刷新页面后重试")


class CsrfMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method in UNSAFE_METHODS and not _csrf_ok(request):
            return JSONResponse(status_code=403, content=CSRF_FAILED_BODY)
        return await call_next(request)


def _csrf_ok(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header:
        return False
    return hmac.compare_digest(cookie, header)
