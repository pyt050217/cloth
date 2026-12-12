"""穿搭生成路由（T2.5.4）：`POST /api/outfits/generate`。

调用链：
    认证 → 地点归属 → 候选衣物 → 天气（可降级）→ AiInput
    → Prompt → Client → Parser → compose_looks → 响应

**无副作用**：生成只返回候选，不写 `outfit_plans`、不写 `wear_events`、
不改衣物状态。MVD 第 260 行明确「输出不合格不落库」，而合格的结果也只是
供用户挑选——保存是另一个接口（`POST /api/outfits`，本期不实现）。

依赖注入：`app.state.ai_client` 与 `app.state.weather_provider` 可替换，
测试用 FakeClient + 假天气，生产用 DeepSeekClient + 真实天气。
"""

from __future__ import annotations

from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from app.ai.client import (
    ChatMessage,
    ChatRequest,
    Client,
    DeepSeekClient,
    InvalidResponse,
    ModelUnavailable,
)
from app.ai.compose import CandidateMismatch, ComposeResult, compose_looks
from app.ai.parser import LookOutputParser, OutputFormatError, ParsedOutput
from app.ai.prompt import SYSTEM_PROMPT, build_user_prompt
from app.ai.schemas import ACTIVITY_TAGS, AiCandidate, AiInput, AiWeather
from app.ai.weather_stub import Provider, WeatherResult
from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_MODEL_OUTPUT_INVALID,
    ERROR_MODEL_UNAVAILABLE,
    ERROR_NOT_FOUND,
    ERROR_VALIDATION,
    ApiError,
)
from app.core.candidates import build_candidate_set
from app.core.looks import LookViolation
from app.core.models import Garment, Location
from app.core.weather import ManualWeather, ManualWeatherError, parse_manual_weather
from app.db.garments import list_garments
from app.db.locations import get_location

router = APIRouter(prefix="/api/outfits", tags=["outfits"])


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _parse_request(payload: dict[str, Any]) -> tuple[str, str]:
    """校验请求体，返回 `(location_id, activity_tag)`。"""
    location_id = payload.get("location_id")
    activity_tag = payload.get("activity_tag")

    problems: dict[str, str] = {}
    if not isinstance(location_id, str) or not location_id.strip():
        problems["location_id"] = "location_id 必须是非空字符串"
    if activity_tag not in ACTIVITY_TAGS:
        problems["activity_tag"] = (
            f"activity_tag 只能是 {'/'.join(ACTIVITY_TAGS)}"
        )
    if problems:
        raise ApiError(
            ERROR_VALIDATION, "生成请求不符合要求", details={"invalid": problems}
        )
    return location_id.strip(), activity_tag


def _manual_weather(payload: dict[str, Any]) -> ManualWeather | None:
    """解析可选的手动天气；缺省返回 `None`（走自动天气）。

    手动天气优先于自动天气，且只作用于本次生成（不落库）。
    """
    if "manual_weather" not in payload or payload["manual_weather"] is None:
        return None
    try:
        return parse_manual_weather(payload["manual_weather"])
    except ManualWeatherError as exc:
        raise ApiError(
            ERROR_VALIDATION,
            "手动天气不符合要求",
            details={"invalid": {"manual_weather": str(exc)}},
        ) from None


def _load_location(conn, user_id: str, location_id: str) -> Location:
    location = get_location(conn, user_id=user_id, location_id=location_id)
    if location is None:
        # 别人的地点与不存在的地点统一 404，不泄露存在性。
        raise ApiError(ERROR_NOT_FOUND, "地点不存在")
    return location


def _normal_candidates(
    conn, user_id: str, location: Location
) -> tuple[Garment, ...]:
    """当前地点下的**正常候选**（可用衣物）。

    复用 `core.candidates.build_candidate_set`：过滤其他地点、未确认、
    已丢弃、已删除；待洗衣物单独列出、**不进**正常候选（D6）。
    """
    garments = list_garments(conn, user_id=user_id, location_id=location.id)
    return build_candidate_set(garments, location.id).normal


def _client(request: Request) -> Client:
    client = getattr(request.app.state, "ai_client", None)
    if client is None:
        # 未注入时按环境变量构建；缺配置会抛 SettingsError → 500 由上层兜底。
        from app.settings import load_deepseek_settings

        client = DeepSeekClient(settings=load_deepseek_settings())
        request.app.state.ai_client = client
    return client


