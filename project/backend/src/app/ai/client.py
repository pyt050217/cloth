"""DeepSeek 传输层（T2.5.1）。

职责边界：
- 只做「把一组消息发出去，把响应解析成稳定结构」。
- **不**实现 Look 业务规则、**不**查候选集、**不**校验衣物 ID——
  那些在 T2.5.2 / T2.5.3。
- 不 import FastAPI / psycopg / app.db / app.api / app.core（有测试钉住）。

密钥边界（MVD §7）：
- 只从 `DeepSeekSettings.api_key` 取，只放进 `Authorization: Bearer`。
- 任何异常文本在抛出前都会抹掉密钥；`repr` 也隐去密钥。
- 不写日志、不写文件。

重试口径（MVD §7）：仅超时 / 连接错误 / 5xx / 429 重试 **1 次**；
两次尝试之间检查单调时钟，累计超过 20 秒不再重试。
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence

from app.settings import DeepSeekSettings

CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 15.0
MAX_RETRY_ELAPSED_SECONDS = 20.0
MAX_ATTEMPTS = 2  # 首次 + 重试 1 次
DEFAULT_TEMPERATURE = 0.7
USER_AGENT = "ai-wardrobe/0.1"

RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


class ModelError(Exception):
    """AI 层异常基类。"""


class ModelUnavailable(ModelError):
    """上游不可用：超时、连接失败、可重试的 HTTP 状态。"""


class InvalidResponse(ModelError):
    """上游返回了无法解析或结构不合法的响应（重试无意义）。"""


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True)
class ChatRequest:
    """一次模型调用的输入。不含用户身份、地点、坐标等隐私字段。"""

    messages: tuple[ChatMessage, ...]
    json_object: bool = True
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int | None = None


@dataclass(frozen=True)
class ChatResponse:
    """解析后的稳定结构；业务层只依赖这些字段。"""

    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None
    elapsed_seconds: float = 0.0


Transport = Callable[[str, Mapping[str, str], Any, float], tuple[int, str]]


class Client(Protocol):
    """客户端协议：真实与 Fake 都满足它，业务层只依赖这个接口。"""

    def complete(self, request: ChatRequest) -> ChatResponse: ...


# ---- 真实传输层 ----


class _SafeStr:
    """把需要脱敏的文本包一层，统一在异常里抹掉密钥。"""

    def __init__(self, secrets: Sequence[str]):
        self._secrets = [s for s in secrets if s]

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "<redacted>")
        return text


class DeepSeekClient:
    """OpenAI 兼容代理的 HTTP 客户端。

    `transport` / `clock` / `sleep` 可注入，测试无需访问互联网。
    """

    def __init__(
        self,
        *,
        settings: DeepSeekSettings,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not settings.api_key:
            raise ModelUnavailable("缺少 API Key，无法调用模型服务")
        self._settings = settings
        self._transport = transport or _urllib_transport
        self._clock = clock
        self._sleep = sleep
        self._timeout = timeout
        self._redact = _SafeStr([settings.api_key])

    def __repr__(self) -> str:
        return (
            f"DeepSeekClient(base_url={self._settings.base_url!r}, "
            f"model={self._settings.model!r})"
        )

    @property
    def url(self) -> str:
        return f"{self._settings.base_url}{CHAT_COMPLETIONS_PATH}"

    def build_payload(self, request: ChatRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._settings.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
            "temperature": request.temperature,
            # MVD §7：固定携带，关闭思考模式。
            "chat_template_kwargs": {"thinking": False},
        }
        if request.json_object:
            payload["response_format"] = {"type": "json_object"}
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        return payload

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    def complete(self, request: ChatRequest) -> ChatResponse:
        payload = self.build_payload(request)
        headers = self._headers()
        started = self._clock()

        last_error: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                # 重试前检查累计耗时，避免一直拖住调用方。
                if self._clock() - started > MAX_RETRY_ELAPSED_SECONDS:
                    break
                self._sleep(0)
            try:
                status, body = self._transport(
                    self.url, headers, payload, self._timeout
                )
            except (TimeoutError, socket.timeout) as exc:
                last_error = exc
                continue
            except OSError as exc:
                last_error = exc
                continue
            except Exception as exc:  # noqa: BLE001 - 统一收敛并脱敏
                raise ModelUnavailable(
                    self._redact(f"模型调用失败：{exc}")
                ) from None

            if status in RETRYABLE_STATUSES:
                last_error = ModelUnavailable(f"上游返回 HTTP {status}")
                continue
            if status >= 400:
                # 401/403/400 等重试无意义，立即失败。
                raise ModelUnavailable(
                    self._redact(
                        f"模型服务拒绝请求（HTTP {status}）：{_snippet(body)}"
                    )
                )
            return self._parse(body, elapsed=self._clock() - started)

        raise ModelUnavailable(
            self._redact(f"模型服务暂不可用：{last_error or '多次尝试均失败'}")
        ) from None

    def _parse(self, body: str, *, elapsed: float) -> ChatResponse:
        try:
            data = json.loads(body)
        except (ValueError, TypeError):
            raise InvalidResponse("模型返回的不是合法 JSON") from None

        if not isinstance(data, Mapping):
            raise InvalidResponse("模型返回的 JSON 不是对象")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise InvalidResponse("模型返回缺少 choices")
        first = choices[0]
        if not isinstance(first, Mapping):
            raise InvalidResponse("choices 元素不是对象")
        message = first.get("message")
        if not isinstance(message, Mapping):
            raise InvalidResponse("choices[0] 缺少 message")
        content = message.get("content")
        if not isinstance(content, str):
            raise InvalidResponse("message.content 不是字符串")

        usage = data.get("usage")
        prompt_tokens = completion_tokens = None
        if isinstance(usage, Mapping):
            prompt_tokens = _as_int(usage.get("prompt_tokens"))
            completion_tokens = _as_int(usage.get("completion_tokens"))

        return ChatResponse(
            content=content,
            model=str(data.get("model") or self._settings.model),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            finish_reason=(
                first.get("finish_reason")
                if isinstance(first.get("finish_reason"), str)
                else None
            ),
            elapsed_seconds=elapsed,
        )


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _snippet(text: str, limit: int = 200) -> str:
    """错误文本只保留一小段，避免把大段响应塞进异常。"""
    return text[:limit]


def _urllib_transport(
    url: str, headers: Mapping[str, str], payload: Any, timeout: float
) -> tuple[int, str]:
    """默认传输层：标准库 urllib。异常原样抛出，由调用方分类。"""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers=dict(headers), method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        # HTTPError 本身就是响应，要保留状态码与正文供上层分类。
        return exc.code, exc.read().decode("utf-8", errors="replace")


# ---- Fake ----


@dataclass
class FakeClient:
    """可预设结果的假客户端，供业务测试使用。

    - `content` / `responses`：预设正常（或空、或非法）响应内容。
    - `raise_unavailable` / `raise_invalid`：模拟网络异常与坏响应。
    - `calls` / `requests` / `last_request`：记录调用次数与入参。
    """

    content: str = "{}"
    responses: list[str] | None = None
    raise_unavailable: Exception | None = None
    raise_invalid: Exception | None = None
    model: str = "fake-model"
    calls: int = 0
    requests: list[ChatRequest] = field(default_factory=list)

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.calls += 1
        self.requests.append(request)
        if self.raise_unavailable is not None:
            raise self.raise_unavailable
        if self.raise_invalid is not None:
            raise self.raise_invalid
        if self.responses is not None:
            index = min(self.calls - 1, len(self.responses) - 1)
            content = self.responses[index]
        else:
            content = self.content
        return ChatResponse(content=content, model=self.model)

    @property
    def last_request(self) -> ChatRequest | None:
        return self.requests[-1] if self.requests else None


__all__ = [
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "Client",
    "DeepSeekClient",
    "FakeClient",
    "InvalidResponse",
    "ModelError",
    "ModelUnavailable",
]
