"""视觉识别异常类型（第六阶段）。

只定义异常，不依赖任何框架。与既有 `app.ai.client` 的异常**分开**：
视觉链路的错误要能各自映射到 API 契约里的 502/503，
同时不改变 DeepSeek 的既有错误口径（本阶段不得修改 DeepSeek 模块）。

映射（vision-api-contract.md §3）：

- `VisionRequestError`  → 请求本身不合法（张数、格式、大小）→ API 400；
- `VisionUnavailable`   → 上游不可用（超时/连接/401/403/429/5xx）→ API 503；
- `InvalidVisionResponse` → 响应信封非法或顶层 JSON 不合规 → API 502；
- `VisionParseError` 是 `InvalidVisionResponse` 的别名语义：Parser 的整份拒绝。
"""

from __future__ import annotations


class VisionError(Exception):
    """视觉链路异常基类。"""


class VisionRequestError(VisionError, ValueError):
    """请求不合法：图片张数超限、MIME 不支持、单张过大等。**不发起网络请求**。"""


class VisionUnavailable(VisionError):
    """上游不可用：超时、连接失败、可重试的 HTTP 状态、401/403。"""


class InvalidVisionResponse(VisionError):
    """上游返回了无法解析/结构不合法的响应；Parser 的整份拒绝也用它。"""


__all__ = [
    "InvalidVisionResponse",
    "VisionError",
    "VisionRequestError",
    "VisionUnavailable",
]
