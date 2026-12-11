"""配置读取：所有密钥与连接串只从环境变量来（AGENTS.md 密钥规矩）。

- 缺失时报出变量名，不猜测默认值。
- 模型接入只指向课程提供的 OpenAI 兼容代理；公开的 api.deepseek.com 一律拒绝。
- `DeepSeekSettings.__repr__` / `__str__` 隐去密钥，避免误打印。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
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


# ---- 视觉模型配置（MVD 1.6 D12″ / 1.8）----

#: 相对路径的基准：后端项目根（`project/backend`），而不是进程 cwd。
#: `settings.py` 位于 `<root>/src/app/settings.py`，上两级即项目根。
BACKEND_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_UPLOAD_ROOT = "var/uploads"


@dataclass(frozen=True)
class VisionSettings:
    """视觉模型（Qwen）的独立配置，**不与 DeepSeek 混用一套**。"""

    base_url: str
    api_key: str = field(repr=False)
    model: str

    def __str__(self) -> str:
        return f"VisionSettings(base_url={self.base_url!r}, model={self.model!r})"


def load_vision_settings(env: Mapping[str, str] | None = None) -> VisionSettings:
    """视觉模型配置：`VISION_*` 三个变量。

    `VISION_API_KEY` 为空时**回退到 `DEEPSEEK_API_KEY`**（MVD 1.6 定案）：
    同一个课程代理用同一把密钥，但配置项必须分开，回退关系显式写在这里，
    不新增 `LLM_API_KEY` 之类不存在的变量。
    """
    source = os.environ if env is None else env
    base_url = _require(source, "VISION_BASE_URL").rstrip("/")
    model = _require(source, "VISION_MODEL")

    api_key = (source.get("VISION_API_KEY") or "").strip()
    if not api_key:
        api_key = (source.get("DEEPSEEK_API_KEY") or "").strip()
    if not api_key:
        raise SettingsError(
            "缺少环境变量 VISION_API_KEY（也未提供可回退的 DEEPSEEK_API_KEY）："
            "请先在环境中注入后再运行。"
        )

    return VisionSettings(base_url=base_url, api_key=api_key, model=model)


def load_upload_root(env: Mapping[str, str] | None = None) -> Path:
    """`UPLOAD_ROOT`：图片的落盘根目录（P6）。

    - 默认 `var/uploads`。
    - 相对路径**固定相对于后端项目根**解析，与进程 cwd 无关。
    - 环境变量可覆盖（绝对路径直接使用）。
    """
    source = os.environ if env is None else env
    raw = (source.get("UPLOAD_ROOT") or "").strip() or DEFAULT_UPLOAD_ROOT
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (BACKEND_ROOT / candidate)
