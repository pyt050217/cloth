"""第六阶段：Qwen VisionClient（`app.ai.vision.client`）。

全部用注入的 mock transport，**不发真实网络请求**。
覆盖：OpenAI 兼容视觉请求结构、1–3 / 1–8 张限制、图片内联为 Data URL、
超时与重试口径、错误分类、密钥脱敏、FakeVisionClient、以及模块解耦。
"""

from __future__ import annotations

import ast
import base64
import json
import pathlib

import pytest

from app.ai.vision.client import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RETRY_ELAPSED_SECONDS,
    FakeVisionClient,
    QwenVisionClient,
    VisionRequest,
    describe_vision_env,
)
from app.ai.vision.errors import (
    InvalidVisionResponse,
    VisionRequestError,
    VisionUnavailable,
)
from app.ai.vision.schemas import VisionImage, VisionKind
from app.settings import SettingsError, VisionSettings, load_vision_settings

SETTINGS = VisionSettings(
    base_url="http://proxy.invalid:3000/v1",
    api_key="sk-vision-secret-value",
    model="qwen3.8-flash-next",
)

OK_BODY = {
    "id": "chatcmpl-v1",
    "model": "qwen3.8-flash-next",
    "choices": [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "content": '{"regions": []}',
            },
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 120, "completion_tokens": 40},
}

# 1x1 PNG（真实可解码，但客户端不负责解码，只要有字节即可）。
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class _Transport:
    def __init__(self, *, status=200, body=None, exc=None):
        self.status = status
        self.body = body if body is not None else json.dumps(OK_BODY)
        self.exc = exc
        self.calls: list[dict] = []

    def __call__(self, url, headers, payload, timeout):
        self.calls.append(
            {"url": url, "headers": headers, "payload": payload, "timeout": timeout}
        )
        if self.exc is not None:
            raise self.exc
        return self.status, self.body


def _image(mime="image/png", data=PNG_BYTES) -> VisionImage:
    return VisionImage(data=data, mime_type=mime)


def _request(
    kind=VisionKind.DAILY_PHOTO, count=1, images=None, *, json_object=True
) -> VisionRequest:
    return VisionRequest(
        kind=kind,
        images=tuple(images) if images is not None else tuple(_image() for _ in range(count)),
        json_object=json_object,
    )


def _client(transport, **overrides):
    kwargs = dict(settings=SETTINGS, transport=transport, sleep=lambda _s: None)
    kwargs.update(overrides)
    return QwenVisionClient(**kwargs)


# ---- 请求结构 ----


def test_request_goes_to_chat_completions_on_the_vision_base_url():
    transport = _Transport()
    _client(transport).detect(_request())

    assert transport.calls[0]["url"] == "http://proxy.invalid:3000/v1/chat/completions"


def test_authorization_uses_the_vision_key_only():
    transport = _Transport()
    _client(transport).detect(_request())

    headers = transport.calls[0]["headers"]
    assert headers["Authorization"] == "Bearer sk-vision-secret-value"
    assert headers["Content-Type"] == "application/json"


def test_model_comes_from_vision_settings_not_hardcoded():
    transport = _Transport()
    other = VisionSettings(
        base_url="http://proxy.invalid:3000/v1",
        api_key="sk-other",
        model="another-vision-model",
    )
    QwenVisionClient(settings=other, transport=transport, sleep=lambda _s: None).detect(
        _request()
    )

    assert transport.calls[0]["payload"]["model"] == "another-vision-model"


def test_messages_are_openai_compatible_and_images_are_inlined_as_data_urls():
    transport = _Transport()
    _client(transport).detect(_request(count=2))

    payload = transport.calls[0]["payload"]
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]

    parts = payload["messages"][1]["content"]
    assert parts[0]["type"] == "text"
    image_parts = [p for p in parts if p["type"] == "image_url"]
    assert len(image_parts) == 2
    for part in image_parts:
        url = part["image_url"]["url"]
        assert url.startswith("data:image/png;base64,")
        assert base64.b64decode(url.split(",", 1)[1]) == PNG_BYTES


def test_the_client_never_asks_the_server_to_fetch_an_external_url():
    transport = _Transport()
    _client(transport).detect(_request(count=3))

    payload = transport.calls[0]["payload"]
    image_urls = [
        part["image_url"]["url"]
        for part in payload["messages"][1]["content"]
        if part["type"] == "image_url"
    ]
    assert all(url.startswith("data:") for url in image_urls)


def test_json_object_mode_is_requested_by_default_and_can_be_turned_off():
    transport = _Transport()
    _client(transport).detect(_request())
    assert transport.calls[0]["payload"]["response_format"] == {"type": "json_object"}

    transport2 = _Transport()
    _client(transport2).detect(_request(json_object=False))
    assert "response_format" not in transport2.calls[0]["payload"]


