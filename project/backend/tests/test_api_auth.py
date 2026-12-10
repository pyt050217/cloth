"""T3.2 / T2.2 认证接口（真实 PostgreSQL 测试库）。

覆盖项目负责人要求的全部用例：
注册成功、重复用户名（含大小写）、密码错误、登录成功、未登录访问、
会话过期、登出后再访问、库里只存令牌哈希、A 不能访问 B 的数据、
客户端伪造 user_id、Cookie 安全属性、CSRF 防护。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app.api import security
from app.api.errors import ERROR_UNAUTHORIZED, ERROR_VALIDATION
from app.db.connect import connect


def _register(api, csrf, username="alice", password="correct-horse-9"):
    return api.post(
        "/api/auth/register",
        json={"username": username, "password": password},
        headers=csrf,
    )


def _login(api, csrf, username="alice", password="correct-horse-9"):
    return api.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers=csrf,
    )


def _set_cookie_headers(resp) -> list[str]:
    raw = resp.headers.get_list("set-cookie")
    assert raw, "响应没有下发任何 Set-Cookie"
    return raw


def _cookie(resp, name: str) -> str:
    for header in _set_cookie_headers(resp):
        if header.split("=", 1)[0].strip() == name:
            return header
    raise AssertionError(f"没有 {name} Cookie：{_set_cookie_headers(resp)}")


# ---- 注册 ----


def test_register_creates_the_user_and_signs_in(api, csrf):
    resp = _register(api, csrf)

    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["username"] == "alice"
    assert "password" not in resp.text
    assert "session_token" in {h.split("=", 1)[0].strip() for h in _set_cookie_headers(resp)}


def test_register_rejects_duplicate_username(api, csrf):
    _register(api, csrf)

    resp = _register(api, csrf)

    assert resp.status_code == 409
    assert resp.json()["error"] == "username_taken"


def test_register_rejects_duplicate_username_with_different_case(api, csrf):
    _register(api, csrf, username="Alice")

    resp = _register(api, csrf, username="aLiCe")

    assert resp.status_code == 409
    assert _login(api, csrf, username="alice").status_code == 200


def test_register_validates_username_and_password(api, csrf):
    short = _register(api, csrf, username="ab", password="long-enough-1")
    blank = _register(api, csrf, username="   ", password="long-enough-1")
    weak_pw = _register(api, csrf, username="carol", password="short")

    for resp in (short, blank, weak_pw):
        assert resp.status_code == 400
        assert resp.json()["error"] == ERROR_VALIDATION
    assert "missing" in weak_pw.json()["details"]


def test_register_stores_hash_not_password(api, csrf):
    _register(api, csrf, password="plaintext-should-not-appear")

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select password_hash, salt, iterations from users")
        password_hash, salt, iterations = cur.fetchone()

    assert iterations == security.PBKDF2_ITERATIONS
    assert len(salt) == security.SALT_BYTES
    assert password_hash != b"plaintext-should-not-appear"
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select to_json(users)::text from users")
        assert "plaintext-should-not-appear" not in cur.fetchone()[0]


# ---- 登录 ----


def test_login_success_issues_a_session_cookie(api, csrf):
    _register(api, csrf)
    api.cookies.delete("session_token")

    resp = _login(api, csrf)

    assert resp.status_code == 200
    assert resp.json()["user"]["username"] == "alice"
    assert "session_token=" in _cookie(resp, "session_token")


def test_login_accepts_a_differently_cased_username(api, csrf):
    _register(api, csrf, username="Alice")

    assert _login(api, csrf, username="aLiCe").status_code == 200


# ---- 多设备：同一用户可有多个独立会话 ----


def _device(app, username, password="correct-horse-9"):
    """一台「设备」= 一个独立 Cookie 罐。返回 (client, session_token)。"""
    from fastapi.testclient import TestClient

    client = TestClient(app)
    client.__enter__()
    csrf_token = client.get("/api/auth/csrf").cookies.get("csrf_token")
    resp = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert resp.status_code == 200, resp.text
    return client, client.cookies.get("session_token")


def test_same_user_can_hold_two_independent_sessions(api, csrf):
    _register(api, csrf)
    phone, phone_token = _device(api.app, "alice")
    laptop, laptop_token = _device(api.app, "alice")

    assert phone_token != laptop_token
    assert phone.get("/api/auth/me").status_code == 200
    assert laptop.get("/api/auth/me").status_code == 200


def test_logging_in_on_a_second_device_keeps_the_first_session(api, csrf):
    _register(api, csrf)
    phone, phone_token = _device(api.app, "alice")

    _, laptop_token = _device(api.app, "alice")

    # 只轮换当前浏览器，另一台设备的会话必须仍然有效。
    assert api.get("/api/auth/me", headers=_with_token(phone_token)).status_code == 200
    assert api.get("/api/auth/me", headers=_with_token(laptop_token)).status_code == 200
    assert phone.get("/api/auth/me").status_code == 200


def test_logging_out_one_device_keeps_the_other_session(api, csrf):
    _register(api, csrf)
    phone, phone_token = _device(api.app, "alice")
    laptop, laptop_token = _device(api.app, "alice")

    resp = phone.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": phone.cookies.get("csrf_token")},
    )

    assert resp.status_code == 204
    assert phone.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 200
    assert api.get("/api/auth/me", headers=_with_token(laptop_token)).status_code == 200
    assert _find_session(api, phone_token, include_expired=True) is None
    assert _find_session(api, laptop_token) is not None


def test_relogin_on_the_same_device_rotates_only_that_token(api, csrf):
    _register(api, csrf)
    first = api.cookies.get("session_token")

    _login(api, csrf)
    second = api.cookies.get("session_token")

    assert first != second
    assert _find_session(api, first, include_expired=True) is None
    assert _find_session(api, second) is not None
    assert _session_count(api) == 1


def test_login_with_wrong_password_is_401_and_does_not_say_which_part_failed(api, csrf):
    _register(api, csrf)

    wrong = _login(api, csrf, password="not-the-password")
    unknown = _login(api, csrf, username="nobody")

    assert wrong.status_code == 401
    assert unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"] == ERROR_UNAUTHORIZED


def test_failed_login_does_not_create_a_session(api, csrf):
    _register(api, csrf)
    before = _session_count(api)

    _login(api, csrf, password="nope")

    assert _session_count(api) == before


def test_login_rotates_the_session(api, csrf):
    _register(api, csrf)
    first = api.cookies.get("session_token")

    _login(api, csrf)
    second = api.cookies.get("session_token")

    assert second and second != first
    assert _find_session(api, first) is None


# ---- 当前用户 / 未登录 ----


def test_me_returns_the_session_user(api, csrf):
    _register(api, csrf)

    resp = api.get("/api/auth/me")

    assert resp.status_code == 200
    assert resp.json()["user"]["username"] == "alice"


def test_me_without_a_session_is_401(api):
    resp = api.get("/api/auth/me")

    assert resp.status_code == 401
    assert resp.json()["error"] == ERROR_UNAUTHORIZED


def test_protected_route_requires_a_session(api):
    resp = api.get("/api/auth/me")

    assert resp.status_code == 401


def test_forged_session_token_is_401(api, csrf):
    _register(api, csrf)
    api.headers["Cookie"] = "session_token=forged-token-value"

    assert api.get("/api/auth/me").status_code == 401


# ---- 会话存储 ----


def test_database_stores_only_the_token_hash(api, csrf):
    _register(api, csrf)
    token = api.cookies.get("session_token")

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select token_hash from sessions")
        (stored,) = cur.fetchone()

    assert stored == security.hash_session_token(token)
    assert stored != token.encode()


def test_only_the_current_session_hash_is_stored(api, csrf):
    _register(api, csrf)
    _login(api, csrf)

    current = api.cookies.get("session_token")
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select token_hash from sessions order by created_at desc")
        hashes = [bytes(row[0]) for row in cur.fetchall()]

    assert hashes == [security.hash_session_token(current)]


def test_session_expires_after_seven_days(api, csrf):
    _register(api, csrf)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select created_at, expires_at from sessions")
        created_at, expires_at = cur.fetchone()

    # 两个时间戳分别是 Python 侧签发与数据库默认值，允许毫秒级误差。
    assert abs((expires_at - created_at) - timedelta(days=7)) < timedelta(seconds=5)

def test_expired_session_is_rejected(api, csrf):
    _register(api, csrf)
    token = api.cookies.get("session_token")

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update sessions set expires_at = %s where token_hash = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=1), security.hash_session_token(token)),
        )
        conn.commit()

    resp = api.get("/api/auth/me")

    assert resp.status_code == 401
    assert resp.json()["error"] == ERROR_UNAUTHORIZED


def test_expired_session_is_purged_when_presented(api, csrf):
    _register(api, csrf)
    token = api.cookies.get("session_token")
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update sessions set expires_at = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=1),),
        )
        conn.commit()

    api.get("/api/auth/me")

    assert _find_session(api, token, include_expired=True) is None


# ---- 登出 ----


def test_logout_invalidates_the_server_side_session(api, csrf):
    _register(api, csrf)
    token = api.cookies.get("session_token")

    resp = api.post("/api/auth/logout", headers=csrf)

    assert resp.status_code == 204
    assert _find_session(api, token) is None
    assert api.get("/api/auth/me").status_code == 401


def test_logout_also_clears_the_cookie(api, csrf):
    _register(api, csrf)

    resp = api.post("/api/auth/logout", headers=csrf)

    assert "Max-Age=0" in _cookie(resp, "session_token") or (
        "expires=" in _cookie(resp, "session_token").lower()
    )


def test_replaying_the_old_token_after_logout_is_401(api, csrf):
    _register(api, csrf)
    token = api.cookies.get("session_token")
    api.post("/api/auth/logout", headers=csrf)

    api.cookies.set("session_token", token, domain="testserver")

    assert api.get("/api/auth/me").status_code == 401


def test_logout_requires_a_session(api, csrf):
    assert api.post("/api/auth/logout", headers=csrf).status_code == 401


# ---- Cookie 安全属性 ----


def test_session_cookie_is_httponly_lax_and_not_secure_by_default(api, csrf):
    resp = _register(api, csrf)

    header = _cookie(resp, "session_token").lower()

    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/" in header
    assert "secure" not in header.replace("samesite", "")


def test_session_cookie_is_secure_when_the_deployment_says_so(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api.deps import get_db
    from app.db.connect import connect
    from app.main import create_app

    monkeypatch.setenv("COOKIE_SECURE", "1")
    application = create_app()
    application.state.dsn = db

    def _test_db():
        with connect(db) as conn:
            yield conn
            conn.commit()

    application.dependency_overrides[get_db] = _test_db
    with TestClient(application) as client:
        issued = client.get("/api/auth/csrf")
        csrf_token = _cookie(issued, "csrf_token").split("=", 1)[1].split(";")[0]
        resp = client.post(
            "/api/auth/register",
            json={"username": "secure", "password": "correct-horse-9"},
            headers={
                "X-CSRF-Token": csrf_token,
                "Cookie": f"csrf_token={csrf_token}",
            },
        )

    assert resp.status_code == 201
    assert "secure" in _cookie(resp, "session_token").lower()
    assert "secure" in _cookie(issued, "csrf_token").lower()


def test_invalid_cookie_secure_value_fails_closed(monkeypatch):
    from app.settings import SettingsError, load_cookie_secure

    for value in ("yes", "true", "TRUE", "on", "2"):
        monkeypatch.setenv("COOKIE_SECURE", value)
        with pytest.raises(SettingsError):
            load_cookie_secure()

    monkeypatch.delenv("COOKIE_SECURE")
    assert load_cookie_secure() is False
    monkeypatch.setenv("COOKIE_SECURE", "0")
    assert load_cookie_secure() is False
    monkeypatch.setenv("COOKIE_SECURE", "1")
    assert load_cookie_secure() is True


# ---- 身份不能由客户端指定 ----


def test_client_cannot_choose_identity_by_sending_user_id(api, csrf):
    """请求体里的 user_id 一律忽略：身份只来自服务端会话。"""
    _register(api, csrf, username="alice")
    alice_id = api.get("/api/auth/me").json()["user"]["id"]
    api.post("/api/auth/logout", headers=csrf)
    _register(api, csrf, username="bob")
    bob_id = api.get("/api/auth/me").json()["user"]["id"]
    assert alice_id != bob_id

    resp = api.patch(
        "/api/auth/me",
        json={"user_id": alice_id, "foo": "bar"},
        headers=csrf,
    )

    assert resp.status_code == 200
    assert resp.json()["user"]["id"] == bob_id
    assert api.get("/api/auth/me").json()["user"]["id"] == bob_id


def test_client_cannot_switch_identity_with_a_query_parameter(api, csrf):
    _register(api, csrf, username="alice")
    alice_id = api.get("/api/auth/me").json()["user"]["id"]
    api.post("/api/auth/logout", headers=csrf)
    _register(api, csrf, username="bob")

    body = api.get(f"/api/auth/me?user_id={alice_id}").json()

    assert body["user"]["username"] == "bob"


# ---- CSRF ----


def test_csrf_endpoint_issues_a_token_cookie(api):
    resp = api.get("/api/auth/csrf")

    assert resp.status_code == 204
    header = _cookie(resp, "csrf_token").lower()
    assert "samesite=lax" in header
    assert "httponly" not in header
    assert "secure" not in header


def test_write_without_csrf_header_is_rejected(api, csrf):
    api.get("/api/auth/csrf")
    resp = api.post(
        "/api/auth/register",
        json={"username": "alice", "password": "correct-horse-9"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_write_without_the_csrf_cookie_is_rejected(api):
    resp = api.post(
        "/api/auth/register",
        json={"username": "alice", "password": "correct-horse-9"},
        headers={"X-CSRF-Token": "anything"},
    )

    assert resp.status_code == 403


def test_write_with_a_mismatched_csrf_header_is_rejected(api, csrf):
    resp = api.post(
        "/api/auth/register",
        json={"username": "alice", "password": "correct-horse-9"},
        headers={"X-CSRF-Token": csrf["X-CSRF-Token"] + "x"},
    )

    assert resp.status_code == 403


def test_csrf_rejection_happens_before_authentication(api):
    """未登录 + 无 CSRF：必须先报 CSRF 失败，避免跨站请求探测登录态。"""
    resp = api.post("/api/auth/logout")

    assert resp.status_code == 403
    assert resp.json()["error"] == "csrf_failed"


def test_reads_do_not_require_csrf(api, csrf):
    _register(api, csrf)

    assert api.get("/api/auth/me").status_code == 200


# ---- helpers ----


def _with_token(token: str) -> dict[str, str]:
    return {"Cookie": f"session_token={token}"}


def _session_count(api) -> int:
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from sessions")
        return int(cur.fetchone()[0])


def _all_hashes(api) -> list[bytes]:
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select token_hash from sessions")
        return [bytes(row[0]) for row in cur.fetchall()]


def _find_session(api, token: str | None, *, include_expired: bool = False):
    if not token:
        return None
    sql = "select id from sessions where token_hash = %s"
    if not include_expired:
        sql += " and expires_at > now()"
    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(sql, (security.hash_session_token(token),))
        return cur.fetchone()
