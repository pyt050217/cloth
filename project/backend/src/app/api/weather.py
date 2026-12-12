"""天气：解析 → 抓取 → 按用户缓存 → 路由（W2–W5）。

口径（项目负责人 2026-12-10 修订）：
- 缓存键是 `(user_id, latitude, longitude)`；不同用户即使坐标相同也不共享，
  以符合 MVD §10「不做天气共享缓存」。
- 30 分钟 TTL；响应必须带 `fetched_at`，过期不返回，满足 AC-14
  「不得把过期缓存伪装成实时数据」。
- 上游失败抛 `WeatherUnavailable` → 503，**不编造任何天气值**。
- 网络层用标准库 `urllib`：`httpx` 在 pyproject 里属 dev 依赖，
  生产代码导入它会把 dev 依赖变成运行时依赖。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

import psycopg
from fastapi import APIRouter, Depends, Request

from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_NOT_FOUND,
    ERROR_VALIDATION,
    ERROR_WEATHER_UNAVAILABLE,
    ApiError,
)
from app.core.models import Weather
from app.db.locations import get_location

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_SOURCE = "open-meteo"
REQUEST_TIMEOUT_SECONDS = 10.0
DEFAULT_TTL_SECONDS = 30 * 60

CURRENT_FIELDS = (
    "temperature_2m",
    "apparent_temperature",
    "precipitation",
    "wind_speed_10m",
    "weather_code",
)
DAILY_FIELDS = (
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_probability_max",
)


class WeatherUnavailable(RuntimeError):
    """上游不可用或返回了不可信的数据。消息不含坐标与 URL。"""


@dataclass(frozen=True)
class FetchedWeather:
    """缓存条目：天气本身 + 抓取时间（AC-14 要求它对用户可见）。"""

    weather: Weather
    fetched_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "temperature_c": self.weather.temperature_c,
            "apparent_temperature_c": self.weather.apparent_temperature_c,
            "precipitation_mm": self.weather.precipitation_mm,
            "wind_speed_kmh": self.weather.wind_speed_kmh,
            "weather_code": self.weather.weather_code,
            "temp_max_c": self.weather.temp_max_c,
            "temp_min_c": self.weather.temp_min_c,
            "precipitation_probability": self.weather.precipitation_probability,
            "source": OPEN_METEO_SOURCE,
            "fetched_at": self.fetched_at.isoformat(),
        }


# ---- W2：解析 ----


def _pick(mapping: Mapping[str, Any], key: str, where: str) -> Any:
    if not isinstance(mapping, Mapping) or key not in mapping:
        raise WeatherUnavailable(f"天气数据缺少 {where}.{key}")
    return mapping[key]


def _as_float(value: Any, where: str) -> float:
    """只接受真数字；字符串与布尔一律拒绝（布尔是 int 的子类，要单独挡）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherUnavailable(f"天气字段 {where} 不是数字")
    return float(value)


def _first(daily: Mapping[str, Any], key: str) -> Any:
    values = _pick(daily, key, "daily")
    if not isinstance(values, list) or not values:
        raise WeatherUnavailable(f"天气字段 daily.{key} 不是非空数组")
    return values[0]


