"""衣物校验：最低字段、枚举、候选资格（PRD v2 §3.1/§3.2，MVD R1）。

本模块只做纯判断，不碰数据库与网络。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.core.models import (
    Category,
    ConfirmationStatus,
    Garment,
    OwnershipStatus,
    WashStatus,
)

REQUIRED_FIELDS: tuple[str, ...] = ("name", "category", "location_id", "wash_status")

OPTIONAL_FIELDS: tuple[str, ...] = (
    "color",
    "style_tags",
    "warmth_level",
    "price_cents",
    "confirmation_status",
    "ownership_status",
)

ALLOWED_FIELDS: frozenset[str] = frozenset(REQUIRED_FIELDS + OPTIONAL_FIELDS)

_ENUMS: dict[str, type] = {
    "category": Category,
    "wash_status": WashStatus,
    "confirmation_status": ConfirmationStatus,
    "ownership_status": OwnershipStatus,
}


@dataclass(frozen=True)
class ValidationResult:
    """校验结果。`invalid` 的值是可直接展示的中文说明。"""

    missing: tuple[str, ...] = ()
    invalid: dict[str, str] = field(default_factory=dict)
    unknown: tuple[str, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not (self.missing or self.invalid or self.unknown)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _check_enum(field_name: str, value: Any, result: dict[str, str]) -> None:
    enum_cls = _ENUMS[field_name]
    allowed = [member.value for member in enum_cls]
    if isinstance(value, enum_cls):
        return
    if value not in allowed:
        result[field_name] = (
            f"{field_name} 只能是 {'/'.join(allowed)}，收到 {value!r}"
        )


def _check_optionals(payload: Mapping[str, Any], invalid: dict[str, str]) -> None:
    color = payload.get("color")
    if color is not None and not isinstance(color, str):
        invalid["color"] = "color 必须是字符串或为空"

    style_tags = payload.get("style_tags")
    if style_tags is not None and not (
        isinstance(style_tags, (list, tuple))
        and all(isinstance(tag, str) for tag in style_tags)
    ):
        invalid["style_tags"] = "style_tags 必须是字符串列表或为空"

    warmth_level = payload.get("warmth_level")
    if warmth_level is not None and (
        isinstance(warmth_level, bool)
        or not isinstance(warmth_level, int)
        or not 1 <= warmth_level <= 5
    ):
        invalid["warmth_level"] = "warmth_level 必须是 1–5 的整数或为空"

    price_cents = payload.get("price_cents")
    if price_cents is not None:
        if (
            isinstance(price_cents, bool)
            or not isinstance(price_cents, int)
            or price_cents < 0
        ):
            invalid["price_cents"] = "price_cents 必须是非负整数（分）或为空"


def validate_garment(payload: Mapping[str, Any]) -> ValidationResult:
    """校验衣物的新增/修改请求体。

    - 必填字段为空 → 计入 `missing`（只报字段名，供接口回 400）。
    - 枚举值不在允许集合 → 计入 `invalid` 并给出允许值。
    - 未知字段（例如本期的 `photo_path`）→ 计入 `unknown`，不当成可选字段静默丢弃。
    """
    missing = tuple(
        name for name in REQUIRED_FIELDS if _is_blank(payload.get(name))
    )

    invalid: dict[str, str] = {}
    for name, enum_cls in _ENUMS.items():
        if name in payload and not _is_blank(payload.get(name)):
            _check_enum(name, payload.get(name), invalid)

    _check_optionals(payload, invalid)

    unknown = tuple(name for name in payload if name not in ALLOWED_FIELDS)

    return ValidationResult(missing=missing, invalid=invalid, unknown=unknown)


def is_confirmed_and_owned(garment: Garment) -> bool:
    """候选集的「确认 + 在册」部分（PRD v2 §3.2）。

    地点与洗涤状态的判断在 candidates.py（T1.2），此处不重复。
    """
    return (
        garment.confirmation_status is ConfirmationStatus.CONFIRMED
        and garment.ownership_status is OwnershipStatus.ACTIVE
        and garment.deleted_at is None
    )
