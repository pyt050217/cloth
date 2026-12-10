"""会话读写。库里只存令牌的 SHA-256 哈希，明文令牌只在 Cookie 中出现。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg


@dataclass(frozen=True)
class Session:
    id: str
    user_id: str
    expires_at: datetime


def _row_to_session(row) -> Session:
    return Session(id=str(row[0]), user_id=str(row[1]), expires_at=row[2])


def create_session(
    conn: psycopg.Connection,
    *,
    user_id: str,
    token_hash: bytes,
    expires_at: datetime,
) -> Session:
    with conn.cursor() as cur:
        cur.execute(
            "insert into sessions (user_id, token_hash, expires_at) "
            "values (%s, %s, %s) returning id, user_id, expires_at",
            (user_id, token_hash, expires_at),
        )
        return _row_to_session(cur.fetchone())


def find_by_token_hash(
    conn: psycopg.Connection, token_hash: bytes
) -> Session | None:
    with conn.cursor() as cur:
        cur.execute(
            "select id, user_id, expires_at from sessions where token_hash = %s",
            (token_hash,),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_session(row)


def delete_session(conn: psycopg.Connection, token_hash: bytes) -> bool:
    """登出：删除该令牌对应的会话；不存在返回 False。"""
    with conn.cursor() as cur:
        cur.execute("delete from sessions where token_hash = %s", (token_hash,))
        return cur.rowcount > 0


def delete_user_sessions(conn: psycopg.Connection, user_id: str) -> int:
    """让某用户的全部会话失效（改密、封禁等场景）。

    多设备策略下，正常登录/登出**不得**调用本函数：它们只轮换或删除
    当前浏览器的会话。这里仅供将来的「全部设备下线」功能使用。
    """
    with conn.cursor() as cur:
        cur.execute("delete from sessions where user_id = %s", (user_id,))
        return cur.rowcount


def purge_expired(conn: psycopg.Connection) -> int:
    with conn.cursor() as cur:
        cur.execute("delete from sessions where expires_at <= now()")
        return cur.rowcount
