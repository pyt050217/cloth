"""天气结果的最小适配层（T2.5.4）。

`api/weather.py` 的天气获取是绑定在 HTTP 路由上的（从 `request.app.state`
取缓存与 fetcher）。生成接口需要在**路由内部**复用同一套缓存与降级逻辑，
又不该依赖一个 `Request` 对象去偷 `app.state`。

这里放一个极薄的抽象：
- `WeatherResult`：生成接口需要的天气字段（是 `core.models.Weather` 的子集
  视图，避免 API 层到处 import core 结构）；
- `WeatherProvider`：`(Location) -> WeatherResult | None` 的协议。

**失败即 `None`**：天气不可用不构成生成失败（AC-14）。真正的取值由
`api/outfits.py` 注入，测试可替换。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol

from app.core.models import Location


@dataclass(frozen=True)
class WeatherResult:
    """生成接口关心的天气摘要。字段与 MVD §8.1 白名单一致。"""

    temperature_c: float
    apparent_temperature_c: float = 0.0
    precipitation_mm: float = 0.0
    wind_speed_kmh: float = 0.0
    weather_code: int = 0
    temp_max_c: float = 0.0
    temp_min_c: float = 0.0
    precipitation_probability: int = 0
    #: 数据来源：`open-meteo` 为自动抓取；`manual` 为用户本次手动输入。
    source: str = "open-meteo"
    #: 抓取时间（自动天气才有；手动输入没有抓取时间）。
    fetched_at: str | None = None

    @classmethod
    def from_weather(
        cls,
        weather: Any,
        *,
        source: str = "open-meteo",
        fetched_at: str | None = None,
    ) -> "WeatherResult":
        return cls(
            temperature_c=float(weather.temperature_c),
            apparent_temperature_c=float(weather.apparent_temperature_c),
            precipitation_mm=float(weather.precipitation_mm),
            wind_speed_kmh=float(weather.wind_speed_kmh),
            weather_code=int(weather.weather_code),
            temp_max_c=float(weather.temp_max_c),
            temp_min_c=float(weather.temp_min_c),
            precipitation_probability=int(weather.precipitation_probability),
            source=source,
            fetched_at=fetched_at,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "temperature_c": self.temperature_c,
            "apparent_temperature_c": self.apparent_temperature_c,
            "precipitation_mm": self.precipitation_mm,
            "wind_speed_kmh": self.wind_speed_kmh,
            "weather_code": self.weather_code,
            "temp_max_c": self.temp_max_c,
            "temp_min_c": self.temp_min_c,
            "precipitation_probability": self.precipitation_probability,
            "source": self.source,
            "fetched_at": self.fetched_at,
        }


class WeatherProvider(Protocol):
    """按地点取天气；不可用或地点没有坐标时返回 `None`。"""

    def __call__(self, location: Location) -> WeatherResult | None: ...


Provider = Callable[[Location], WeatherResult | None]


__all__ = ["Provider", "WeatherProvider", "WeatherResult"]