def parse_open_meteo(payload: Any) -> Weather:
    """把 Open-Meteo 响应转成统一结构。

    缺字段或类型不对一律抛 `WeatherUnavailable`：**绝不填默认值**，
    否则等于替上游编造天气（PRD AC-14）。
    """
    if not isinstance(payload, Mapping):
        raise WeatherUnavailable("天气响应不是 JSON 对象")

    current = _pick(payload, "current", "响应")
    daily = _pick(payload, "daily", "响应")
    if not isinstance(current, Mapping):
        raise WeatherUnavailable("天气响应缺少 current 对象")
    if not isinstance(daily, Mapping):
        raise WeatherUnavailable("天气响应缺少 daily 对象")

    weather_code_raw = _pick(current, "weather_code", "current")
    if isinstance(weather_code_raw, bool) or not isinstance(weather_code_raw, int):
        raise WeatherUnavailable("天气字段 current.weather_code 不是整数")

    probability_raw = _first(daily, "precipitation_probability_max")
    if isinstance(probability_raw, bool) or not isinstance(
        probability_raw, (int, float)
    ):
        raise WeatherUnavailable(
            "天气字段 daily.precipitation_probability_max 不是数字"
        )

    return Weather(
        temperature_c=_as_float(_pick(current, "temperature_2m", "current"), "current.temperature_2m"),
        apparent_temperature_c=_as_float(
            _pick(current, "apparent_temperature", "current"),
            "current.apparent_temperature",
        ),
        precipitation_mm=_as_float(
            _pick(current, "precipitation", "current"), "current.precipitation"
        ),
        wind_speed_kmh=_as_float(
            _pick(current, "wind_speed_10m", "current"), "current.wind_speed_10m"
        ),
        weather_code=int(weather_code_raw),
        temp_max_c=_as_float(_first(daily, "temperature_2m_max"), "daily.temperature_2m_max"),
        temp_min_c=_as_float(_first(daily, "temperature_2m_min"), "daily.temperature_2m_min"),
        precipitation_probability=int(probability_raw),
    )


# ---- W3：抓取 ----


HttpGet = Callable[[str, float], Any]


def _default_http_get(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url, headers={"User-Agent": "ai-wardrobe/0.1"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def build_url(latitude: float, longitude: float) -> str:
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": ",".join(CURRENT_FIELDS),
            "daily": ",".join(DAILY_FIELDS),
            "timezone": "Asia/Shanghai",
            "forecast_days": 1,
        }
    )
    return f"{OPEN_METEO_URL}?{query}"


