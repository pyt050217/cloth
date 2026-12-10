"""配置读取：所有密钥与连接串只从环境变量来（AGENTS.md 密钥规矩）。

- 缺失时报出变量名，不猜测默认值。
- 模型接入只指向课程提供的 OpenAI 兼容代理；公开的 api.deepseek.com 一律拒绝。
- `DeepSeekSettings.__repr__` / `__str__` 隐去密钥，避免误打印。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

# 只允许课程代理；防止环境变量被误设成公网地址。
FORBIDDEN_MODEL_HOSTS = ("api.deepseek.com",)

CHAT_COMPLETIONS_PATH = "/chat/completions"


class SettingsError(RuntimeError):
    """配置缺失或不合规。消息只含变量名，不含任何值。"""


@dataclass(frozen=True)
class DeepSeekSettings:
    """指向课程 OpenAI 兼容代理的配置。"""

    base_url: str
    api_key: str = field(repr=False)
    model: str

    @property
    def chat_completions_url(self) -> str:
        return f"{self.base_url}{CHAT_COMPLETIONS_PATH}"

    def __str__(self) -> str:
        return f"DeepSeekSettings(base_url={self.base_url!r}, model={self.model!r})"


def _require(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise SettingsError(f"缺少环境变量 {name}：请先在环境中注入后再运行。")
    return value


def load_database_url(env: Mapping[str, str] | None = None) -> str:
    """运行库连接串。"""
    return _require(os.environ if env is None else env, "DATABASE_URL")


def load_deepseek_settings(
    env: Mapping[str, str] | None = None,
) -> DeepSeekSettings:
    """模型代理配置：地址、密钥、模型名三个变量缺一不可。"""
    source = os.environ if env is None else env
    base_url = _require(source, "DEEPSEEK_BASE_URL").rstrip("/")
    api_key = _require(source, "DEEPSEEK_API_KEY")
    model = _require(source, "DEEPSEEK_MODEL")

    lowered = base_url.lower()
    for host in FORBIDDEN_MODEL_HOSTS:
        if host in lowered:
            raise SettingsError(
                f"DEEPSEEK_BASE_URL 不得指向 {host}；"
                "本项目只使用课程提供的 OpenAI 兼容代理。"
            )

    return DeepSeekSettings(base_url=base_url, api_key=api_key, model=model)


def load_cookie_secure(env: Mapping[str, str] | None = None) -> bool:
    """`COOKIE_SECURE`：只有未设置、`0`、`1` 三种合法状态（MVD R6）。

    其他取值一律报错（fail closed），避免把 `"true"` 之类误当成开启。
    """
    source = os.environ if env is None else env
    raw = source.get("COOKIE_SECURE")
    if raw is None or raw.strip() == "":
        return False
    value = raw.strip()
    if value == "1":
        return True
    if value == "0":
        return False
    raise SettingsError(
        "COOKIE_SECURE 只接受 0 或 1：请按部署环境显式设置，不做猜测。"
    )
