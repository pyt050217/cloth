"""AI 输入协议（T2.5.2）。

只定义「发给模型的数据长什么样」，不查库、不调模型。

隐私边界（MVD §8.1）：
- 候选衣物只含 **内部 ID、类别、颜色、保暖等级**；另加 `wash_status`
  以便模型知道哪件是待洗（D6/AC-3 要求界面与描述都保留该标记）。
- **不含**：用户名、用户 ID、地点名、经纬度、衣物名称、价格。
- 天气可选；不可用时传 `None`，绝不编造数值（AC-14）。
- 场景只用固定标签（D8），不做自然语言解析。

注意：字段集合是白名单，`AiCandidate.from_garment` 显式挑选字段，
不是把 `Garment` 整个序列化出去——后者会把 user_id / location_id 一并泄漏。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.models import Category, Garment, WashStatus

#: 固定场景标签（MVD D8）。不做自然语言解析，只认这五个。
ACTIVITY_TAGS: tuple[str, ...] = ("上课", "通勤", "聚会", "运动", "正式")


@dataclass(frozen=True)
class AiCandidate:
    """送给模型的一件候选衣物（白名单字段）。"""

    garment_id: str
    category: str
    wash_status: str
    color: str | None = None
    warmth_level: int | None = None

    @classmethod
    def from_garment(cls, garment: Garment) -> "AiCandidate":
        """显式挑字段，避免把 `Garment` 的其他属性带出去。"""
        return cls(
            garment_id=garment.id,
            category=str(Category(garment.category)),
            wash_status=str(WashStatus(garment.wash_status)),
            color=garment.color,
            warmth_level=garment.warmth_level,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "garment_id": self.garment_id,
            "category": self.category,
            "wash_status": self.wash_status,
            "color": self.color,
            "warmth_level": self.warmth_level,
        }


@dataclass(frozen=True)
class AiWeather:
    """天气摘要（MVD §8.1 允许发送的字段）。"""

    temperature_c: float
    apparent_temperature_c: float
    precipitation_mm: float
    wind_speed_kmh: float
    weather_code: int
    temp_max_c: float
    temp_min_c: float
    precipitation_probability: int

    @classmethod
    def from_weather(cls, weather: Any) -> "AiWeather":
        """从 `core.models.Weather` 取数；缺字段直接报错，不填默认值。"""
        return cls(
            temperature_c=float(weather.temperature_c),
            apparent_temperature_c=float(weather.apparent_temperature_c),
            precipitation_mm=float(weather.precipitation_mm),
            wind_speed_kmh=float(weather.wind_speed_kmh),
            weather_code=int(weather.weather_code),
            temp_max_c=float(weather.temp_max_c),
            temp_min_c=float(weather.temp_min_c),
            precipitation_probability=int(weather.precipitation_probability),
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
        }


@dataclass(frozen=True)
class AiInput:
    """一次生成请求的完整输入。"""

    candidates: tuple[AiCandidate, ...]
    activity_tag: str
    weather: AiWeather | None = None

    def __post_init__(self) -> None:
        if self.activity_tag not in ACTIVITY_TAGS:
            raise ValueError(
                f"activity_tag 必须是固定场景之一：{'/'.join(ACTIVITY_TAGS)}，"
                f"收到 {self.activity_tag!r}"
            )

    def as_dict(self) -> dict[str, Any]:
        return {
            "candidates": [candidate.as_dict() for candidate in self.candidates],
            "weather": None if self.weather is None else self.weather.as_dict(),
            "activity_tag": self.activity_tag,
        }
