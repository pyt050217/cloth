"""全项目共享的纯数据词汇（core 唯一不变量）。

约束：只用标准库；不得 import 任何框架/数据库/网络/模型。
字段语义对齐 PRD v2 §3.1，命名按 MVD 的约定；照片字段整体移除（MVD R1）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum


class StrEnum(str, Enum):
    """兼容 3.10 的字符串枚举。"""

    def __str__(self) -> str:  # pragma: no cover - 便于打印
        return str(self.value)


class Category(StrEnum):
    """衣物品类（PRD v2 §3.1、§3.3）。

    2026-12-13 追加 `outerwear / bag / accessories`（迁移 007）：
    原有四类语义不变，新品类在穿搭规则中作为「附加单品」参与，不改变
    「上衣 + 下装」或「连衣裙」两条既有路线。
    """

    TOP = "top"
    BOTTOM = "bottom"
    DRESS = "dress"
    SHOES = "shoes"
    OUTERWEAR = "outerwear"
    BAG = "bag"
    ACCESSORIES = "accessories"


#: 穿搭生成时**必需**的核心品类；附加品类永远可选。
LOOK_CORE_CATEGORIES: frozenset[Category] = frozenset(
    {Category.TOP, Category.BOTTOM, Category.DRESS}
)

#: 附加单品：不参与结构必需项判断，可以出现在任何合法搭配里。
LOOK_ACCESSORY_CATEGORIES: frozenset[Category] = frozenset(
    {Category.SHOES, Category.OUTERWEAR, Category.BAG, Category.ACCESSORIES}
)


class WashStatus(StrEnum):
    """洗涤状态；`available` 对应界面「可穿」，`needs_wash` 对应「待洗」。"""

    AVAILABLE = "available"
    NEEDS_WASH = "needs_wash"


class OwnershipStatus(StrEnum):
    ACTIVE = "active"
    DISCARDED = "discarded"
    GIFTED = "gifted"


class ConfirmationStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"


class WashStatusSource(StrEnum):
    """衣物状态的来源，供撤销协议（MVD §6.3.1）区分。"""

    USER = "user"
    WEAR_CONFIRM = "wear_confirm"
    WEAR_REVOKE = "wear_revoke"


@dataclass(frozen=True)
class Garment:
    """一件衣物。价格以分（整数）存储，可空（MVD §6.2）。"""

    id: str
    user_id: str
    name: str
    category: Category
    location_id: str
    wash_status: WashStatus
    color: str | None = None
    style_tags: tuple[str, ...] = ()
    warmth_level: int | None = None
    price_cents: int | None = None
    confirmation_status: ConfirmationStatus = ConfirmationStatus.CONFIRMED
    ownership_status: OwnershipStatus = OwnershipStatus.ACTIVE
    wash_state_version: int = 0
    deleted_at: datetime | None = None


@dataclass(frozen=True)
class Location:
    """衣橱地点；城市/坐标可空，未关联时不得用于天气（AC-4.3）。"""

    id: str
    user_id: str
    name: str
    city: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_current: bool = False

    @property
    def has_weather_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None


@dataclass(frozen=True)
class LookItem:
    garment_id: str
    category: Category


@dataclass(frozen=True)
class Look:
    """一套完整穿搭：上衣+下装+鞋，或连衣裙+鞋（PRD v2 §3.3）。"""

    items: tuple[LookItem, ...]
    reason: str | None = None


@dataclass(frozen=True)
class WearEventItem:
    """事件内的一件衣物，携带撤销协议需要的链字段（MVD §6.3.1）。"""

    garment_id: str
    wash_status_before: WashStatus
    wash_status_source_event: str
    chain_version_baseline: int


@dataclass(frozen=True)
class WearEvent:
    id: str
    user_id: str
    beijing_date: date
    items: tuple[WearEventItem, ...]
    status: str = "confirmed"
    idempotency_key: str | None = None


@dataclass(frozen=True)
class Weather:
    """统一天气结构；只含展示与提示所需字段（MVD §8.1）。"""

    temperature_c: float
    apparent_temperature_c: float
    precipitation_mm: float
    wind_speed_kmh: float
    weather_code: int
    temp_max_c: float
    temp_min_c: float
    precipitation_probability: int
