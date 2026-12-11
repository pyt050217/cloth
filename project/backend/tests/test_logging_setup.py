"""最小日志设施（`logging_setup.py`）。

只验证三件事：写入文件、幂等、敏感值被抹掉。不碰数据库。
"""

from __future__ import annotations

import logging

from app.logging_setup import LOGGER_NAME, configure_logging, default_log_path


def _reset(name: str = LOGGER_NAME) -> None:
    logger = logging.getLogger(name)
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def test_writes_to_the_given_file(tmp_path):
    _reset()
    log_path = tmp_path / "logs" / "app.log"
    logger = configure_logging(log_path)

    logger.info("hello cleanup")
    for handler in logger.handlers:
        handler.flush()

    assert "hello cleanup" in log_path.read_text(encoding="utf-8")
    _reset()


def test_second_call_does_not_duplicate_handlers(tmp_path):
    _reset()
    log_path = tmp_path / "logs" / "app.log"
    configure_logging(log_path)
    configure_logging(log_path)

    logger = logging.getLogger(LOGGER_NAME)
    assert len(logger.handlers) == 1

    logger.info("only once")
    for handler in logger.handlers:
        handler.flush()
    text = log_path.read_text(encoding="utf-8")
    assert text.count("only once") == 1
    _reset()


def test_known_secrets_are_redacted(tmp_path):
    _reset()
    log_path = tmp_path / "logs" / "app.log"
    secret = "sk-super-secret-value"
    logger = configure_logging(log_path, secrets=[secret])

    logger.error("failed with key %s", secret)
    for handler in logger.handlers:
        handler.flush()

    text = log_path.read_text(encoding="utf-8")
    assert secret not in text
    assert "<redacted>" in text
    _reset()


def test_default_path_is_under_the_backend_root():
    path = default_log_path()
    assert path.name == "app.log"
    assert path.parent.name == "logs"
