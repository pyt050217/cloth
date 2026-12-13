"""`python -m app` 的入口：把控制权交给命令行入口 cli.py。

部署平台下（存在 `DATA_DIR`）先接好标准输出日志，保证启动、迁移与
运行期异常都能在 `appdeploy logs` 里看到；本地保持原行为。
"""

import os
import sys

from app.cli import main
from app.logging_setup import configure_stdout_logging, get_logger


def _run() -> int:
    if (os.environ.get("DATA_DIR") or "").strip():
        configure_stdout_logging()
        logger = get_logger()
        logger.info("starting ai-wardrobe (module entrypoint)")
        try:
            return main()
        except SystemExit:
            raise
        except BaseException:  # noqa: BLE001 - 启动失败必须留下可读诊断
            logger.exception("ai-wardrobe exited with an unhandled error")
            return 1
    return main()


if __name__ == "__main__":
    sys.exit(_run())
