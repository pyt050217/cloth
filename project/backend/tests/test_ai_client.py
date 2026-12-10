"""T2.5.1：DeepSeek 传输层（`app.ai.client`）。

全部使用注入的 fake transport，**不发真实网络请求**。
覆盖：请求构造、认证头、超时、HTTP 错误分类、非法 JSON、缺字段、
密钥不泄漏、以及「客户端与 FastAPI / PostgreSQL / Core 解耦」。
"""

from __future__ import annotations

import ast
import json
import pathlib
import time

import pytest

from app.ai.client import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RETRY_ELAPSED_SECONDS,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    DeepSeekClient,
    FakeClient,
    InvalidResponse,
    ModelUnavailable,
)
from app.settings import DeepSeekSettings, SettingsError, load_deepseek_settings

SETTINGS = DeepSeekSettings(
    base_url="http://proxy.invalid:3000/v1",
    api_key="sk-test-secret-value",
    model="deepseek-v4.1-flash",
)

OK_BODY = {
    "id": "chatcmpl-1",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": '{"looks": []}'},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 11, "completion_tokens": 7},
}


class _Transport:
    """记录调用并返回预设响应的假传输层。"""

    def __init__(self, *, status=200, body=None, exc=None, delay=0.0):
        self.status = status
        self.body = body if body is not None else json.dumps(OK_BODY)
        self.exc = exc
        self.delay = delay
        self.calls: list[dict] = []

    def __call__(self, url, headers, payload, timeout):
        self.calls.append(
            {"url": url, "headers": headers, "payload": payload, "timeout": timeout}
        )
        if self.delay:
            time.sleep(self.delay)
        if self.exc is not None:
            raise self.exc
        return self.status, self.body


def _client(transport, **overrides):
    kwargs = dict(settings=SETTINGS, transport=transport, sleep=lambda _s: None)
    kwargs.update(overrides)
    return DeepSeekClient(**kwargs)


def _request(**overrides) -> ChatRequest:
    payload = dict(
        messages=(ChatMessage(role="user", content="hi"),),
        json_object=True,
    )
    payload.update(overrides)
    return ChatRequest(**payload)


# ---- 1/2/3/4：正常请求的构造 ----


def test_happy_path_returns_a_stable_structure():
    transport = _Transport()
    response = _client(transport).complete(_request())

    assert isinstance(response, ChatResponse)
    assert response.content == '{"looks": []}'
    assert response.model == "deepseek-v4.1-flash"
    assert response.prompt_tokens == 11
    assert response.completion_tokens == 7
    assert response.elapsed_seconds >= 0


def test_request_goes_to_chat_completions_on_the_configured_base_url():
    transport = _Transport()
    _client(transport).complete(_request())

    assert transport.calls[0]["url"] == "http://proxy.invalid:3000/v1/chat/completions"


def test_authorization_uses_a_bearer_token():
    transport = _Transport()
    _client(transport).complete(_request())

    headers = transport.calls[0]["headers"]
    assert headers["Authorization"] == "Bearer sk-test-secret-value"
    assert headers["Content-Type"] == "application/json"


def test_model_comes_from_settings_not_hardcoded():
    transport = _Transport()
    other = DeepSeekSettings(
        base_url="http://proxy.invalid:3000/v1",
        api_key="sk-other",
        model="some-other-model",
    )
    DeepSeekClient(settings=other, transport=transport, sleep=lambda _s: None).complete(
        _request()
    )

    assert transport.calls[0]["payload"]["model"] == "some-other-model"


def test_request_body_is_openai_compatible():
    transport = _Transport()
    _client(transport).complete(_request())

    payload = transport.calls[0]["payload"]
    assert payload["messages"] == [{"role": "user", "content": "hi"}]
    assert payload["chat_template_kwargs"] == {"thinking": False}
    assert payload["response_format"] == {"type": "json_object"}
    assert "temperature" in payload


def test_json_object_mode_can_be_turned_off():
    transport = _Transport()
    _client(transport).complete(_request(json_object=False))

    assert "response_format" not in transport.calls[0]["payload"]


def test_timeout_is_passed_through():
    transport = _Transport()
    _client(transport).complete(_request())

    assert transport.calls[0]["timeout"] == DEFAULT_TIMEOUT_SECONDS


# ---- 5：超时与网络错误 ----


@pytest.mark.parametrize(
    "exc",
    [
        TimeoutError("timed out"),
        OSError("connection refused"),
        ConnectionError("reset"),
    ],
)
def test_transport_errors_are_retried_once_then_reported(exc):
    transport = _Transport(exc=exc)

    with pytest.raises(ModelUnavailable):
        _client(transport).complete(_request())

    assert len(transport.calls) == 2, "仅重试 1 次"


def test_a_transient_failure_then_success_is_retried():
    class _Flaky:
        def __init__(self):
            self.calls = 0

        def __call__(self, url, headers, payload, timeout):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("slow")
            return 200, json.dumps(OK_BODY)

    flaky = _Flaky()
    response = _client(flaky).complete(_request())

    assert flaky.calls == 2
    assert response.content == '{"looks": []}'


