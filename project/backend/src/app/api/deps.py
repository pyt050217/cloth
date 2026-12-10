"""请求依赖：数据库连接、当前用户、Cookie 与 CSRF（MVD R6 / T3.2）。

身份只来自服务端会话：
1. 从 Cookie 取会话令牌 → 只拿它的 SHA-256 去查 `sessions`。
2. 会话不存在或已过期 → 401，并顺手删掉过期行。
3. 客户端传来的任何 user_id 都不参与身份判定。
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator

import psycopg
from fastapi import Depends, Request, Response

from app.api import security
from app.api.errors import ERROR_CSRF, ERROR_UNAUTHORIZED, ApiError
from app.db.connect import connect
from app.db.sessions import delete_session, find_by_token_hash
from app.db.users import User, find_by_id
from app.settings import load_cookie_secure, load_database_url

SESSION_COOKIE = "session_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
CSRF_BYTES = 32

SESSION_TTL_DAYS = 7
COOKIE_PATH = "/"
#: SameSite=Lax：跨站 POST 不携带会话 Cookie，且写操作另需 CSRF 头。
COOKIE_SAMESITE = "lax"

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def get_db(request: Request) -> Iterator[psycopg.Connection]:
    """每个请求一个连接；路由成功返回即提交。"""
    dsn = getattr(request.app.state, "dsn", None) or load_database_url()
    with connect(dsn) as conn:
        yield conn
        conn.commit()


def cookie_secure() -> bool:
    return load_cookie_secure()


def set_session_cookie(response: Response, token: str, *, secure: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        httponly=True,
        samesite=COOKIE_SAMESITE,
        secure=secure,
        path=COOKIE_PATH,
    )


def clear_session_cookie(response: Response, *, secure: bool) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite=COOKIE_SAMESITE,
        secure=secure,
    )


def set_csrf_cookie(response: Response, token: str, *, secure: bool) -> None:
    """CSRF Cookie 故意不是 HttpOnly：前端必须读出它并放进请求头。"""
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        httponly=False,
        samesite=COOKIE_SAMESITE,
        secure=secure,
        path=COOKIE_PATH,
    )


def new_csrf_token() -> str:
    return secrets.token_urlsafe(CSRF_BYTES)


def verify_csrf(request: Request) -> None:
    """双提交 Cookie：Cookie 与请求头必须同时存在且恒定时间相等。"""
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise ApiError(
            ERROR_CSRF, "CSRF 校验失败，请刷新页面后重试", status=403
        )


def _expired(session_expires_at: datetime) -> bool:
    now = datetime.now(timezone.utc)
    expires = session_expires_at
    if expires.tzinfo is None:  # 防御：驱动若返回 naive 时间，按 UTC 解释
        expires = expires.replace(tzinfo=timezone.utc)
    return expires <= now


@dataclass(frozen=True)
class CurrentUser:
    user: User
    token_hash: bytes


def current_user(
    request: Request, conn: psycopg.Connection = Depends(get_db)
) -> CurrentUser:
    """从会话解析用户；不接受任何客户端身份参数。"""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(ERROR_UNAUTHORIZED, "请先登录")

    token_hash = security.hash_session_token(token)
    session = find_by_token_hash(conn, token_hash)
    if session is None:
        raise ApiError(ERROR_UNAUTHORIZED, "会话无效，请重新登录")

    if _expired(session.expires_at):
        delete_session(conn, token_hash)
        conn.commit()
        raise ApiError(ERROR_UNAUTHORIZED, "会话已过期，请重新登录")

    user = find_by_id(conn, session.user_id)
    if user is None:  # 用户被删除时会话应已级联，这里只作防御
        delete_session(conn, token_hash)
        conn.commit()
        raise ApiError(ERROR_UNAUTHORIZED, "会话无效，请重新登录")

    return CurrentUser(user=user, token_hash=token_hash)