def _weather(request: Request, location: Location) -> WeatherResult | None:
    provider: Provider | None = getattr(
        request.app.state, "weather_provider", None
    )
    if provider is None:
        return None
    return provider(location)


def _manual_weather_result(manual: ManualWeather) -> WeatherResult:
    """把手动天气转成与自动天气同构的 `WeatherResult`。

    可选字段缺失时沿用 `WeatherResult` 的零值占位，但 `source="manual"`
    明确标记来源；模型看到的仍是温度/体感/风/降水等同一组字段。
    """
    temperature = manual.temperature_c
    return WeatherResult(
        temperature_c=temperature,
        apparent_temperature_c=(
            temperature
            if manual.apparent_temperature_c is None
            else manual.apparent_temperature_c
        ),
        precipitation_mm=0.0
        if manual.precipitation_mm is None
        else manual.precipitation_mm,
        wind_speed_kmh=0.0
        if manual.wind_speed_kmh is None
        else manual.wind_speed_kmh,
        weather_code=manual.weather_code,
        temp_max_c=temperature,
        temp_min_c=temperature,
        precipitation_probability=0,
        source="manual",
        fetched_at=None,
    )


def _build_ai_input(
    candidates: tuple[Garment, ...],
    activity_tag: str,
    weather: WeatherResult | None,
) -> AiInput:
    return AiInput(
        candidates=tuple(AiCandidate.from_garment(g) for g in candidates),
        activity_tag=activity_tag,
        weather=None if weather is None else AiWeather.from_weather(weather),
    )


def _call_model(client: Client, ai_input: AiInput) -> str:
    request = ChatRequest(
        messages=(
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(role="user", content=build_user_prompt(ai_input)),
        ),
        json_object=True,
    )
    try:
        return client.complete(request).content
    except ModelUnavailable:
        raise ApiError(
            ERROR_MODEL_UNAVAILABLE, "穿搭生成暂不可用，请稍后重试"
        ) from None
    except InvalidResponse:
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "模型返回的内容不符合约定格式"
        ) from None


def _compose(content: str, ai_input: AiInput) -> ComposeResult:
    """解析 + 业务校验。任何不合规都映射为 502，且不返回部分结果。

    只捕获**明确的业务异常**：
    - `OutputFormatError`：模型返回的 JSON 结构不对；
    - `CandidateMismatch`：模型给了候选集之外的衣物；
    - `LookViolation`：Core 判定品类组合/数量/重复不合规。

    刻意**不**捕获裸 `ValueError` 或 `Exception`：那会把真正的编程错误
    伪装成"模型输出不合规"，让 bug 在上游问题里被埋掉。意外异常应当
    冒泡成 500，这样才能被发现。
    """
    try:
        parsed: ParsedOutput = LookOutputParser().parse(content)
    except OutputFormatError:
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "模型返回的内容不符合约定格式"
        ) from None

    try:
        return compose_looks(parsed, ai_input.candidates)
    except CandidateMismatch:
        # 越界 ID：整份拒绝（R2）。不回显具体 ID，避免泄露候选集内容。
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "模型给出的穿搭不合规，请重试"
        ) from None
    except LookViolation:
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "模型给出的穿搭不合规，请重试"
        ) from None


def _public_result(
    result: ComposeResult, weather: WeatherResult | None
) -> dict[str, Any]:
    return {
        "looks": [
            {
                "items": [
                    {
                        "garment_id": item.garment_id,
                        "category": str(item.category),
                    }
                    for item in look.items
                ],
                "reason": look.reason,
            }
            for look in result.looks
        ],
        "insufficient_note": result.insufficient_note,
        "weather": None if weather is None else weather.as_dict(),
    }


@router.post("/generate")
async def generate(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    location_id, activity_tag = _parse_request(payload)
    location = _load_location(conn, current.user.id, location_id)

    candidates = _normal_candidates(conn, current.user.id, location)
    # 手动天气优先于自动天气；手动数据只作用于本次生成，不落库。
    manual = _manual_weather(payload)
    weather = (
        _manual_weather_result(manual) if manual is not None else _weather(request, location)
    )
    ai_input = _build_ai_input(candidates, activity_tag, weather)

    content = _call_model(_client(request), ai_input)
    result = _compose(content, ai_input)

    return _public_result(result, weather)


__all__ = ["router"]
