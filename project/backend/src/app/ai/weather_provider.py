"""生产用天气 provider：把 `api/weather.py` 的真实抓取接到生成接口。

`api/outfits.py` 只接受 `(Location) -> WeatherResult | None` 的注入点。
本模块负责把「真实 Open-Meteo 抓取」适配成那个签名，并保证：

- 地点没有坐标 → 返回 `None`（生成照常进行，只是没有天气；AC-14）；
- 上游不可用 / 数据不可信 → 返回 `None`，**不编造任何天气值**；
- 有坐标时使用与 `GET /api/locations/{id}/weather` 同一套抓取与解析函数，
  不复制一份口径；
- 结果带上 `fetched_at`，让推荐页能显示「最近更新时间」。

缓存说明：生成接口希望「推荐页刚取到的天气」能被复用，而不是再打一次
上游。`open_meteo_provider` 本身按 `(latitude, longitude)` 使用一个进程内
缓存（30 分钟），与 `api/weather.py` 的 `WeatherCache` 口径一致；两者
键空间不同（页面缓存按 user+坐标，provider 只按坐标），但都是「短时间内
不重复请求上游」。失败结果不进缓存。
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone

from app.ai.weather_stub import WeatherResult
from app.api.weather import WeatherUnavailable, fetch_weather
from app.core.models import Location

#: 与 `api/weather.py` 一致的 30 分钟 TTL。
CACHE_TTL_SECONDS = 30 * 60
#: 缓存最多保留多少个坐标，防止长时间运行无限增长。
CACHE_MAX_ENTRIES = 256

_lock = threading.Lock()
_entries: "OrderedDict[tuple[float, float], tuple[float, WeatherResult]]" = (
    OrderedDict()
)


def _cached(
    latitude: float, longitude: float
) -> WeatherResult:
    key = (round(float(latitude), 4), round(float(longitude), 4))
    now = time.monotonic()
    with _lock:
        hit = _entries.get(key)
        if hit is not None and hit[0] > now:
            _entries.move_to_end(key)
            return hit[1]

    weather = fetch_weather(latitude, longitude)
    result = WeatherResult.from_weather(
        weather,
        source="open-meteo",
        fetched_at=datetime.now(timezone.utc).isoformat(),
    )
    with _lock:
        _entries[key] = (now + CACHE_TTL_SECONDS, result)
        _entries.move_to_end(key)
        while len(_entries) > CACHE_MAX_ENTRIES:
            _entries.popitem(last=False)
    return result


def open_meteo_provider(location: Location) -> WeatherResult | None:
    """按地点坐标抓取真实天气；不可用或缺坐标时返回 `None`。"""
    if not location.has_weather_coordinates:
        return None
    assert location.latitude is not None and location.longitude is not None
    try:
        return _cached(location.latitude, location.longitude)
    except WeatherUnavailable:
        return None


def clear_cache() -> None:
    """清空进程内缓存（测试用）。"""
    with _lock:
        _entries.clear()


__all__ = ["CACHE_MAX_ENTRIES", "CACHE_TTL_SECONDS", "clear_cache", "open_meteo_provider"]