def test_timeout_is_passed_through():
    transport = _Transport()
    _client(transport).detect(_request())

    assert transport.calls[0]["timeout"] == DEFAULT_TIMEOUT_SECONDS


def test_the_prompt_is_selected_by_kind():
    daily = _Transport()
    _client(daily).detect(_request(kind=VisionKind.DAILY_PHOTO))
    single = _Transport()
    _client(single).detect(_request(kind=VisionKind.SINGLE_GARMENT))

    daily_system = daily.calls[0]["payload"]["messages"][0]["content"]
    single_system = single.calls[0]["payload"]["messages"][0]["content"]
    assert daily_system != single_system


# ---- 3/4/18/19：图片数量限制 ----


@pytest.mark.parametrize("count", [1, 2, 3])
def test_single_garment_accepts_one_to_three_images(count):
    transport = _Transport()
    _client(transport).detect(_request(kind=VisionKind.SINGLE_GARMENT, count=count))

    image_parts = [
        p
        for p in transport.calls[0]["payload"]["messages"][1]["content"]
        if p["type"] == "image_url"
    ]
    assert len(image_parts) == count


@pytest.mark.parametrize("count", [1, 4, 8])
def test_daily_photo_accepts_up_to_eight_images(count):
    transport = _Transport()
    _client(transport).detect(_request(kind=VisionKind.DAILY_PHOTO, count=count))

    image_parts = [
        p
        for p in transport.calls[0]["payload"]["messages"][1]["content"]
        if p["type"] == "image_url"
    ]
    assert len(image_parts) == count


@pytest.mark.parametrize(
    "kind,count",
    [
        (VisionKind.SINGLE_GARMENT, 0),
        (VisionKind.SINGLE_GARMENT, 4),
        (VisionKind.DAILY_PHOTO, 0),
        (VisionKind.DAILY_PHOTO, 9),
    ],
)
def test_the_image_count_limit_is_enforced_before_any_network_call(kind, count):
    transport = _Transport()

    with pytest.raises(VisionRequestError):
        _client(transport).detect(_request(kind=kind, count=count))

    assert transport.calls == []


def test_a_non_image_request_object_is_rejected():
    with pytest.raises(VisionRequestError):
        VisionRequest(kind=VisionKind.DAILY_PHOTO, images=())


def _forge_request(kind, images):
    """绕过 dataclass 的构造校验，直接做一个非法请求，用于测试客户端自己的检查。

    正常路径已经在 `VisionRequest.__post_init__` 拦住了，但客户端不能只依赖
    调用方守规矩——如果以后有人用 `object.__new__` 或反序列化造出请求，
    `detect()` 仍然必须在发网络之前拒绝。
    """
    request = object.__new__(VisionRequest)
    object.__setattr__(request, "kind", kind)
    object.__setattr__(request, "images", images)
    object.__setattr__(request, "json_object", True)
    object.__setattr__(request, "max_tokens", None)
    object.__setattr__(request, "temperature", 0.0)
    return request


@pytest.mark.parametrize(
    "kind,count",
    [
        (VisionKind.SINGLE_GARMENT, 0),
        (VisionKind.SINGLE_GARMENT, 4),
        (VisionKind.DAILY_PHOTO, 0),
        (VisionKind.DAILY_PHOTO, 9),
    ],
)
def test_the_client_itself_rejects_bad_counts_before_any_network_call(kind, count):
    transport = _Transport()
    request = _forge_request(kind, tuple(_image() for _ in range(count)))

    with pytest.raises(VisionRequestError):
        _client(transport).detect(request)

    assert transport.calls == []


def test_the_fake_client_also_rejects_bad_counts_before_any_call():
    fake = FakeVisionClient()
    request = _forge_request(VisionKind.DAILY_PHOTO, tuple(_image() for _ in range(9)))

    with pytest.raises(VisionRequestError):
        fake.detect(request)

    assert fake.calls == 0

# ---- 图片大小防御 ----


def test_an_oversized_single_image_is_rejected_before_any_network_call():
    transport = _Transport()
    huge = _image(data=b"\x00" * (5 * 1024 * 1024 + 1))

    with pytest.raises(VisionRequestError):
        _client(transport).detect(_request(images=[huge]))

    assert transport.calls == []


def test_an_unsupported_mime_type_is_rejected_before_any_network_call():
    transport = _Transport()

    with pytest.raises(VisionRequestError):
        _client(transport).detect(_request(images=[_image(mime="image/gif")]))

    assert transport.calls == []


