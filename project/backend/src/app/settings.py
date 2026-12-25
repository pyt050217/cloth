"""配置读取：所有密钥与连接串只从环境变量来（AGENTS.md 密钥规矩）。

- 缺失时报出变量名，不猜测默认值。
- 模型接入只指向课程提供的 OpenAI 兼容代理；公开的 api.deepseek.com 一律拒绝。
- `DeepSeekSettings.__repr__` / `__str__` 隐去密钥，避免误打印。
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

# 只允许课程代理；防止环境变量被误设成公网地址。
FORBIDDEN_MODEL_HOSTS = ("api.deepseek.com",)

CHAT_COMPLETIONS_PATH = "/chat/completions"

DEFAULT_RATE_LIMIT_PER_MINUTE = 20
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60

#: 部署环境未显式配置 `TRUSTED_PROXY_CIDRS` 时默认信任的代理网段：
#: 回环与私有网段。容器只经平台反代（同一私有网络）可达。
DEFAULT_DEPLOYED_TRUSTED_PROXIES = (
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
)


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


def _first(env: Mapping[str, str], names: Sequence[str]) -> str:
    """按顺序返回第一个非空值；全部为空时返回空串。"""
    for name in names:
        value = (env.get(name) or "").strip()
        if value:
            return value
    return ""


def _reject_forbidden_base_url(base_url: str, variable: str) -> None:
    lowered = base_url.lower()
    for host in FORBIDDEN_MODEL_HOSTS:
        if host in lowered:
            raise SettingsError(
                f"{variable} 不得指向 {host}；"
                "本项目只使用课程提供的 OpenAI 兼容代理。"
            )


def is_deployed(env: Mapping[str, str] | None = None) -> bool:
    """是否运行在部署平台：平台会注入 `DATA_DIR`，本地开发不会。"""
    source = os.environ if env is None else env
    return bool((source.get("DATA_DIR") or "").strip())


def load_database_url(env: Mapping[str, str] | None = None) -> str:
    """运行库连接串。"""
    return _require(os.environ if env is None else env, "DATABASE_URL")


def load_deepseek_settings(
    env: Mapping[str, str] | None = None,
) -> DeepSeekSettings:
    """文本模型配置：地址、密钥、模型名三个变量缺一不可。

    部署平台只注入 `LLM_BASE_URL` / `LLM_API_KEY`，因此两者都支持回退：
    先读 `DEEPSEEK_*` 自身配置，没有再回退到对应的 `LLM_*`。
    """
    source = os.environ if env is None else env
    base_url = _first(source, ("DEEPSEEK_BASE_URL", "LLM_BASE_URL")).rstrip("/")
    if not base_url:
        raise SettingsError(
            "缺少环境变量 DEEPSEEK_BASE_URL（也未提供可回退的 LLM_BASE_URL）："
            "请先在环境中注入后再运行。"
        )
    api_key = _first(source, ("DEEPSEEK_API_KEY", "LLM_API_KEY"))
    if not api_key:
        raise SettingsError(
            "缺少环境变量 DEEPSEEK_API_KEY（也未提供可回退的 LLM_API_KEY）："
            "请先在环境中注入后再运行。"
        )
    model = _first(source, ("DEEPSEEK_MODEL",))
    if not model:
        raise SettingsError(f"缺少环境变量 DEEPSEEK_MODEL：请先在环境中注入后再运行。")

    _reject_forbidden_base_url(base_url, "DEEPSEEK_BASE_URL")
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

    回退口径（部署平台只注入 `LLM_*`，必须适配）：
    - `VISION_API_KEY` > `LLM_API_KEY` > `DEEPSEEK_API_KEY`；
    - `VISION_BASE_URL` > `LLM_BASE_URL`；
    - `VISION_MODEL` 必须显式提供（部署时由 `VISION_MODEL` 环境变量给出）。
    两个模型的配置项分开，回退关系显式写在这里。
    """
    source = os.environ if env is None else env
    base_url = _first(source, ("VISION_BASE_URL", "LLM_BASE_URL")).rstrip("/")
    if not base_url:
        raise SettingsError(
            "缺少环境变量 VISION_BASE_URL（也未提供可回退的 LLM_BASE_URL）："
            "请先在环境中注入后再运行。"
        )
    model = _first(source, ("VISION_MODEL",))
    if not model:
        raise SettingsError("缺少环境变量 VISION_MODEL：请先在环境中注入后再运行。")

    api_key = _first(
        source, ("VISION_API_KEY", "LLM_API_KEY", "DEEPSEEK_API_KEY")
    )
    if not api_key:
        raise SettingsError(
            "缺少环境变量 VISION_API_KEY（也未提供可回退的 LLM_API_KEY / "
            "DEEPSEEK_API_KEY）：请先在环境中注入后再运行。"
        )

    _reject_forbidden_base_url(base_url, "VISION_BASE_URL")
    return VisionSettings(base_url=base_url, api_key=api_key, model=model)


