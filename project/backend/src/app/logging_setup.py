"""最小日志设施（MVD 1.8：批准使用标准库 logging，不新增依赖）。

职责很窄：给 CLI 与后台清理提供**文件日志**，并且保证不把密钥写进去。

为什么不直接用 `logging.basicConfig`：
- 清理任务是 cron 跑的，没有终端；必须落地到 `logs/`。
- 路径要跟着 `UPLOAD_ROOT` 一样、相对**后端项目根**解析，而不是 cwd。
- 同一进程内多次调用不能重复挂 handler（否则日志行数翻倍）。

日志只写结构化的一行文本；**不写**图片内容、Cookie、Authorization 或密钥。
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.settings import BACKEND_ROOT

LOGGER_NAME = "ai_wardrobe"
DEFAULT_LOG_DIR = "logs"
DEFAULT_LOG_FILE = "app.log"

_SECRET_ENV_NAMES = (
    "DEEPSEEK_API_KEY",
    "VISION_API_KEY",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
)


class _RedactingFilter(logging.Filter):
    """把已知密钥从最终消息里抹掉。

    日志消息本身不该含密钥；这一层是兜底——异常文本可能带出连接串。
    只做字符串替换，不改变记录结构。
    """

    def __init__(self, secrets: list[str]):
        super().__init__()
        self._secrets = [s for s in secrets if s]

    def filter(self, record: logging.LogRecord) -> bool:
        if self._secrets:
            message = record.getMessage()
            for secret in self._secrets:
                message = message.replace(secret, "<redacted>")
            record.msg = message
            record.args = ()
        return True


def default_log_path() -> Path:
    """`<后端项目根>/logs/app.log`。"""
    return BACKEND_ROOT / DEFAULT_LOG_DIR / DEFAULT_LOG_FILE


def configure_logging(
    path: Path | None = None,
    *,
    level: int = logging.INFO,
    secrets: list[str] | None = None,
) -> logging.Logger:
    """挂上文件 handler（幂等）并返回项目 logger。

    重复调用不会重复挂 handler：按 handler 的 `baseFilename` 判重。
    """
    target = path or default_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    resolved = str(target.resolve())
    already = any(
        getattr(handler, "baseFilename", None) == resolved
        for handler in logger.handlers
    )
    if not already:
        handler = logging.FileHandler(resolved, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S%z",
            )
        )
        handler.addFilter(_RedactingFilter(list(secrets or [])))
        logger.addHandler(handler)

    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


__all__ = [
    "LOGGER_NAME",
    "configure_logging",
    "default_log_path",
    "get_logger",
]
