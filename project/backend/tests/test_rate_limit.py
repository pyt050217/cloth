"""部署准备：模型接口按访客限流，以及不可信代理头不能绕过限流。

全部用纯 ASGI 应用与注入时钟，不连数据库、不访问网络。
"""

from __future__ import annotations

import ipaddress
import json

import pytest

from app.api.rate_limit import (
    RateLimitMiddleware,
    SlidingWindowLimiter,
    is_model_route,
    resolve_client_ip,
)
from app.main import create_app


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def _ok_app(scope, receive, send):
    await send(
        {"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]}
    )
    await send({"type": "http.response.body", "body": b"ok"})


class _Client:
    """极简 ASGI HTTP 客户端：只够验证状态码与 body。"""

    def __init__(self, app, *, client=("203.0.113.9", 1234)):
        self.app = app
        self.client = client

    def call(self, path, headers=None):
        import asyncio

        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
            "server": ("testserver", 80),
            "client": self.client,
        }
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        asyncio.run(self.app(scope, receive, send))
        status = next(m["status"] for m in sent if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return status, body


# ---- 路径匹配 ----


@pytest.mark.parametrize(
    "path",
    [
        "/api/outfits/generate",
        "/api/advisor/suggestions",
        "/api/photos/batches/abc-123/detect",
    ],
)
def test_model_routes_are_protected(path):
    assert is_model_route(path)


@pytest.mark.parametrize(
    "path",
    [
        "/api/health",
        "/api/garments",
        "/api/photos/batches",
        "/api/photos/batches/abc-123",
        "/assets/app.js",
        "/",
    ],
)
def test_other_routes_are_not_rate_limited(path):
    assert not is_model_route(path)


# ---- 窗口计数 ----


def test_limiter_allows_up_to_the_limit_then_rejects():
    clock = _Clock()
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60, clock=clock)

    assert [limiter.allow("1.2.3.4") for _ in range(3)] == [True, True, True]
    assert limiter.allow("1.2.3.4") is False


def test_window_slides_and_frees_capacity():
    clock = _Clock()
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=clock)

    limiter.allow("ip")
    limiter.allow("ip")
    assert limiter.allow("ip") is False

    clock.now += 61
    assert limiter.allow("ip") is True


def test_limits_are_per_visitor():
    clock = _Clock()
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60, clock=clock)

    assert limiter.allow("a") is True
    assert limiter.allow("b") is True
    assert limiter.allow("a") is False


def test_zero_limit_rejects_everything():
    limiter = SlidingWindowLimiter(limit=0, window_seconds=60)
    assert limiter.allow("ip") is False


def test_limiter_rejects_invalid_parameters():
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit=-1, window_seconds=60)
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit=1, window_seconds=0)


# ---- 客户端 IP 解析（不信任未经验证的 X-Forwarded-For）----

TRUSTED = (ipaddress.ip_network("10.0.0.0/8"),)


def test_xff_is_ignored_when_the_peer_is_not_a_trusted_proxy():
    ip = resolve_client_ip("203.0.113.9", "1.1.1.1", TRUSTED)
    assert ip == "203.0.113.9"


def test_xff_is_ignored_when_no_proxy_is_configured():
    ip = resolve_client_ip("10.0.0.1", "1.1.1.1", ())
    assert ip == "10.0.0.1"


def test_trusted_proxy_supplies_the_real_visitor_from_the_right():
    ip = resolve_client_ip("10.0.0.1", "198.51.100.7", TRUSTED)
    assert ip == "198.51.100.7"


def test_trusted_chain_skips_known_proxies():
    ip = resolve_client_ip("10.0.0.1", "198.51.100.7, 10.0.0.2", TRUSTED)
    assert ip == "198.51.100.7"


def test_garbage_in_xff_falls_back_to_the_peer():
    ip = resolve_client_ip("10.0.0.1", "not-an-ip, 198.51.100.7", TRUSTED)
    assert ip == "10.0.0.1"


def test_absent_peer_is_marked_unknown():
    assert resolve_client_ip(None, None, TRUSTED) == "unknown"


# ---- 中间件行为 ----


def test_middleware_returns_429_after_the_limit():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60, clock=_Clock())
    client = _Client(
        RateLimitMiddleware(_ok_app, limiter=limiter, trusted_networks=TRUSTED)
    )

    first, _ = client.call("/api/outfits/generate")
    second, body = client.call("/api/outfits/generate")

    assert first == 200
    assert second == 429
    assert json.loads(body)["error"] == "rate_limited"


def test_middleware_ignores_unprotected_routes():
    limiter = SlidingWindowLimiter(limit=0, window_seconds=60)
    client = _Client(RateLimitMiddleware(_ok_app, limiter=limiter))

    assert client.call("/api/health")[0] == 200
    assert client.call("/assets/x.js")[0] == 200


def test_forged_xff_from_an_untrusted_peer_cannot_bypass_the_limit():
    """同一个 TCP 对端伪造不同 XFF，仍然共用同一份额度。"""
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=_Clock())
    client = _Client(
        RateLimitMiddleware(_ok_app, limiter=limiter, trusted_networks=TRUSTED),
        client=("203.0.113.9", 1234),  # 不在可信网段里
    )

    assert client.call("/api/advisor/suggestions", {"X-Forwarded-For": "1.1.1.1"})[0] == 200
    assert client.call("/api/advisor/suggestions", {"X-Forwarded-For": "2.2.2.2"})[0] == 200
    assert client.call("/api/advisor/suggestions", {"X-Forwarded-For": "3.3.3.3"})[0] == 429


def test_different_trusted_visitors_get_separate_budgets():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60, clock=_Clock())
    app = RateLimitMiddleware(_ok_app, limiter=limiter, trusted_networks=TRUSTED)

    a = _Client(app, client=("10.0.0.1", 1))
    b = _Client(app, client=("10.0.0.1", 2))

    assert a.call("/api/outfits/generate", {"X-Forwarded-For": "198.51.100.1"})[0] == 200
    assert b.call("/api/outfits/generate", {"X-Forwarded-For": "198.51.100.2"})[0] == 200
    assert a.call("/api/outfits/generate", {"X-Forwarded-For": "198.51.100.1"})[0] == 429


# ---- 装配进真实应用 ----


def test_create_app_attaches_the_limiter_from_settings(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "7")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "30")
    app = create_app(weather_provider=lambda _l: None)

    limiter = app.state.rate_limiter
    assert limiter.limit == 7
    assert limiter.window_seconds == 30


def test_create_app_accepts_an_injected_limiter():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60)
    app = create_app(weather_provider=lambda _l: None, rate_limiter=limiter)

    assert app.state.rate_limiter is limiter