def load_upload_root(env: Mapping[str, str] | None = None) -> Path:
    """`UPLOAD_ROOT`：图片的落盘根目录（P6）。

    - 显式 `UPLOAD_ROOT` 永远优先。
    - 部署平台（存在 `DATA_DIR`）下，未显式设置时落到 `$DATA_DIR/uploads`：
      容器是无状态的，只有 `$DATA_DIR` 在重新发布/重启后保留。
    - 本地默认 `var/uploads`，相对路径固定相对于后端项目根解析，与 cwd 无关。
    """
    source = os.environ if env is None else env
    raw = (source.get("UPLOAD_ROOT") or "").strip()
    if not raw:
        data_dir = (source.get("DATA_DIR") or "").strip()
        if data_dir:
            return Path(data_dir) / "uploads"
        raw = DEFAULT_UPLOAD_ROOT
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (BACKEND_ROOT / candidate)


# ---- 前端静态托管与部署开关（仅影响应用装配层，不碰 core）----


def frontend_dist_root(env: Mapping[str, str] | None = None) -> Path | None:
    """部署时是否由 FastAPI 托管前端构建产物。

    - 显式 `FRONTEND_DIST` 指向目录：只要目录存在就托管（绝对路径或相对后端根）。
    - 否则在部署环境（存在 `DATA_DIR`）里默认使用
      `<后端根>/static`（Docker 镜像把 Vite `dist/` 放在这里）。
    - 本地开发与测试没有 `DATA_DIR`，返回 `None`，保持原有 API 行为。
    """
    source = os.environ if env is None else env
    raw = (source.get("FRONTEND_DIST") or "").strip()
    if raw:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = BACKEND_ROOT / candidate
        return candidate
    if is_deployed(source):
        return BACKEND_ROOT / "static"
    return None


# ---- 反向代理与限流 ----


def trusted_proxy_cidrs(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """`TRUSTED_PROXY_CIDRS`：可信任的反向代理网段（逗号分隔的 CIDR/IP）。

    只有**直连对端**（`request.client.host`）落在这里面时，才读取
    `X-Forwarded-For`。

    - 显式配置永远优先；
    - 未配置时：部署环境（存在 `DATA_DIR`）默认信任回环与私有网段——
      容器只经由平台反代（通常同在一个私有网络）可达，直连访客拿不到
      TCP 对端；**本地开发与测试不信任任何代理头**。
    """
    source = os.environ if env is None else env
    raw = (source.get("TRUSTED_PROXY_CIDRS") or "").strip()
    if raw:
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    if is_deployed(source):
        return DEFAULT_DEPLOYED_TRUSTED_PROXIES
    return ()


def _parse_positive_int(raw: str, name: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise SettingsError(f"{name} 必须是正整数：{raw!r}") from None
    if value <= 0:
        raise SettingsError(f"{name} 必须是正整数：{raw!r}")
    return value


@dataclass(frozen=True)
class RateLimitSettings:
    """按访客的滑动窗口限流参数（单位：请求数 / 时间窗口）。"""

    limit: int
    window_seconds: int


def load_rate_limit_settings(
    env: Mapping[str, str] | None = None,
) -> RateLimitSettings:
    """`RATE_LIMIT_PER_MINUTE` 与 `RATE_LIMIT_WINDOW_SECONDS`。

    未设置时：每分钟 20 次（窗口 60 秒）。设为 `0` 表示单次限额为 0，
    即所有受保护的模型请求都被拒绝——这是显式的「关闭模型接口」开关，
    不是「不限流」。非法值 fail closed。
    """
    source = os.environ if env is None else env
    limit_raw = (source.get("RATE_LIMIT_PER_MINUTE") or "").strip()
    window_raw = (source.get("RATE_LIMIT_WINDOW_SECONDS") or "").strip()

    if not limit_raw:
        limit = DEFAULT_RATE_LIMIT_PER_MINUTE
    else:
        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            raise SettingsError(
                f"RATE_LIMIT_PER_MINUTE 必须是非负整数：{limit_raw!r}"
            ) from None
        if limit < 0:
            raise SettingsError(
                f"RATE_LIMIT_PER_MINUTE 必须是非负整数：{limit_raw!r}"
            )

    window = (
        _parse_positive_int(window_raw, "RATE_LIMIT_WINDOW_SECONDS")
        if window_raw
        else DEFAULT_RATE_LIMIT_WINDOW_SECONDS
    )
    return RateLimitSettings(limit=limit, window_seconds=window)


def parse_trusted_networks(
    entries: Sequence[str],
) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """把 CIDR / 单个 IP 解析成网络对象；非法值 fail closed。"""
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in entries:
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            raise SettingsError(
                f"TRUSTED_PROXY_CIDRS 含非法网段：{entry!r}"
            ) from None
    return tuple(networks)


def load_worker_bridge_token(env: Mapping[str, str] | None = None) -> str | None:
    """`AVATAR_WORKER_TOKEN`：Web ↔ 独立 Worker 的内部服务令牌。

    - 未设置时返回 None（内部桥接接口关闭，返回 404/503，不影响普通用户 API）。
    - 只从环境变量读取；比较时必须用 `hmac.compare_digest`。
    - 长度不足 16 字符视为未配置（避免弱令牌）。
    """
    source = os.environ if env is None else env
    value = (source.get("AVATAR_WORKER_TOKEN") or "").strip()
    if not value:
        return None
    if len(value) < 16:
        return None
    return value