# ---- 6/7/8：HTTP 状态码 ----


@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_retryable_statuses_are_retried_once(status):
    transport = _Transport(status=status, body="upstream error")

    with pytest.raises(ModelUnavailable):
        _client(transport).complete(_request())

    assert len(transport.calls) == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_non_retryable_statuses_fail_immediately(status):
    transport = _Transport(status=status, body='{"error": "nope"}')

    with pytest.raises(ModelUnavailable):
        _client(transport).complete(_request())

    assert len(transport.calls) == 1


def test_retry_budget_is_bounded_by_elapsed_time():
    """累计超过 20 秒就不再重试。

    第一次读时刻作为起点，第二次读到 25 秒，说明已超预算。
    """
    readings = iter([0.0, 25.0, 25.0, 25.0])
    transport = _Transport(status=503, body="slow")

    with pytest.raises(ModelUnavailable):
        _client(transport, clock=lambda: next(readings, 25.0)).complete(_request())

    assert len(transport.calls) == 1
    assert MAX_RETRY_ELAPSED_SECONDS == 20


# ---- 9/10：响应体问题 ----


@pytest.mark.parametrize(
    "body",
    [
        "not json at all",
        "[]",
        "null",
        '"a string"',
        "{}",
        '{"choices": []}',
        '{"choices": [{}]}',
        '{"choices": [{"message": {}}]}',
        '{"choices": [{"message": {"content": 42}}]}',
    ],
)
def test_bad_response_bodies_are_rejected_as_invalid_response(body):
    transport = _Transport(body=body)

    with pytest.raises(InvalidResponse):
        _client(transport).complete(_request())

    assert len(transport.calls) == 1, "响应体问题不应重试"


def test_missing_usage_is_tolerated_but_reported_as_none():
    body = {
        "choices": [{"message": {"role": "assistant", "content": "{}"}}],
    }
    transport = _Transport(body=json.dumps(body))

    response = _client(transport).complete(_request())

    assert response.prompt_tokens is None
    assert response.completion_tokens is None


# ---- 11/12/13：密钥边界 ----


def test_missing_api_key_is_a_settings_error():
    with pytest.raises(SettingsError):
        load_deepseek_settings(
            env={
                "DEEPSEEK_BASE_URL": "http://x/v1",
                "DEEPSEEK_API_KEY": "",
                "DEEPSEEK_MODEL": "m",
            }
        )


def test_client_refuses_to_start_without_an_api_key():
    with pytest.raises(ModelUnavailable):
        DeepSeekClient(
            settings=DeepSeekSettings(base_url="http://x/v1", api_key="", model="m"),
            transport=_Transport(),
            sleep=lambda _s: None,
        )


def test_api_key_never_appears_in_exception_text():
    transport = _Transport(status=401, body=f"bad key: {SETTINGS.api_key}")

    with pytest.raises(ModelUnavailable) as exc:
        _client(transport).complete(_request())

    assert SETTINGS.api_key not in str(exc.value)


def test_api_key_never_appears_in_a_transport_exception():
    transport = _Transport(exc=OSError(f"failed with {SETTINGS.api_key}"))

    with pytest.raises(ModelUnavailable) as exc:
        _client(transport).complete(_request())

    assert SETTINGS.api_key not in str(exc.value)


def test_client_repr_hides_the_key():
    transport = _Transport()
    text = repr(_client(transport))
    assert SETTINGS.api_key not in text


# ---- 14/15：FakeClient ----


def test_fake_client_returns_a_preset_response():
    fake = FakeClient(content='{"looks":[1]}')

    response = fake.complete(_request())

    assert response.content == '{"looks":[1]}'
    assert fake.calls == 1


def test_fake_client_records_inputs():
    fake = FakeClient(content="{}")
    request = _request()

    fake.complete(request)

    assert fake.last_request == request
    assert fake.requests == [request]


def test_fake_client_can_preset_an_empty_response():
    fake = FakeClient(content="")

    assert fake.complete(_request()).content == ""


def test_fake_client_can_preset_an_invalid_response():
    fake = FakeClient(raise_invalid=InvalidResponse("bad shape"))

    with pytest.raises(InvalidResponse):
        fake.complete(_request())


def test_fake_client_can_simulate_a_network_failure():
    fake = FakeClient(raise_unavailable=ModelUnavailable("down"))

    with pytest.raises(ModelUnavailable):
        fake.complete(_request())


def test_fake_client_can_queue_a_sequence():
    fake = FakeClient(responses=["a", "b"])
    assert fake.complete(_request()).content == "a"
    assert fake.complete(_request()).content == "b"


# ---- 16/17：解耦 ----


def test_client_module_does_not_import_fastapi_or_database_layers():
    """`app.ai.client` 必须与 Web 框架、数据库、core 业务规则解耦。"""
    source = pathlib.Path("src/app/ai/client.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    forbidden = (
        "fastapi",
        "starlette",
        "psycopg",
        "app.db",
        "app.api",
        "app.core",
    )
    for module in imported:
        assert not module.startswith(forbidden), (
            f"ai.client 不应依赖 {module}：AI 传输层必须与 Web/DB/core 解耦"
        )
