"""数据库连接与安全校验。

- 运行库：`DATABASE_URL`。
- 测试库：`TEST_DATABASE_URL`，缺失或与运行库相同时**拒绝连接**（fail closed），
  绝不回退到正式库。
"""

from __future__ import annotations

import os
from typing import Mapping

import psycopg

from app.settings import SettingsError, load_database_url

CONNECT_TIMEOUT_SECONDS = 5


class DatabaseConfigError(SettingsError):
    """连接串缺失或不安全。消息只含变量名，不含连接串。"""


def _identity(dsn: str) -> tuple[str, int, str]:
    from urllib.parse import urlsplit

    parts = urlsplit(dsn)
    return (parts.hostname or "", parts.port or 5432, (parts.path or "").lstrip("/"))


def load_test_database_url(env: Mapping[str, str] | None = None) -> str:
    """测试库连接串。缺失或与运行库相同时抛错，绝不回退。"""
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