def test_a_total_payload_over_twenty_megabytes_is_rejected():
    # 每张 4 MB、共 6 张 = 24 MB：单张都没超，但合计超 20 MB。
    four_mb = _image(data=b"\x00" * (4 * 1024 * 1024))

    with pytest.raises(VisionRequestError) as exc:
        _request(kind=VisionKind.DAILY_PHOTO, images=[four_mb] * 6)

    assert "20 MB" in str(exc.value)


def test_a_total_payload_of_exactly_twenty_megabytes_is_allowed():
    # 5 张 × 4 MB = 20 MB，正好等于上限。单张 5 MB 与 8 张的限制都满足。
    four_mb = _image(data=b"\x00" * (4 * 1024 * 1024))

    request = _request(kind=VisionKind.DAILY_PHOTO, images=[four_mb] * 5)

    assert len(request.images) == 5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width": 1200.5, "height": 1600},
        {"width": "1200", "height": 1600},
        {"width": None, "height": 1600},
        {"width": 1200, "height": True},
    ],
)
def test_image_size_rejects_non_integers_with_a_vision_error(kwargs):
    from app.ai.vision.schemas import ImageSize

    with pytest.raises(VisionRequestError):
        ImageSize(**kwargs)


def test_image_size_requires_positive_dimensions():
    from app.ai.vision.schemas import ImageSize

    with pytest.raises(VisionRequestError):
        ImageSize(width=0, height=100)


# ---- 17：正常响应 ----


def test_a_successful_response_is_parsed_into_a_stable_structure():
    transport = _Transport()
    response = _client(transport).detect(_request())

    assert response.content == '{"regions": []}'
    assert response.model == "qwen3.8-flash-next"
    assert response.prompt_tokens == 120
    assert response.completion_tokens == 40
    assert response.elapsed_seconds >= 0


# ---- 20/21/22/23：错误与重试 ----


@pytest.mark.parametrize(
    "exc", [TimeoutError("timed out"), OSError("refused"), ConnectionError("reset")]
)
def test_transport_errors_are_retried_once_then_reported(exc):
    transport = _Transport(exc=exc)

    with pytest.raises(VisionUnavailable):
        _client(transport).detect(_request())

    assert len(transport.calls) == 2


@pytest.mark.parametrize("status", [429, 500, 501, 502, 503, 504, 507])
def test_retryable_statuses_are_retried_once(status):
    transport = _Transport(status=status, body="upstream error")

    with pytest.raises(VisionUnavailable):
        _client(transport).detect(_request())

    assert len(transport.calls) == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_non_retryable_statuses_fail_immediately(status):
    transport = _Transport(status=status, body='{"error": "nope"}')

    with pytest.raises(VisionUnavailable):
        _client(transport).detect(_request())

    assert len(transport.calls) == 1


def test_retry_budget_is_bounded_by_elapsed_time():
    readings = iter([0.0, 25.0, 25.0, 25.0])
    transport = _Transport(status=503, body="slow")

    with pytest.raises(VisionUnavailable):
        _client(transport, clock=lambda: next(readings, 25.0)).detect(_request())

    assert len(transport.calls) == 1
    assert MAX_RETRY_ELAPSED_SECONDS == 20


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
    response = _client(flaky).detect(_request())

    assert flaky.calls == 2
    assert response.content == '{"regions": []}'


# ---- 24：响应信封非法 ----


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
def test_bad_response_envelopes_are_rejected_without_retry(body):
    transport = _Transport(body=body)

    with pytest.raises(InvalidVisionResponse):
        _client(transport).detect(_request())

    assert len(transport.calls) == 1


# ---- 25：密钥边界 ----


def test_client_refuses_to_start_without_an_api_key():
    with pytest.raises(VisionUnavailable):
        QwenVisionClient(
            settings=VisionSettings(base_url="http://x/v1", api_key="", model="m"),
            transport=_Transport(),
            sleep=lambda _s: None,
        )


def test_api_key_never_appears_in_an_http_error():
    transport = _Transport(status=401, body=f"bad key: {SETTINGS.api_key}")

    with pytest.raises(VisionUnavailable) as exc:
        _client(transport).detect(_request())

    assert SETTINGS.api_key not in str(exc.value)


def test_api_key_never_appears_in_a_transport_exception():
    transport = _Transport(exc=OSError(f"failed with {SETTINGS.api_key}"))

    with pytest.raises(VisionUnavailable) as exc:
        _client(transport).detect(_request())

    assert SETTINGS.api_key not in str(exc.value)


def test_client_repr_hides_the_key():
    text = repr(_client(_Transport()))
    assert SETTINGS.api_key not in text
    assert "qwen3.8-flash-next" in text


# ---- FakeVisionClient ----


