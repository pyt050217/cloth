"""请求中间件：CSRF 前置校验、统一 JSON 错误与异常日志。

CSRF 放在中间件而不是依赖里，是为了在**认证之前**拒绝跨站写请求：
否则跨站请求能靠 401/403 的差异探测用户是否已登录。

异常日志只记录请求 ID、方法、路径、状态码与堆栈；**不记录**查询串、
Cookie、Authorization、请求体或任何密钥——部署平台的日志是集中可读的。
"""

from __future__ import annotations

import hmac
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.api.deps import CSRF_COOKIE, CSRF_HEADER, UNSAFE_METHODS
from app.api.errors import ERROR_CSRF, error_body
from app.logging_setup import get_logger

CSRF_FAILED_BODY = error_body(ERROR_CSRF, "CSRF 校验失败，请刷新页面后重试")

_log = get_logger()

REQUEST_ID_HEADER = "X-Request-Id"
#: 请求头里的 ID 只接受受限字符，避免被写进日志时注入换行。
_REQUEST_ID_SAFE = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
)


def _request_id(request: Request) -> str:
    candidate = (request.headers.get(REQUEST_ID_HEADER) or "").strip()
    if candidate and len(candidate) <= 64 and set(candidate) <= _REQUEST_ID_SAFE:
        return candidate
    return uuid.uuid4().hex


WORKER_BRIDGE_PREFIX = "/api/internal/worker/"
WORKER_TOKEN_HEADER = "X-Worker-Token"


def _worker_token_ok(request: Request) -> bool:
    """内部 Worker 桥接：只认环境变量配置的服务令牌（恒定时间比较）。"""
    import hmac as _hmac

    from app.settings import load_worker_bridge_token

    expected = load_worker_bridge_token()
    supplied = request.headers.get(WORKER_TOKEN_HEADER) or ""
    if not expected or not supplied:
        return False
    return _hmac.compare_digest(supplied, expected)


class CsrfMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method in UNSAFE_METHODS and not _csrf_ok(request):
            # 独立 Worker 的内部桥接接口不使用浏览器 Cookie，改用服务令牌认证；
            # 仅当路径前缀匹配且令牌正确时放行，否则仍按 CSRF 失败拒绝。
            if not (
                request.url.path.startswith(WORKER_BRIDGE_PREFIX)
                and _worker_token_ok(request)
            ):
                return JSONResponse(status_code=403, content=CSRF_FAILED_BODY)
        return await call_next(request)


class RequestLogMiddleware(BaseHTTPMiddleware):
    """给每个响应带上请求 ID；未处理异常落一条脱敏日志后照常抛出。

    不放宽任何 HTTP 行为：非 5xx 不记录，异常仍交给框架处理。
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = _request_id(request)
        request.state.request_id = request_id
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = (time.monotonic() - started) * 1000
            _log.exception(
                "request failed id=%s method=%s path=%s elapsed_ms=%.1f",
                request_id,
                request.method,
                request.url.path,
                elapsed_ms,
            )
            raise
        response.headers[REQUEST_ID_HEADER] = request_id
        if response.status_code >= 500:
            elapsed_ms = (time.monotonic() - started) * 1000
            _log.error(
                "request error id=%s method=%s path=%s status=%s elapsed_ms=%.1f",
                request_id,
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
        return response


def _csrf_ok(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header:
        return False
    return hmac.compare_digest(cookie, header)