def fetch_weather(
    latitude: float,
    longitude: float,
    *,
    http_get: HttpGet | None = None,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> Weather:
    """按坐标抓一次真实天气。任何异常都收敛成 `WeatherUnavailable`。"""
    getter = http_get or _default_http_get
    url = build_url(latitude, longitude)
    try:
        payload = getter(url, timeout)
    except Exception as exc:  # noqa: BLE001 - 统一收敛，且不把 URL 带进消息
        raise WeatherUnavailable("天气服务不可用，请稍后重试") from exc
    return parse_open_meteo(payload)


# ---- W4：按用户缓存 ----


@dataclass
class _Entry:
    value: FetchedWeather
    expires_at: float


@dataclass
class WeatherCache:
    """进程内缓存，键为 `(user_id, latitude, longitude)`。

    同键并发用 single-flight 合并：只有一个线程真正请求上游，其余等它的结果，
    避免同一用户连点几次就打出多次上游请求。失败的请求不留缓存。
    """

    ttl_seconds: float = DEFAULT_TTL_SECONDS
    clock: Callable[[], float] = time.monotonic
    _entries: dict[tuple[str, float, float], _Entry] = field(default_factory=dict)
    _inflight: dict[tuple[str, float, float], threading.Lock] = field(
        default_factory=dict
    )
    _guard: threading.Lock = field(default_factory=threading.Lock)

    def _lock_for(self, key: tuple[str, float, float]) -> threading.Lock:
        with self._guard:
            lock = self._inflight.get(key)
            if lock is None:
                lock = threading.Lock()
                self._inflight[key] = lock
            return lock

    def get(
        self,
        user_id: str,
        latitude: float,
        longitude: float,
        *,
        fetcher: Callable[[float, float], Weather],
    ) -> FetchedWeather:
        key = (user_id, float(latitude), float(longitude))

        cached = self._lookup(key)
        if cached is not None:
            return cached

        lock = self._lock_for(key)
        with lock:
            # 等锁期间可能已经有人填好了，再查一次避免重复请求。
            cached = self._lookup(key)
            if cached is not None:
                return cached

            weather = fetcher(latitude, longitude)
            entry = _Entry(
                value=FetchedWeather(
                    weather=weather, fetched_at=datetime.now(timezone.utc)
                ),
                expires_at=self.clock() + self.ttl_seconds,
            )
            with self._guard:
                self._entries[key] = entry
            return entry.value

    def _lookup(self, key: tuple[str, float, float]) -> FetchedWeather | None:
        with self._guard:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= self.clock():
                del self._entries[key]
                return None
            return entry.value

    def clear(self) -> None:
        with self._guard:
            self._entries.clear()


# ---- W5：路由 ----

router = APIRouter(prefix="/api/locations", tags=["weather"])


def _cache(request: Request) -> WeatherCache:
    cache = getattr(request.app.state, "weather_cache", None)
    if cache is None:
        cache = WeatherCache()
        request.app.state.weather_cache = cache
    return cache


def _fetcher(request: Request) -> Callable[[float, float], Weather]:
    fetcher = getattr(request.app.state, "weather_fetcher", None)
    return fetch_weather if fetcher is None else fetcher


@router.get("/{location_id}/weather")
def location_weather(
    location_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    location = get_location(
        conn, user_id=current.user.id, location_id=location_id
    )
    if location is None:
        raise ApiError(ERROR_NOT_FOUND, "地点不存在")

    if not location.has_weather_coordinates:
        raise ApiError(
            ERROR_VALIDATION,
            "该地点未关联城市/坐标，无法获取天气",
            details={"missing": ["latitude", "longitude"]},
        )

    assert location.latitude is not None and location.longitude is not None
    try:
        fetched = _cache(request).get(
            current.user.id,
            location.latitude,
            location.longitude,
            fetcher=lambda lat, lng: _fetcher(request)(lat, lng),
        )
    except WeatherUnavailable:
        raise ApiError(
            ERROR_WEATHER_UNAVAILABLE, "天气服务不可用，请稍后重试"
        ) from None

    return {"weather": fetched.as_dict()}


#: 「使用当前位置」只做一次性查询，不落库。用 POST 把坐标放进请求体，
#: 避免经纬度出现在 URL 历史里（与 D4「不把坐标写日志」一致）。
@router.post("/by-coordinates/weather")
async def coordinate_weather(
    request: Request,
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    """按浏览器提供的坐标临时取一次天气；**不写入任何地点行**。

    用户拒绝定位 / 坐标非法 / 上游失败都有明确错误，不伪造天气。
    """
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")

    latitude = body.get("latitude")
    longitude = body.get("longitude")
    problems: dict[str, str] = {}
    if isinstance(latitude, bool) or not isinstance(latitude, (int, float)):
        problems["latitude"] = "latitude 必须是数字"
    if isinstance(longitude, bool) or not isinstance(longitude, (int, float)):
        problems["longitude"] = "longitude 必须是数字"
    if not problems:
        if not -90 <= float(latitude) <= 90:
            problems["latitude"] = "latitude 必须在 -90–90 之间"
        if not -180 <= float(longitude) <= 180:
            problems["longitude"] = "longitude 必须在 -180–180 之间"
    if problems:
        raise ApiError(
            ERROR_VALIDATION, "坐标不符合要求", details={"invalid": problems}
        )

    try:
        fetched = _cache(request).get(
            current.user.id,
            float(latitude),
            float(longitude),
            fetcher=lambda lat, lng: _fetcher(request)(lat, lng),
        )
    except WeatherUnavailable:
        raise ApiError(
            ERROR_WEATHER_UNAVAILABLE, "天气服务不可用，请稍后重试"
        ) from None

    return {
        "weather": fetched.as_dict(),
        "coordinates": {"latitude": float(latitude), "longitude": float(longitude)},
    }


__all__ = [
    "WeatherCache",
    "WeatherUnavailable",
    "build_url",
    "fetch_weather",
    "parse_open_meteo",
    "router",
]
