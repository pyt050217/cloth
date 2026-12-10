"""T2.2 用户与会话数据层（真实 PostgreSQL 测试库）。

- 用户名大小写不敏感唯一。
- 只存 password_hash / salt / iterations，无明文密码。
- 会话只存令牌 SHA-256，无明文令牌。
- 过期可查、登出即失效、删除用户级联。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db.connect import connect
from app.db.sessions import (
    create_session,
    delete_session,
    find_by_token_hash,
    purge_expired,
)
from app.db.users import (
    UsernameTaken,
    create_user,
    find_by_id,
    find_by_username,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _make_user(conn, username="alice", password_hash=b"\x01", salt=b"\x02"):
    return create_user(
        conn,
        username=username,
        password_hash=password_hash,
        salt=salt,
        iterations=600000,
    )


# ---- users ----


def test_create_user_returns_stored_fields(db):
    with connect(db) as conn:
        user = _make_user(conn)
        conn.commit()

    assert user.username == "alice"
    assert user.id


def test_duplicate_username_rejected(db):
    with connect(db) as conn:
        _make_user(conn, "alice")
        conn.commit()

    with pytest.raises(UsernameTaken):
        with connect(db) as conn:
            _make_user(conn, "alice")


def test_duplicate_username_is_case_insensitive(db):
    with connect(db) as conn:
        _make_user(conn, "Alice")
        conn.commit()

    with pytest.raises(UsernameTaken):
        with connect(db) as conn:
            _make_user(conn, "alice")


def test_find_by_username_is_case_insensitive(db):
    with connect(db) as conn:
        created = _make_user(conn, "Alice")
        conn.commit()

    with connect(db) as conn:
        found = find_by_username(conn, "alice")

    assert found is not None and found.id == created.id


def test_find_by_username_returns_none_when_missing(db):
    with connect(db) as conn:
        assert find_by_username(conn, "nobody") is None


def test_find_by_id_roundtrip(db):
    with connect(db) as conn:
        created = _make_user(conn)
        conn.commit()

    with connect(db) as conn:
        found = find_by_id(conn, created.id)

    assert found is not None and found.username == "alice"


def test_password_material_is_returned_for_verification_only(db):
    with connect(db) as conn:
        created = _make_user(conn, password_hash=b"hash-bytes", salt=b"salt-bytes")
        conn.commit()

    with connect(db) as conn:
        found = find_by_username(conn, "alice")

    assert found.password_hash == b"hash-bytes"
    assert found.salt == b"salt-bytes"
    assert found.iterations == 600000


def test_users_table_has_no_plaintext_password_column(db):
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select column_name from information_schema.columns "
            "where table_name = 'users'"
        )
        columns = {row[0] for row in cur.fetchall()}

    assert "password" not in columns


# ---- sessions ----


def _new_session(conn, user_id, token_hash=b"hash-1", ttl_hours=1):
    return create_session(
        conn,
        user_id=user_id,
        token_hash=token_hash,
        expires_at=_now() + timedelta(hours=ttl_hours),
    )


def test_create_session_stores_only_hash(db):
    with connect(db) as conn:
        user = _make_user(conn)
        session = _new_session(conn, user.id)
        conn.commit()

    assert session.id
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("select token_hash from sessions where id = %s", (session.id,))
        assert cur.fetchone()[0] == b"hash-1"
        cur.execute(
            "select column_name from information_schema.columns "
            "where table_name = 'sessions'"
        )
        assert "token" not in {row[0] for row in cur.fetchall()}


def test_find_session_by_token_hash(db):
    with connect(db) as conn:
        user = _make_user(conn)
        _new_session(conn, user.id)
        conn.commit()

    with connect(db) as conn:
        found = find_by_token_hash(conn, b"hash-1")

    assert found is not None
    assert found.user_id == user.id


def test_find_session_returns_none_for_unknown_hash(db):
    with connect(db) as conn:
        assert find_by_token_hash(conn, b"nope") is None


def test_expired_session_is_identifiable(db):
    with connect(db) as conn:
        user = _make_user(conn)
        _new_session(conn, user.id, b"old", ttl_hours=-1)
        _new_session(conn, user.id, b"fresh", ttl_hours=1)
        conn.commit()

    with connect(db) as conn:
        old = find_by_token_hash(conn, b"old")
        fresh = find_by_token_hash(conn, b"fresh")

    assert old is not None and old.expires_at <= _now()
    assert fresh is not None and fresh.expires_at > _now()


def test_purge_expired_removes_only_expired(db):
    with connect(db) as conn:
        user = _make_user(conn)
        _new_session(conn, user.id, b"old", ttl_hours=-1)
        _new_session(conn, user.id, b"fresh", ttl_hours=1)
        conn.commit()

    with connect(db) as conn:
        purge_expired(conn)
        conn.commit()

    with connect(db) as conn:
        assert find_by_token_hash(conn, b"old") is None
        assert find_by_token_hash(conn, b"fresh") is not None


def test_delete_session_invalidates_token(db):
    with connect(db) as conn:
        user = _make_user(conn)
        session = _new_session(conn, user.id)
        conn.commit()

    with connect(db) as conn:
        assert delete_session(conn, b"hash-1") is True
        conn.commit()

    with connect(db) as conn:
        assert find_by_token_hash(conn, b"hash-1") is None
        assert session.id


def test_delete_unknown_session_returns_false(db):
    with connect(db) as conn:
        assert delete_session(conn, b"nope") is False


def test_two_sessions_for_one_user_are_independent(db):
    with connect(db) as conn:
        user = _make_user(conn)
        _new_session(conn, user.id, b"device-a")
        _new_session(conn, user.id, b"device-b")
        conn.commit()

    with connect(db) as conn:
        delete_session(conn, b"device-a")
        conn.commit()

    with connect(db) as conn:
        assert find_by_token_hash(conn, b"device-a") is None
        assert find_by_token_hash(conn, b"device-b") is not None


def test_deleting_user_cascades_sessions(db):
    with connect(db) as conn:
        user = _make_user(conn)
        _new_session(conn, user.id)
        conn.commit()

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("delete from users where id = %s", (user.id,))
        conn.commit()

    with connect(db) as conn:
        assert find_by_token_hash(conn, b"hash-1") is None
