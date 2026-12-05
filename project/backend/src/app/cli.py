"""命令行入口：`python -m app`。

职责：解析参数 -> 调用 core -> 打印 / 启动开发服务器。不含业务规则。
"""

from __future__ import annotations

import argparse
import sys

from app import __version__


def build_parser() -> argparse.ArgumentParser:
    """构造命令行解析器。"""
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description="AI Wardrobe 后端（骨架）。默认启动 FastAPI 开发服务器。",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument("--host", default="127.0.0.1", help="开发服务器监听地址")
    parser.add_argument("--port", type=int, default=8000, help="开发服务器端口")
    parser.add_argument(
        "--check",
        action="store_true",
        help="运行 core 冒烟检查后退出（不启动服务器）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.check:
        from app.core import ping

        print(f"core ping: {ping()}")
        return 0

    # 默认行为：启动 FastAPI 开发服务器。
    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
