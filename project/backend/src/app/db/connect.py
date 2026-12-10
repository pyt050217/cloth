"""数据库连接与安全校验。

- 运行库：`DATABASE_URL`。
- 测试库：`TEST_DATABASE_URL`，缺失或与运行库相同时**拒绝连接**（fail closed），
  绝不回退到正式库。
- 清理测试库前必须再确认**实际连接的库名**严格等于 `ai_wardrobe_test`
  （`select current_database()`），名称不符则在任何 DROP 之前终止。
"""

from __future__ import annotations

import os
from typing import Callable, Mapping
from urllib.parse import urlsplit

import psycopg

from app.settings import SettingsError, load_database_url

CONNECT_TIMEOUT_SECONDS = 5
REQUIRED_TEST_DATABASE_NAME = "ai_wardrobe_test"

ConnectionFactory = Callable[[str], psycopg.Connection]


class DatabaseConfigError(SettingsError):
    """连接串缺失或不安全。消息只含变量名/库名，不含凭据。"""


_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _identity(dsn: str) -> tuple[str, int, str]:
    """用于判断「是否是同一个库」；把回环地址的几种写法归一。"""
    parts = urlsplit(dsn)
    host = (parts.hostname or "").lower()
    if host in _LOOPBACK_HOSTS:
        host = "127.0.0.1"
    return (host, parts.port or 5432, (parts.path or "").lstrip("/"))


def load_test_database_url(env: Mapping[str, str] | None = None) -> str:
    """测试库连接串。缺失或与运行库相同则抛错，绝不回退。"""
    source = os.environ if env is None else env
    value = (source.get("TEST_DATABASE_URL") or "").strip()
    if not value:
        raise DatabaseConfigError(
            "缺少环境变量 TEST_DATABASE_URL：拒绝回退到 DATABASE_URL"
        )

    production = (source.get("DATABASE_URL") or "").strip()
    if production and _identity(production) == _identity(value):
        raise DatabaseConfigError(
            "TEST_DATABASE_URL 与 DATABASE_URL 指向同一个库，拒绝运行"
        )
    return value


def connect(dsn: str) -> psycopg.Connection:
    """打开连接；调用方负责事务与关闭（with 语句）。"""
    return psycopg.connect(dsn, connect_timeout=CONNECT_TIMEOUT_SECONDS)


def current_database_name(
    dsn: str, connect_fn: ConnectionFactory | None = None
) -> str:
    """实际建立连接后读取 `current_database()`。"""
    factory = connect_fn or connect
    with factory(dsn) as conn, conn.cursor() as cur:
        cur.execute("select current_database()")
        row = cur.fetchone()
    assert row is not None  # select 一定返回一行
    return str(row[0])


def verify_test_database_name(
    dsn: str, connect_fn: ConnectionFactory | None = None
) -> str:
    """确认实际连接的库名就是测试库；不符即抛错（调用方此前不得 DROP）。"""
    name = current_database_name(dsn, connect_fn)
    if name != REQUIRED_TEST_DATABASE_NAME:
        raise DatabaseConfigError(
            f"当前连接的数据库是 {name!r}，不是 {REQUIRED_TEST_DATABASE_NAME!r}："
            "拒绝在任何清理操作之前继续"
        )
    return name


def load_guarded_test_database_url(
    env: Mapping[str, str] | None = None,
    connect_fn: ConnectionFactory | None = None,
) -> str:
    """完整护栏：变量存在 → 与运行库不同 → 实际库名必须等于测试库。

    名称检查独立于 `DATABASE_URL` 是否存在：即使没有运行库变量，
    也不会因为跳过「不同库」检查而放行错误的库。
    """
    dsn = load_test_database_url(env)
    verify_test_database_name(dsn, connect_fn)
    return dsn
