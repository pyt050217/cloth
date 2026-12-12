"""Qwen 视觉传输层（第六阶段）。

职责边界与 `app.ai.client` 相同但**独立**：

- 只做「把图片 + 提示词发出去，把响应解析成稳定结构」；
- 不实现区域筛选（那是 Parser）、不碰数据库/文件系统/业务规则；
- **不修改** DeepSeek 的 `client.py` / `parser.py` / `compose.py`，视觉链路自带
  `VisionSettings`（`VISION_*`）与自己的异常类型。

密钥边界：
- 只从 `VisionSettings.api_key` 取（`VISION_API_KEY` 为空时回退到
  `DEEPSEEK_API_KEY`，见 `settings.load_vision_settings`）；
- 只放进 `Authorization: Bearer`；异常文本与 `repr` 一律抹掉密钥；
- 不写日志、不写文件。

请求结构（OpenAI 兼容视觉协议）：

```json
{
  "model": "<VISION_MODEL>",
  "messages": [
    {"role": "system", "content": "<system prompt>"},
    {"role": "user", "content": [
      {"type": "text", "text": "..."},
      {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
    ]}
  ],
  "temperature": 0.0,
  "response_format": {"type": "json_object"},
  "chat_template_kwargs": {"thinking": false}
}
```

图片一律内联 Data URL，**不**把外部 URL 交给服务端代抓（MVD §13.6）。

重试口径沿用 MVD §7：仅超时 / 连接错误 / 5xx / 429 重试 **1 次**，
两次尝试之间检查单调时钟，累计超过 20 秒不再重试；
401/403/400 等立即失败。
"""

from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping, Protocol, Sequence

from app.ai.vision.errors import (
    InvalidVisionResponse,
    VisionRequestError,
    VisionUnavailable,
)
from app.ai.vision.prompt import SYSTEM_PROMPTS, build_user_content
from app.ai.vision.schemas import (
    IMAGE_LIMITS,
    VisionImage,
    VisionKind,
    VisionRequest,
    VisionResponse,
)
from app.settings import VisionSettings

CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 60.0  # 视觉请求比文本慢，给足单次读取时间
MAX_RETRY_ELAPSED_SECONDS = 20.0
MAX_ATTEMPTS = 2
USER_AGENT = "ai-wardrobe/0.1"

def _is_retryable_status(status: int) -> bool:
    """429 与**所有** 5xx 都可重试一次（MVD §7「5xx」）。"""
    return status == 429 or 500 <= status <= 599

Transport = Callable[[str, Mapping[str, str], Any, float], tuple[int, str]]


class Client(Protocol):
    """真实与 Fake 都满足的客户端协议；业务层只依赖它。"""

    def detect(self, request: VisionRequest) -> VisionResponse: ...


# ---- 配置完整性检查 ----


def describe_vision_env(env: Mapping[str, str] | None = None) -> dict[str, bool]:
    """只返回每个变量「有没有」，**不返回任何值**。

    用于冒烟脚本与启动检查：配置缺失时调用方必须在发请求前停下。
    """
    source = os.environ if env is None else env
    key = (source.get("VISION_API_KEY") or "").strip() or (
        source.get("DEEPSEEK_API_KEY") or ""
    ).strip()
    return {
        "VISION_BASE_URL": bool((source.get("VISION_BASE_URL") or "").strip()),
        "VISION_API_KEY": bool(key),
        "VISION_MODEL": bool((source.get("VISION_MODEL") or "").strip()),
    }


# ---- 真实传输层 ----


class _Redactor:
    def __init__(self, secrets: Sequence[str]):
        self._secrets = [s for s in secrets if s]

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "<redacted>")
        return text


