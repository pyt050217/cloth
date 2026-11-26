"""`python -m app` 的入口：把控制权交给命令行入口 cli.py。"""

import sys

from app.cli import main

if __name__ == "__main__":
    sys.exit(main())
