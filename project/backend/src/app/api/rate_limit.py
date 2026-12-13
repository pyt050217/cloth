"""模型接口的按访客限流（部署准备，成本保护）。

背景：公网访客调用模型接口消耗的是项目共享额度。Qwen / DeepSeek 这类
高成本接口必须按访客做基本限流，避免单个访客刷光额度。

安全前提（本模块的核心）：

- **不信任未经验证的 `X-Forwarded-For`**。只有当直连对端
  （`request.client.host`，即 TCP 对端地址）落在 `TRUSTED_PROXY_CIDRS`
  里时，才解析该头；否则一律使用 TCP 对端地址。
- 解析时从右往左跳过已知代理，取第一个**非代理**地址；任一跳不是合法
  IP 就整条丢弃，回退到 TCP 对端——伪造的头不能让访客换一个身份。
- 未配置 `TRUSTED_PROXY_CIDRS` 时不读取任何代理头（默认 fail closed）。

计数口径：进程内滑动窗口（单 worker 部署，够用且没有额外依赖）。
只吞掉超额请求，不影响其它路由。
"""

from __future__ import annotations

import ipaddress
import re
import threading
import time
from collections import deque
from typing import Callable, Iterable, Mapping, Sequence

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import ERROR_RATE_LIMITED, error_body

#: 受保护的模型接口。只匹配这几条，绝不把静态资源或普通读写算进额度。
MODEL_ROUTE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/outfits/generate$"),
    re.compile(r"^/api/advisor/suggestions$"),
    re.compile(r"^/api/photos/batches/[^/]+/detect$"),
)

RATE_LIMITED_BODY = error_body(
    ERROR_RATE_LIMITED, "请求过于频繁，请稍后再试"
)

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def _in_networks(value: str, networks: Sequence[Network]) -> bool:
    parsed = _parse_ip(value)
    if parsed is None:
        return False
    address = ipaddress.ip_address(parsed)
    return any(address in network for network in networks)


def resolve_client_ip(
    peer: str | None,
    forwarded_for: str | None,
    trusted: Sequence[Network],
) -> str:
    """返回用于限流的访客地址。

    - `peer` 是 TCP 对端地址（`scope["client"][0]`）。
    - 只有对端可信时才读取 `forwarded_for`。从右往左跳过可信代理，
      取**第一个不可信地址**：最右边的条目由离我们最近的可信代理写入，
      越往左伪造的风险越高。
    - 任何一条非法 IP 都会让整条代理头失效，回退到 TCP 对端。
    """
    fallback = peer or "unknown"
    if not trusted or not forwarded_for:
        return fallback
    if not _in_networks(fallback, trusted):
        return fallback

    hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    if not hops:
        return fallback
    parsed_hops = [_parse_ip(hop) for hop in hops]
    if any(hop is None for hop in parsed_hops):
        # 头里有垃圾：不猜测，直接用 TCP 对端。
        return fallback
    for hop in reversed(parsed_hops):
        assert hop is not None
        if not _in_networks(hop, trusted):
            return hop
    # 整条链都是代理：用最左侧地址（最接近真实访客的那个代理记录）。
    first = parsed_hops[0]
    return first if first is not None else fallback


class SlidingWindowLimiter:
    """进程内滑动窗口：每个 key 在 `window_seconds` 内最多 `limit` 次。"""

    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 0:
            raise ValueError("limit 不能为负数")
        if window_seconds <= 0:
            raise ValueError("window_seconds 必须为正数")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def window_seconds(self) -> float:
        return self._window

    def allow(self, key: str) -> bool:
        """记一次命中并返回是否放行。并发下用锁保证窗口一致。"""
        now = self._clock()
        with self._lock:
            queue = self._hits.get(key)
            if queue is None:
                queue = deque()
                self._hits[key] = queue
            while queue and now - queue[0] >= self._window:
                queue.popleft()
            if len(queue) >= self._limit:
                return False
            queue.append(now)
            # 顺手回收空队列，避免长期运行时字典无限增长。
            if len(self._hits) > 10000:
                for stale in [
                    name for name, pending in self._hits.items() if not pending
                ]:
                    del self._hits[stale]
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def is_model_route(path: str) -> bool:
    return any(pattern.match(path) for pattern in MODEL_ROUTE_PATTERNS)


class RateLimitMiddleware:
    """只对 `MODEL_ROUTE_PATTERNS` 生效的纯 ASGI 中间件。

    - 超限返回 429，错误体与项目其它错误一致；
    - 不读取请求体，不改变被放行请求的任何行为；
    - 非模型路由直接透传。
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        limiter: SlidingWindowLimiter,
        trusted_networks: Iterable[Network] = (),
        enabled: bool = True,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.trusted_networks = tuple(trusted_networks)
        self.enabled = enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            not self.enabled
            or scope["type"] != "http"
            or not is_model_route(scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        peer = (scope.get("client") or (None, 0))[0]
        visitor = resolve_client_ip(
            peer,
            headers.get("x-forwarded-for"),
            self.trusted_networks,
        )
        if not self.limiter.allow(visitor):
            await self._reject(send)
            return
        await self.app(scope, receive, send)

    async def _reject(self, send: Send) -> None:
        import json

        payload = json.dumps(RATE_LIMITED_BODY, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(payload)).encode("ascii")),
                    # 提示客户端等一个窗口再试。
                    (
                        b"retry-after",
                        str(int(self.limiter.window_seconds)).encode("ascii"),
                    ),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})


__all__ = [
    "MODEL_ROUTE_PATTERNS",
    "RateLimitMiddleware",
    "SlidingWindowLimiter",
    "is_model_route",
    "resolve_client_ip",
]
