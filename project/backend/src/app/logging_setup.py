"""最小日志设施（MVD 1.8：批准使用标准库 logging，不新增依赖）。

职责很窄：给 CLI 与后台清理提供**文件日志**，并且保证不把密钥写进去。
部署平台另用 `configure_stdout_logging`：容器里文件系统是临时的，
运行日志必须进平台的标准输出（`appdeploy logs` 读的就是它）。

为什么不直接用 `logging.basicConfig`：
- 清理任务是 cron 跑的，没有终端；必须落地到 `logs/`。
- 路径要跟着 `UPLOAD_ROOT` 一样、相对**后端项目根**解析，而不是 cwd。
- 同一进程内多次调用不能重复挂 handler（否则日志行数翻倍）。

日志只写结构化的一行文本；**不写**图片内容、Cookie、Authorization 或密钥。
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from app.settings import BACKEND_ROOT

LOGGER_NAME = "ai_wardrobe"
DEFAULT_LOG_DIR = "logs"
DEFAULT_LOG_FILE = "app.log"

_SECRET_ENV_NAMES = (
    "DEEPSEEK_API_KEY",
    "VISION_API_KEY",
    "LLM_API_KEY",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
)

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def _env_secrets() -> list[str]:
    """从环境里挑出需要脱敏的值；只返回非空值，不写日志。"""
    values: list[str] = []
    for name in _SECRET_ENV_NAMES:
        value = (os.environ.get(name) or "").strip()
        if value:
            values.append(value)
            # 连接串里的密码部分也单独加入，异常文本可能只带出密码。
            if name.endswith("_URL"):
                from urllib.parse import urlsplit

                password = urlsplit(value).password
                if password:
                    values.append(password)
    return values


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
            logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
        )
        handler.addFilter(_RedactingFilter(list(secrets or [])))
        logger.addHandler(handler)

    return logger


def configure_stdout_logging(
    *,
    level: int = logging.INFO,
    secrets: list[str] | None = None,
) -> logging.Logger:
    """把项目 logger 指向标准输出（部署平台读取它）。

    幂等：已有 `StreamHandler` 时不再重复挂。密钥从环境变量自动收集后脱敏；
    调用方传入的 `secrets` 会追加到其中。
    """
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    already = any(
        isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, logging.FileHandler)
        and getattr(handler, "stream", None) in (sys.stdout, sys.stderr)
        for handler in logger.handlers
    )
    if not already:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
        )
        handler.addFilter(_RedactingFilter(_env_secrets() + list(secrets or [])))
        logger.addHandler(handler)

    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


__all__ = [
    "LOGGER_NAME",
    "configure_logging",
    "configure_stdout_logging",
    "default_log_path",
    "get_logger",
]
