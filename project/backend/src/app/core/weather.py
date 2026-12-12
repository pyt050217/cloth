"""手动天气输入校验（D24，2026-12-12 增补）。

产品要求（第二轮第五阶段）：

- 至少包含**温度**和**天气情况**；体感温度、风力、降水为可选字段。
- 手动数据明确标记为 `manual`，只作用于**本次**生成，不持久化。
- 不得把天气不可用伪装成晴天或任何默认天气。

本模块只做纯校验，不碰数据库/网络/模型；非法输入返回可读错误说明，
由 API 层转成 400。天气情况用一组固定中文标签，不做自然语言解析
（与活动场景同一口径）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

#: 允许手动选择的天气情况（展示用标签）。不引入模型或外部数据。
MANUAL_CONDITIONS: tuple[str, ...] = (
    "晴",
    "多云",
    "阴",
    "小雨",
    "中雨",
    "大雨",
    "雷雨",
    "雪",
    "雾",
    "大风",
)

#: 手动天气的天气代码映射：只用于把「情况」传给模型时给一个稳定数字，
#: 不声称是真实气象代码。未知情况不会走到这里（先按白名单校验）。
_CONDITION_CODE: dict[str, int] = {
    "晴": 0,
    "多云": 2,
    "阴": 3,
    "小雨": 61,
    "中雨": 63,
    "大雨": 65,
    "雷雨": 95,
    "雪": 71,
    "雾": 45,
    "大风": 70,
}


@dataclass(frozen=True)
class ManualWeather:
    """通过校验的手动天气。可选字段缺失时为 `None`。"""

    temperature_c: float
    condition: str
    apparent_temperature_c: float | None = None
    wind_speed_kmh: float | None = None
    precipitation_mm: float | None = None

    @property
    def weather_code(self) -> int:
        return _CONDITION_CODE[self.condition]


class ManualWeatherError(ValueError):
    """手动天气不合法。`args[0]` 是可展示的说明。"""


def _number(value: Any, field: str) -> float:
    """只接受真数字或可解析的数字字符串（含欧洲逗号小数）。"""
    if isinstance(value, bool):
        raise ManualWeatherError(f"{field} 必须是数字")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", ".")
        if not text:
            raise ManualWeatherError(f"{field} 不能为空")
        try:
            return float(text)
        except ValueError:
            raise ManualWeatherError(f"{field} 必须是数字") from None
    raise ManualWeatherError(f"{field} 必须是数字")


def _bounded(value: float, field: str, low: float, high: float) -> float:
    if not low <= value <= high:
        raise ManualWeatherError(f"{field} 必须在 {low}–{high} 之间")
    return value


def parse_manual_weather(raw: Any) -> ManualWeather:
    """把请求体里的 `manual_weather` 解析成 `ManualWeather`。

    必填：`temperature_c`、`condition`。其余可选。任何非法都抛
    `ManualWeatherError`；**绝不填默认值**（不把「没给」当成晴天）。
    """
    if not isinstance(raw, Mapping):
        raise ManualWeatherError("manual_weather 必须是对象")

    if "temperature_c" not in raw:
        raise ManualWeatherError("手动天气缺少 temperature_c")
    temperature = _bounded(
        _number(raw.get("temperature_c"), "temperature_c"), "temperature_c", -60, 60
    )

    condition = raw.get("condition")
    if not isinstance(condition, str) or not condition.strip():
        raise ManualWeatherError("手动天气缺少 condition")
    condition = condition.strip()
    if condition not in MANUAL_CONDITIONS:
        raise ManualWeatherError(
            f"condition 只能是 {'/'.join(MANUAL_CONDITIONS)} 之一"
        )

    apparent = raw.get("apparent_temperature_c")
    apparent_value = (
        None
        if apparent is None
        else _bounded(
            _number(apparent, "apparent_temperature_c"),
            "apparent_temperature_c",
            -60,
            60,
        )
    )

    wind = raw.get("wind_speed_kmh")
    wind_value = (
        None
        if wind is None
        else _bounded(_number(wind, "wind_speed_kmh"), "wind_speed_kmh", 0, 300)
    )

    precipitation = raw.get("precipitation_mm")
    precipitation_value = (
        None
        if precipitation is None
        else _bounded(
            _number(precipitation, "precipitation_mm"),
            "precipitation_mm",
            0,
            1000,
        )
    )

    return ManualWeather(
        temperature_c=temperature,
        condition=condition,
        apparent_temperature_c=apparent_value,
        wind_speed_kmh=wind_value,
        precipitation_mm=precipitation_value,
    )


__all__ = [
    "MANUAL_CONDITIONS",
    "ManualWeather",
    "ManualWeatherError",
    "parse_manual_weather",
]
