"""命令行入口：`python -m app`。

职责：解析参数 -> 调用 core -> 打印 / 启动开发服务器。不含业务规则。

W10 只注册 ``garment check`` / ``candidate list`` / ``outfit validate``
三个只读子命令的参数入口（test-plan §2.2.2、§2.2.3、CLI-01～CLI-06、
CLI-09）；对应处理函数尚未实现，统一抛出 ``NotImplementedError``，由
``main`` 转换成清晰、无 Traceback 的错误输出，不伪造任何业务结果。
"""

from __future__ import annotations

import argparse
import sys

from app import __version__


def _cmd_garment_check(args: argparse.Namespace) -> int:
    """``garment check <path>``：读衣物 JSON 并做最低字段校验（未实现）。"""
    raise NotImplementedError("子命令 garment check 尚未实现")


def _cmd_candidate_list(args: argparse.Namespace) -> int:
    """``candidate list``：按夹具与地点列出候选（未实现）。"""
    raise NotImplementedError("子命令 candidate list 尚未实现")


def _cmd_outfit_validate(args: argparse.Namespace) -> int:
    """``outfit validate <path>``：校验 Look 的候选归属与结构（未实现）。"""
    raise NotImplementedError("子命令 outfit validate 尚未实现")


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

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    # garment check <path>
    garment_parser = subparsers.add_parser("garment", help="衣物相关命令")
    garment_sub = garment_parser.add_subparsers(
        dest="garment_command", metavar="<subcommand>", required=True
    )
    garment_check = garment_sub.add_parser("check", help="校验衣物 JSON 文件")
    garment_check.add_argument("path", help="衣物 JSON 文件路径")
    garment_check.set_defaults(handler=_cmd_garment_check)

    # candidate list [--location <id>] --fixture <file> --fixture-user <id>
    candidate_parser = subparsers.add_parser("candidate", help="候选集相关命令")
    candidate_sub = candidate_parser.add_subparsers(
        dest="candidate_command", metavar="<subcommand>", required=True
    )
    candidate_list = candidate_sub.add_parser("list", help="列出本次候选衣物")
    candidate_list.add_argument(
        "--location",
        default=None,
        help="本次选定的衣橱地点；省略时取夹具用户的 current_location_id",
    )
    candidate_list.add_argument(
        "--fixture", required=True, help="本地测试夹具 JSON 文件（只读）"
    )
    candidate_list.add_argument(
        "--fixture-user",
        required=True,
        help="选择夹具中的用户上下文（不是身份认证）",
    )
    candidate_list.set_defaults(handler=_cmd_candidate_list)

    # outfit validate <path> --fixture <file> --fixture-user <id>
    outfit_parser = subparsers.add_parser("outfit", help="穿搭相关命令")
    outfit_sub = outfit_parser.add_subparsers(
        dest="outfit_command", metavar="<subcommand>", required=True
    )
    outfit_validate = outfit_sub.add_parser("validate", help="校验 Look 文件")
    outfit_validate.add_argument("path", help="Look JSON 文件路径")
    outfit_validate.add_argument(
        "--fixture", required=True, help="本地测试夹具 JSON 文件（只读）"
    )
    outfit_validate.add_argument(
        "--fixture-user",
        required=True,
        help="选择夹具中的用户上下文（不是身份认证）",
    )
    outfit_validate.set_defaults(handler=_cmd_outfit_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    handler = getattr(args, "handler", None)
    if handler is not None:
        try:
            return handler(args)
        except NotImplementedError as exc:
            # 未实现是已知的开发状态，不是崩溃：无 Traceback，非 0 退出。
            print(f"错误: {exc}", file=sys.stderr)
            return 1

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
