"""多用户隔离：身份只来自服务端会话。

本文件的重点在「会话 ↔ 用户」边界：
- 每个令牌只解析出签发它的那个用户；
- 用 A 的令牌做任何事都不会落到 B 名下；
- 客户端提交的 user_id / 查询参数不参与身份判定；
- 会话表按 user_id 归属，删一用户不影响另一用户。

业务资源的读写隔离由各自的资源测试覆盖：衣物见 `test_api_garments.py`
（T2.3），其余资源（地点、计划、事件）在 T3.3 用真实接口补齐。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import security
from app.db.connect import connect


def _sign_in(app, username):
    """在一个全新的浏览器会话（独立 Cookie 罐）里注册并返回 (client, user)。"""
    client = TestClient(app)
    client.__enter__()
    issued = client.get("/api/auth/csrf")
    token = issued.cookies.get("csrf_token")
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "correct-horse-9"},
        headers={"X-CSRF-Token": token},
    )
    assert resp.status_code == 201, resp.text
    return client, resp.json()["user"], client.cookies.get("session_token")


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def _with_token(token):
    return {"Cookie": f"session_token={token}"}


def _two_users(api):
    alice_client, alice, alice_token = _sign_in(api.app, "alice")
    bob_client, bob, bob_token = _sign_in(api.app, "bob")
    return (alice_client, alice, alice_token), (bob_client, bob, bob_token)


def test_each_token_resolves_only_its_own_user(api):
    (_, alice, alice_token), (_, bob, bob_token) = _two_users(api)

    as_alice = api.get("/api/auth/me", headers=_with_token(alice_token)).json()
    as_bob = api.get("/api/auth/me", headers=_with_token(bob_token)).json()

    assert as_alice["user"]["id"] == alice["id"]
    assert as_bob["user"]["id"] == bob["id"]
    assert as_alice["user"]["id"] != as_bob["user"]["id"]


def test_alice_cannot_act_as_bob(api):
    (alice_client, alice, _), (_, bob, _) = _two_users(api)

    body = alice_client.patch(
        "/api/auth/me", json={"user_id": bob["id"]}, headers=_csrf(alice_client)
    ).json()

    assert body["user"]["id"] == alice["id"]
    assert alice_client.get("/api/auth/me").json()["user"]["id"] == alice["id"]


def test_forged_user_id_in_query_and_body_is_ignored(api):
    (alice_client, alice, _), (bob_client, bob, _) = _two_users(api)

    body = bob_client.patch(
        "/api/auth/me",
        json={"id": alice["id"], "user_id": alice["id"], "username": "alice"},
        headers=_csrf(bob_client),
    ).json()
    query = bob_client.get(f"/api/auth/me?user_id={alice['id']}").json()

    assert body["user"]["id"] == bob["id"]
    assert body["user"]["username"] == "bob"
    assert query["user"]["id"] == bob["id"]


def test_logging_out_one_user_does_not_touch_the_other_session(api):
    (alice_client, alice, alice_token), (bob_client, _, _) = _two_users(api)

    assert bob_client.post("/api/auth/logout", headers=_csrf(bob_client)).status_code == 204

    assert api.get("/api/auth/me", headers=_with_token(alice_token)).status_code == 200


def test_expiring_one_session_leaves_the_other_valid(api):
    (_, _, alice_token), (_, _, bob_token) = _two_users(api)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "update sessions set expires_at = now() - interval '1 second' "
            "where token_hash = %s",
            (security.hash_session_token(bob_token),),
        )
        conn.commit()

    assert api.get("/api/auth/me", headers=_with_token(alice_token)).status_code == 200
    assert api.get("/api/auth/me", headers=_with_token(bob_token)).status_code == 401


def test_deleting_a_user_removes_only_that_users_sessions(api):
    (_, alice, _), (_, bob, _) = _two_users(api)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("delete from users where id = %s", (bob["id"],))
        conn.commit()
        cur.execute("select user_id from sessions")
        remaining = {str(row[0]) for row in cur.fetchall()}

    assert remaining == {alice["id"]}


def test_session_rows_reference_real_users(api):
    """会话行必须同时持有 user_id 与令牌哈希，且 user_id 指向真实用户。"""
    _two_users(api)

    with connect(api.app.state.dsn) as conn, conn.cursor() as cur:
        cur.execute("select user_id from sessions")
        user_ids = {str(row[0]) for row in cur.fetchall()}
        cur.execute("select id from users")
        real = {str(row[0]) for row in cur.fetchall()}

    assert user_ids <= real
    assert len(real) == 2
