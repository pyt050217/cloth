"""生产用天气 provider：把 `api/weather.py` 的真实抓取接到生成接口。

`api/outfits.py` 只接受 `(Location) -> WeatherResult | None` 的注入点。
本模块负责把「真实 Open-Meteo 抓取」适配成那个签名，并保证：

- 地点没有坐标 → 返回 `None`（生成照常进行，只是没有天气；AC-14）；
- 上游不可用 / 数据不可信 → 返回 `None`，**不编造任何天气值**；
- 有坐标时使用与 `GET /api/locations/{id}/weather` 同一套抓取与解析函数，
  不复制一份口径。

注意：这里的 provider 不经过 `WeatherCache`。缓存绑定在 `app.state` 与
HTTP 路由上，而生成接口在一次请求内只取一次天气；30 分钟缓存服务于
天气页面的重复读取，不改变「失败即降级」的语义。需要共享缓存时由
调用方注入自己的 provider（测试正是这么做的）。
"""

from __future__ import annotations

from app.ai.weather_stub import WeatherResult
from app.api.weather import WeatherUnavailable, fetch_weather
from app.core.models import Location


def open_meteo_provider(location: Location) -> WeatherResult | None:
    """按地点坐标抓取真实天气；不可用或缺坐标时返回 `None`。"""
    if not location.has_weather_coordinates:
        return None
    assert location.latitude is not None and location.longitude is not None
    try:
        weather = fetch_weather(location.latitude, location.longitude)
    except WeatherUnavailable:
        return None
    return WeatherResult.from_weather(weather)


__all__ = ["open_meteo_provider"]