class QwenVisionClient:
    """OpenAI 兼容视觉模型客户端；`transport` / `clock` / `sleep` 可注入。"""

    def __init__(
        self,
        *,
        settings: VisionSettings,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        thinking: bool = False,
    ) -> None:
        if not settings.api_key:
            raise VisionUnavailable("缺少视觉模型 API Key，无法调用模型服务")
        self._settings = settings
        self._transport = transport or _urllib_transport
        self._clock = clock
        self._sleep = sleep
        self._timeout = timeout
        self._thinking = thinking
        self._redact = _Redactor([settings.api_key])

    def __repr__(self) -> str:
        return (
            f"QwenVisionClient(base_url={self._settings.base_url!r}, "
            f"model={self._settings.model!r})"
        )

    @property
    def url(self) -> str:
        return f"{self._settings.base_url}{CHAT_COMPLETIONS_PATH}"

    # ---- 请求构造 ----

    def build_payload(self, request: VisionRequest) -> dict[str, Any]:
        """构造 OpenAI 兼容的视觉请求；图片全部内联为 Data URL。"""
        self._validate(request)
        user_content: list[dict[str, Any]] = list(
            build_user_content(
                request.kind,
                image_count=len(request.images),
                sizes=request.sizes,
            )
        )
        user_content.extend(
            {
                "type": "image_url",
                "image_url": {"url": image.data_url},
            }
            for image in request.images
        )

        payload: dict[str, Any] = {
            "model": self._settings.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPTS[request.kind]},
                {"role": "user", "content": user_content},
            ],
            "temperature": request.temperature,
        }
        if request.json_object:
            payload["response_format"] = {"type": "json_object"}
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        # 与 DeepSeek 请求保持一致：课程代理据此关闭思考模式。
        payload["chat_template_kwargs"] = {"thinking": self._thinking}
        return payload

    @staticmethod
    def _validate(request: VisionRequest) -> None:
        if not isinstance(request, VisionRequest):
            raise VisionRequestError("request 必须是 VisionRequest")
        low, high = IMAGE_LIMITS[request.kind]
        if not low <= len(request.images) <= high:
            raise VisionRequestError(
                f"{request.kind.value} 需要 {low}–{high} 张图片，收到 {len(request.images)} 张"
            )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    # ---- 调用 ----

    def detect(self, request: VisionRequest) -> VisionResponse:
        payload = self.build_payload(request)
        headers = self._headers()
        started = self._clock()

        last_error: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                if self._clock() - started > MAX_RETRY_ELAPSED_SECONDS:
                    break
                self._sleep(0)
            try:
                status, body = self._transport(self.url, headers, payload, self._timeout)
            except (TimeoutError, socket.timeout) as exc:
                last_error = exc
                continue
            except OSError as exc:
                last_error = exc
                continue
            except Exception as exc:  # noqa: BLE001 - 统一收敛并脱敏
                raise VisionUnavailable(self._redact(f"视觉模型调用失败：{exc}")) from None

            if _is_retryable_status(status):
                last_error = VisionUnavailable(f"上游返回 HTTP {status}")
                continue
            if status >= 400:
                raise VisionUnavailable(
                    self._redact(
                        f"视觉模型服务拒绝请求（HTTP {status}）：{_snippet(body)}"
                    )
                )
            return self._parse(body, elapsed=self._clock() - started)

        raise VisionUnavailable(
            self._redact(f"视觉模型服务暂不可用：{last_error or '多次尝试均失败'}")
        ) from None

    def _parse(self, body: str, *, elapsed: float) -> VisionResponse:
        try:
            data = json.loads(body)
        except (ValueError, TypeError):
            raise InvalidVisionResponse("模型返回的不是合法 JSON") from None
        if not isinstance(data, Mapping):
            raise InvalidVisionResponse("模型返回的 JSON 不是对象")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise InvalidVisionResponse("模型返回缺少 choices")
        first = choices[0]
        if not isinstance(first, Mapping):
            raise InvalidVisionResponse("choices 元素不是对象")
        message = first.get("message")
        if not isinstance(message, Mapping):
            raise InvalidVisionResponse("choices[0] 缺少 message")
        content = message.get("content")
        if not isinstance(content, str):
            raise InvalidVisionResponse("message.content 不是字符串")

        usage = data.get("usage")
        prompt_tokens = completion_tokens = None
        if isinstance(usage, Mapping):
            prompt_tokens = _as_int(usage.get("prompt_tokens"))
            completion_tokens = _as_int(usage.get("completion_tokens"))

        finish_reason = first.get("finish_reason")
        return VisionResponse(
            content=content,
            model=str(data.get("model") or self._settings.model),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
            elapsed_seconds=elapsed,
        )


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _snippet(text: str, limit: int = 200) -> str:
    return text[:limit]


def _urllib_transport(
    url: str, headers: Mapping[str, str], payload: Any, timeout: float
) -> tuple[int, str]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers=dict(headers), method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


# ---- Fake ----


class FakeVisionClient:
    """可预设结果的假客户端；图片限制仍然生效，避免测试伪造出非法请求。"""

    def __init__(
        self,
        *,
        content: str = '{"regions": []}',
        responses: list[str] | None = None,
        raise_unavailable: Exception | None = None,
        raise_invalid: Exception | None = None,
        model: str = "fake-vision-model",
    ) -> None:
        self.content = content
        self.responses = responses
        self.raise_unavailable = raise_unavailable
        self.raise_invalid = raise_invalid
        self.model = model
        self.calls = 0
        self.requests: list[VisionRequest] = []

    def detect(self, request: VisionRequest) -> VisionResponse:
        QwenVisionClient._validate(request)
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
        return VisionResponse(content=content, model=self.model)

    @property
    def last_request(self) -> VisionRequest | None:
        return self.requests[-1] if self.requests else None


__all__ = [
    "Client",
    "FakeVisionClient",
    "QwenVisionClient",
    "VisionImage",
    "VisionRequest",
    "VisionResponse",
    "describe_vision_env",
]
