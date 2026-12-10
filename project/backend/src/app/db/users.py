"""用户读写。只存 PBKDF2 派生的哈希与盐，没有明文密码列。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg


@dataclass(frozen=True)
class User:
    id: str
    username: str
    password_hash: bytes
    salt: bytes
    iterations: int
    created_at: datetime | None = None


class UsernameTaken(Exception):
    """用户名（大小写不敏感）已存在。"""


def _row_to_user(row) -> User:
    return User(
        id=str(row[0]),
        username=row[1],
        password_hash=bytes(row[2]),
        salt=bytes(row[3]),
        iterations=row[4],
        created_at=row[5],
    )


_SELECT = (
    "select id, username, password_hash, salt, iterations, created_at from users"
)


def create_user(
    conn: psycopg.Connection,
    *,
    username: str,
    password_hash: bytes,
    salt: bytes,
    iterations: int,
) -> User:
    """插入用户；用户名冲突（含大小写差异）抛 `UsernameTaken`。"""
    try:
        with conn.cursor() as cur:
            cur.execute(
                "insert into users (username, password_hash, salt, iterations) "
                "values (%s, %s, %s, %s) "
                "returning id, username, password_hash, salt, iterations, created_at",
                (username, password_hash, salt, iterations),
            )
            return _row_to_user(cur.fetchone())
    except psycopg.errors.UniqueViolation as exc:
        raise UsernameTaken(username) from exc


def find_by_username(conn: psycopg.Connection, username: str) -> User | None:
    with conn.cursor() as cur:
        cur.execute(f"{_SELECT} where username_lower = lower(%s)", (username,))
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)


def find_by_id(conn: psycopg.Connection, user_id: str) -> User | None:
    with conn.cursor() as cur:
        cur.execute(f"{_SELECT} where id = %s", (user_id,))
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)
