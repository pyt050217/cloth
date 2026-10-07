#!/usr/bin/env python3
"""第 1 周练习用的小程序：确认 Python 环境正常。"""
import argparse
import platform
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="课程环境检查小工具")
    parser.add_argument("--name", default="同学", help="你的名字")
    args = parser.parse_args()
    print(f"你好，{args.name}！你的课程环境已经能运行 Python 程序了。")
    print(f"Python {platform.python_version()} @ {sys.executable}")


if __name__ == "__main__":
    main()
