"""命令行入口：`python -m app <子命令>`。

职责：解析参数 -> 读配置 / 调用 core -> 打印。不含业务规则。
任何输出都不得包含密钥或含密码的 DSN（AGENTS.md 密钥规矩）。
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Callable
from urllib.parse import urlsplit

from app import __version__
from app.settings import SettingsError, load_database_url

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_IMPLEMENTED = 3


def _redact(text: str, secrets: list[str]) -> str:
    """把已知密钥从文本里抹掉（连接失败信息可能带出 DSN）。"""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "<redacted>")
    return text


def _describe_dsn(dsn: str) -> str:
    """只输出主机 / 端口 / 库名，绝不输出用户名与密码。"""
    parts = urlsplit(dsn)
    host = parts.hostname or "?"
    port = parts.port or 5432
    database = (parts.path or "/?").lstrip("/") or "?"
    return f"{host}:{port}/{database}"


def _default_connect(url: str) -> None:
    import psycopg

    with psycopg.connect(url, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("select 1")


def _cmd_db_check(connect: Callable[[str], None]) -> int:
    """连一次运行库；设置了 TEST_DATABASE_URL 时再连一次测试库。"""
    targets = [("DATABASE_URL", load_database_url())]
    test_url = (os.environ.get("TEST_DATABASE_URL") or "").strip()
    if test_url:
        targets.append(("TEST_DATABASE_URL", test_url))

    failed = False
    for name, dsn in targets:
        secrets = [dsn]
        if urlsplit(dsn).password:
            secrets.append(urlsplit(dsn).password or "")
        try:
            connect(dsn)
        except Exception as exc:  # noqa: BLE001 - 统一转成人可读错误
            failed = True
            message = _redact(str(exc), secrets)
            print(
                f"{name} 连接失败（{_describe_dsn(dsn)}）：{message}",
                file=sys.stderr,
            )
        else:
            print(f"{name} 连接成功：{_describe_dsn(dsn)}")

    return EXIT_ERROR if failed else EXIT_OK


def _cmd_init_db() -> int:
    print("init-db 尚未实现：按计划在 T2.1 提供建表命令。", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED


def _cmd_serve(host: str, port: int) -> int:
    import uvicorn

    uvicorn.run("app.main:app", host=host, port=port, reload=False)
    return EXIT_OK


def _cmd_check() -> int:
    from app.core import ping

    print(f"core ping: {ping()}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """构造命令行解析器。无子命令时启动开发服务器。"""
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description="AI Wardrobe 后端。默认启动 FastAPI 开发服务器。",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument("--host", default="127.0.0.1", help="开发服务器监听地址")
    parser.add_argument("--port", type=int, default=8000, help="开发服务器端口")

    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="启动开发服务器（默认行为）")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("db-check", help="检查数据库连接（不打印密码）")
    sub.add_parser("init-db", help="建表（T2.1 提供）")
    sub.add_parser("check", help="运行 core 冒烟检查后退出")
    return parser


def main(
    argv: list[str] | None = None,
    connect: Callable[[str], None] | None = None,
) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.command == "db-check":
            return _cmd_db_check(connect or _default_connect)
        if args.command == "init-db":
            return _cmd_init_db()
        if args.command == "check":
            return _cmd_check()
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR

    if args.command == "serve":
        return _cmd_serve(args.host, args.port)
    return _cmd_serve(args.host, args.port)


if __name__ == "__main__":
    sys.exit(main())