def test_fake_client_returns_a_preset_response_and_records_requests():
    fake = FakeVisionClient(content='{"regions": []}')
    request = _request()

    response = fake.detect(request)

    assert response.content == '{"regions": []}'
    assert fake.calls == 1
    assert fake.last_request == request


def test_fake_client_can_queue_a_sequence():
    fake = FakeVisionClient(responses=["a", "b"])
    assert fake.detect(_request()).content == "a"
    assert fake.detect(_request()).content == "b"


def test_fake_client_can_simulate_failures():
    with pytest.raises(VisionUnavailable):
        FakeVisionClient(raise_unavailable=VisionUnavailable("down")).detect(_request())
    with pytest.raises(InvalidVisionResponse):
        FakeVisionClient(raise_invalid=InvalidVisionResponse("bad")).detect(_request())


def test_the_fake_client_still_enforces_the_image_limits():
    fake = FakeVisionClient()

    with pytest.raises(VisionRequestError):
        fake.detect(_request(count=9))

    assert fake.calls == 0


# ---- 配置完整性检查 ----


def test_describe_vision_env_reports_set_and_missing_without_values():
    status = describe_vision_env(
        {
            "VISION_BASE_URL": "http://x/v1",
            "VISION_MODEL": "m",
            "DEEPSEEK_API_KEY": "fallback",
        }
    )

    assert status["VISION_BASE_URL"] is True
    assert status["VISION_MODEL"] is True
    # API Key 为空但存在可回退的 DEEPSEEK_API_KEY：视为可用。
    assert status["VISION_API_KEY"] is True
    assert "fallback" not in json.dumps(status)


def test_describe_vision_env_flags_a_truly_missing_key():
    status = describe_vision_env({"VISION_BASE_URL": "http://x/v1", "VISION_MODEL": "m"})

    assert status["VISION_API_KEY"] is False


def test_a_missing_vision_variable_raises_naming_it_and_never_builds_a_client():
    with pytest.raises(SettingsError) as exc:
        load_vision_settings(env={"VISION_API_KEY": "k"})

    message = str(exc.value)
    assert "VISION_BASE_URL" in message
    assert "k" not in message


@pytest.mark.parametrize("missing", ["VISION_BASE_URL", "VISION_MODEL"])
def test_missing_configuration_means_no_client_and_no_request(missing):
    env = {
        "VISION_BASE_URL": "http://x/v1",
        "VISION_API_KEY": "k",
        "VISION_MODEL": "m",
    }
    del env[missing]
    transport = _Transport()

    # 配置缺失时根本拿不到 settings，所以也无法构造客户端、无法发请求。
    with pytest.raises(SettingsError):
        settings = load_vision_settings(env=env)
        QwenVisionClient(settings=settings, transport=transport, sleep=lambda _s: None)

    assert transport.calls == []


# ---- 解耦 ----


@pytest.mark.parametrize("module", ["client.py", "parser.py", "schemas.py", "prompt.py"])
def test_vision_modules_do_not_import_web_or_database_layers(module):
    path = pathlib.Path(__file__).resolve().parents[1] / "src" / "app" / "ai" / "vision" / module
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    forbidden = ("fastapi", "starlette", "psycopg", "app.db", "app.api", "app.core", "PIL")
    for name in imported:
        assert not name.startswith(forbidden), (
            f"ai/vision/{module} 不应依赖 {name}：视觉链路必须与 Web/DB/业务/图像库解耦"
        )


# ---- 提示词携带服务端图片尺寸 ----


def test_user_message_states_the_server_known_pixel_sizes():
    """模型看不到精确像素；不告诉它尺寸就会给出越界坐标（真实观察到的回归）。"""
    transport = _Transport()
    request = _request(kind=VisionKind.SINGLE_GARMENT, count=1)
    sized = request.__class__(
        kind=request.kind, images=request.images, sizes=((1024, 768),)
    )

    _client(transport).detect(sized)

    user_text = transport.calls[0]["payload"]["messages"][1]["content"][0]["text"]
    assert "1024×768" in user_text


def test_user_message_omits_sizes_when_unknown():
    transport = _Transport()

    _client(transport).detect(_request(kind=VisionKind.SINGLE_GARMENT, count=1))

    user_text = transport.calls[0]["payload"]["messages"][1]["content"][0]["text"]
    assert "像素尺寸" not in user_text


# ---- 第二轮：日常照片提示词强调多衣物 ----


def test_daily_prompt_forbids_treating_a_whole_outfit_as_one_garment():
    from app.ai.vision.prompt import SYSTEM_PROMPTS

    daily = SYSTEM_PROMPTS[VisionKind.DAILY_PHOTO]
    assert "不要把一整套穿搭当成一件衣物" in daily
    assert "多个同类衣物" in daily
