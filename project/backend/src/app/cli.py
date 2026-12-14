"""命令行入口：`python -m app <子命令>`。

职责：解析参数 -> 读配置 / 调用 core -> 打印。不含业务规则。
任何输出都不得包含密钥或含密码的 DSN（AGENTS.md 密钥规矩）。
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from typing import Callable
from urllib.parse import urlsplit

from app import __version__
from app.settings import SettingsError, load_database_url

EXIT_OK = 0
EXIT_ERROR = 1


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


def _default_apply_schema(url: str) -> None:
    from app.db.schema import apply_schema

    apply_schema(url)


def _cmd_db_check(connect: Callable[[str], None]) -> int:
    """连一次运行库；设置了 TEST_DATABASE_URL 时再连一次测试库。"""
    targets = [("DATABASE_URL", load_database_url())]
    test_url = (os.environ.get("TEST_DATABASE_URL") or "").strip()
    if test_url:
        targets.append(("TEST_DATABASE_URL", test_url))

    failed = False
    for name, dsn in targets:
        secrets = _secrets_in(dsn)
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


def _cmd_init_db(apply_schema: Callable[[str], None]) -> int:
    """初始 Schema 的幂等初始化（不是迁移工具，见 MVD §12）。"""
    dsn = load_database_url()
    secrets = _secrets_in(dsn)
    try:
        apply_schema(dsn)
    except Exception as exc:  # noqa: BLE001 - 统一转成人可读错误
        print(
            f"init-db 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    print(f"init-db 完成（{_describe_dsn(dsn)}）：已存在的表保持不变")
    return EXIT_OK


def _cmd_migrate(apply_migrations: Callable[[str], list[str]]) -> int:
    """执行尚未应用的版本化迁移。"""
    dsn = load_database_url()
    secrets = _secrets_in(dsn)
    try:
        applied = apply_migrations(dsn)
    except Exception as exc:  # noqa: BLE001
        print(
            f"migrate 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR

    if not applied:
        print(f"migrate 完成（{_describe_dsn(dsn)}）：没有待应用的迁移")
    else:
        print(
            f"migrate 完成（{_describe_dsn(dsn)}）：已应用 {', '.join(applied)}"
        )
    return EXIT_OK


def _default_apply_migrations(url: str) -> list[str]:
    from app.db.migrate import apply_migrations

    return apply_migrations(url)


def _cmd_backup_db(
    backup_dir: str | None,
    *,
    pending: Callable[[str], bool] | None = None,
    run: Callable[[str, str], object] | None = None,
) -> int:
    """迁移前把当前库导出到备份目录（只读）；没有待应用迁移时跳过。

    平台库只能在容器内访问，因此备份必须在容器里、`migrate` 之前执行。
    任何失败都以非零退出，入口脚本据此拒绝继续迁移。
    """
    from app.db.backup import BackupError, backup_database, has_pending

    dsn = load_database_url()
    secrets = _secrets_in(dsn)
    if not (pending or has_pending)(dsn):
        print(f"backup-db 跳过（{_describe_dsn(dsn)}）：没有待应用的迁移")
        return EXIT_OK

    directory = backup_dir or os.environ.get("BACKUP_DIR") or "/data/backups"
    try:
        result = (run or backup_database)(dsn, directory)
    except BackupError as exc:
        print(
            f"backup-db 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    except Exception as exc:  # noqa: BLE001 - 统一转成人可读错误
        print(
            f"backup-db 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR

    print(
        f"backup-db 完成（{_describe_dsn(dsn)}）：{result.path} "
        f"（{result.bytes_written} 字节，sha256={result.sha256[:16]}，"
        f"待应用 {', '.join(result.pending) or '无'}）"
    )
    return EXIT_OK


def _cmd_restore_db(path: str | None, *, confirmed: bool, run: Callable | None = None) -> int:
    """把备份恢复到运行库。**破坏性操作**：清空目标表后导入，必须显式 --yes。"""
    from app.db.backup import BackupError, restore_database

    if not path:
        print("restore-db 需要备份文件路径", file=sys.stderr)
        return EXIT_ERROR
    if not confirmed:
        print(
            "restore-db 会清空运行库现有数据，必须显式加 --yes 才执行", file=sys.stderr
        )
        return EXIT_ERROR

    dsn = load_database_url()
    secrets = _secrets_in(dsn)
    try:
        tables = (run or restore_database)(dsn, path)
    except BackupError as exc:
        print(
            f"restore-db 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    except Exception as exc:  # noqa: BLE001
        print(
            f"restore-db 失败（{_describe_dsn(dsn)}）：{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR

    print(
        f"restore-db 完成（{_describe_dsn(dsn)}）：已恢复 {len(tables)} 张表"
    )
    return EXIT_OK


def _parse_now(value: str | None) -> "datetime | None":
    if not value:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise SettingsError(f"--now 不是合法的 ISO8601 时间：{value!r}") from None


def _cmd_cleanup_photos(
    *,
    dry_run: bool,
    now: "datetime | None" = None,
    run: Callable[..., object] | None = None,
) -> int:
    """清理过期识别草稿与待删文件（MVD D21）。只打印计数与失败摘要。"""
    from app.db.connect import connect
    from app.maintenance.cleanup import run_cleanup
    from app.settings import load_upload_root
    from app.storage.photos import PhotoStorage

    dsn = load_database_url()
    secrets = _secrets_in(dsn)
    storage = PhotoStorage(root=load_upload_root())
    runner = run or run_cleanup
    try:
        with connect(dsn) as conn:
            report = runner(conn, storage, dry_run=dry_run, now=now)
    except Exception as exc:  # noqa: BLE001 - CLI 必须给出可读错误而不是 Traceback
        print(
            f"cleanup-photos 失败（{_describe_dsn(dsn)}）："
            f"{_redact(str(exc), secrets)}",
            file=sys.stderr,
        )
        return EXIT_ERROR

    print(report.as_line())
    for path, reason, attempts in getattr(report, "failures", []):
        print(
            f"cleanup-photos: failed path={path} reason={reason} attempts={attempts}"
        )
    return EXIT_OK


def _secrets_in(dsn: str) -> list[str]:
    secrets = [dsn]
    password = urlsplit(dsn).password
    if password:
        secrets.append(password)
    return secrets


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
    sub.add_parser("init-db", help="初始 Schema 幂等初始化（不是迁移工具）")
    sub.add_parser("migrate", help="执行版本化迁移（src/app/db/migrations）")
    backup = sub.add_parser(
        "backup-db", help="迁移前用 pg_dump 备份当前库（无待应用迁移时跳过）"
    )
    backup.add_argument(
        "--dir",
        default=None,
        help="备份输出目录（默认 $BACKUP_DIR，否则 /data/backups）",
    )
    restore = sub.add_parser(
        "restore-db", help="从备份恢复运行库（破坏性：清空目标表后导入）"
    )
    restore.add_argument("--file", default=None, help="备份文件路径（backup-db 的输出）")
    restore.add_argument(
        "--yes", action="store_true", help="确认清空目标表并导入（不带此参数拒绝执行）"
    )
    sub.add_parser("check", help="运行 core 冒烟检查后退出")
    cleanup = sub.add_parser(
        "cleanup-photos", help="清理过期识别草稿与待删文件（可 cron 调度）"
    )
    cleanup.add_argument("--dry-run", action="store_true", help="只统计，不写库不删文件")
    cleanup.add_argument(
        "--now", default=None, help="以指定的 ISO8601 时间作为清理基准（默认用数据库时间）"
    )
    return parser


def main(
    argv: list[str] | None = None,
    connect: Callable[[str], None] | None = None,
    apply_schema: Callable[[str], None] | None = None,
    apply_migrations: Callable[[str], list[str]] | None = None,
) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.command == "db-check":
            return _cmd_db_check(connect or _default_connect)
        if args.command == "init-db":
            return _cmd_init_db(apply_schema or _default_apply_schema)
        if args.command == "migrate":
            return _cmd_migrate(apply_migrations or _default_apply_migrations)
        if args.command == "backup-db":
            return _cmd_backup_db(args.dir)
        if args.command == "restore-db":
            return _cmd_restore_db(args.file, confirmed=args.yes)
        if args.command == "check":
            return _cmd_check()
        if args.command == "cleanup-photos":
            return _cmd_cleanup_photos(
                dry_run=args.dry_run, now=_parse_now(args.now)
            )
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR

    if args.command == "serve":
        return _cmd_serve(args.host, args.port)
    # 部署平台：默认无子命令时监听 0.0.0.0:$PORT（容器里必须外部可达）。
    host = args.host
    port = args.port
    if os.environ.get("PORT") and args.host == "127.0.0.1":
        host = "0.0.0.0"
    env_port = (os.environ.get("PORT") or "").strip()
    if env_port and args.port == 8000:
        try:
            port = int(env_port)
        except ValueError:
            print(f"PORT 不是合法端口：{env_port!r}", file=sys.stderr)
            return EXIT_ERROR
    return _cmd_serve(host, port)


if __name__ == "__main__":
    sys.exit(main())
