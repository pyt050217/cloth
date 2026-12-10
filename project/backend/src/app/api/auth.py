"""认证路由：注册、登录、登出、当前用户、CSRF 令牌（T3.2）。

会话轮换：注册与登录都会先删掉浏览器带来的旧会话再发新令牌。
登出同时删库内会话与浏览器 Cookie（双失效）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from app.api import security
from app.api.deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    SESSION_TTL_DAYS,
    CurrentUser,
    clear_session_cookie,
    cookie_secure,
    current_user,
    get_db,
    new_csrf_token,
    set_csrf_cookie,
    set_session_cookie,
    verify_csrf,
)
from app.api.errors import (
    ERROR_UNAUTHORIZED,
    ERROR_USERNAME_TAKEN,
    ERROR_VALIDATION,
    ApiError,
)
from app.db.users import User, UsernameTaken, create_user, find_by_username
from app.db.sessions import create_session, delete_session

router = APIRouter(prefix="/api/auth", tags=["auth"])

USERNAME_MIN = 3
USERNAME_MAX = 64
PASSWORD_MIN = 8
PASSWORD_MAX = 256


def _public_user(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _validate_credentials(payload: dict) -> tuple[str, str]:
    username = payload.get("username")
    password = payload.get("password")
    missing: list[str] = []

    if not isinstance(username, str) or not username.strip():
        missing.append("username")
    elif not (USERNAME_MIN <= len(username.strip()) <= USERNAME_MAX):
        missing.append("username")
    elif any(ch.isspace() for ch in username.strip()):
        missing.append("username")

    if not isinstance(password, str) or not password:
        missing.append("password")
    elif not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        missing.append("password")

    if missing:
        raise ApiError(
            ERROR_VALIDATION,
            "用户名或密码不符合要求",
            details={"missing": missing},
        )
    return username.strip(), password


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - 非 JSON 一律按校验错误处理
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象", status=400) from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象", status=400)
    return body


def _rotate_session(
    conn: psycopg.Connection,
    response: Response,
    *,
    old_token: str | None,
    user: User,
) -> None:
    """登录/注册成功后：删除旧会话，签发新令牌。"""
    if old_token:
        delete_session(conn, security.hash_session_token(old_token))
    token = security.new_session_token()
    create_session(
        conn,
        user_id=user.id,
        token_hash=security.hash_session_token(token),
        expires_at=_expiry(),
    )
    conn.commit()
    set_session_cookie(response, token, secure=cookie_secure())


def _expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)


@router.get("/csrf")
def issue_csrf(request: Request) -> Response:
    """下发/刷新 CSRF 令牌；前端读出后放进 `X-CSRF-Token`。"""
    token = request.cookies.get(CSRF_COOKIE) or new_csrf_token()
    response = Response(status_code=204)
    set_csrf_cookie(response, token, secure=cookie_secure())
    return response


@router.post("/register", status_code=201)
async def register(
    request: Request,
    response: Response,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, object]:
    verify_csrf(request)
    username, password = _validate_credentials(await _json_body(request))
    password_hash, salt, iterations = security.hash_password(password)
    try:
        user = create_user(
            conn,
            username=username,
            password_hash=password_hash,
            salt=salt,
            iterations=iterations,
        )
    except UsernameTaken:
        raise ApiError(
            ERROR_USERNAME_TAKEN, "用户名已被占用", details={"field": "username"}
        ) from None

    _rotate_session(
        conn, response, old_token=request.cookies.get(SESSION_COOKIE), user=user
    )
    return {"user": _public_user(user)}


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    conn: psycopg.Connection = Depends(get_db),
) -> dict[str, object]:
    verify_csrf(request)
    username, password = _validate_credentials(await _json_body(request))
    user = find_by_username(conn, username)
    record = (
        security.PasswordRecord(
            password_hash=user.password_hash,
            salt=user.salt,
            iterations=user.iterations,
        )
        if user is not None
        else _dummy_record()
    )
    # 用户不存在时也跑一次 PBKDF2，避免用响应时间区分「用户名不存在」。
    password_ok = security.verify_password(password, record) and user is not None
    if not password_ok:
        raise ApiError(ERROR_UNAUTHORIZED, "用户名或密码错误")

    _rotate_session(
        conn, response, old_token=request.cookies.get(SESSION_COOKIE), user=user
    )
    return {"user": _public_user(user)}


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    verify_csrf(request)
    delete_session(conn, current.token_hash)
    conn.commit()
    response = Response(status_code=204)
    clear_session_cookie(response, secure=cookie_secure())
    return response


@router.get("/me")
def me(current: CurrentUser = Depends(current_user)) -> dict[str, object]:
    return {"user": _public_user(current.user)}


@router.patch("/me")
def patch_me(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, object]:
    """本轮不提供资料修改；忽略请求体里的任何 `user_id`，原样回当前用户。"""
    verify_csrf(request)
    return {"user": _public_user(current.user)}


_DUMMY_RECORD: security.PasswordRecord | None = None


def _dummy_record() -> security.PasswordRecord:
    """固定的假记录；用于让「用户不存在」也付出同样的哈希代价。"""
    global _DUMMY_RECORD
    if _DUMMY_RECORD is None:
        password_hash, salt, iterations = security.hash_password(
            "dummy-password-for-timing", salt=b"\x2a" * security.SALT_BYTES
        )
        _DUMMY_RECORD = security.PasswordRecord(
            password_hash=password_hash, salt=salt, iterations=iterations
        )
    return _DUMMY_RECORD
