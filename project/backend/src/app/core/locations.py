"""地点校验（T5.1）。

只做纯判断：字段白名单、名称非空、坐标成对且范围合法。
不碰数据库、不碰网络、不碰 Web 框架（分层规矩见 design.md）。

坐标为什么要在 core 再校验一遍：
- `db.locations` 已经挡住「半对坐标 / 越界」，但那是**库里**的口径，
  抛的是 `InvalidCoordinates`，不区分哪个字段错了；
- 接口需要 400 + `details.invalid.<字段名>`，让前端能指出是哪一项。
两处规则必须一致，所以范围常量在这里公开，由测试钉住与 db 层一致。

本模块**不**决定：
- 新建地点是否自动成为当前地点（契约未规定，见实施报告「待决策」）；
- 地点名称是否允许重复（文档未规定唯一性）；
- 删除语义（当前契约没有 DELETE /api/locations）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

#: 契约字段（计划 §5：`{name, city, latitude, longitude}`）。
REQUIRED_FIELDS: tuple[str, ...] = ("name",)
OPTIONAL_FIELDS: tuple[str, ...] = ("city", "latitude", "longitude")

ALLOWED_FIELDS: frozenset[str] = frozenset(REQUIRED_FIELDS + OPTIONAL_FIELDS)

LATITUDE_RANGE = (-90.0, 90.0)
LONGITUDE_RANGE = (-180.0, 180.0)


@dataclass(frozen=True)
class LocationValidation:
    """校验结果；结构与衣物校验一致，便于接口统一拼 `details`。"""

    missing: tuple[str, ...] = ()
    invalid: dict[str, str] = field(default_factory=dict)
    unknown: tuple[str, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not (self.missing or self.invalid or self.unknown)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _is_number(value: Any) -> bool:
    """真数字才算；布尔是 int 的子类，要单独挡掉。"""
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _check_coordinates(
    payload: Mapping[str, Any], invalid: dict[str, str]
) -> None:
    """成对 + 范围。两者都缺省/为空时合法（地点可以不关联天气）。"""
    latitude = payload.get("latitude")
    longitude = payload.get("longitude")

    if _is_blank(latitude) and _is_blank(longitude):
        return
    if _is_blank(latitude) or _is_blank(longitude):
        missing_side = "latitude" if _is_blank(latitude) else "longitude"
        invalid[missing_side] = "纬度与经度必须同时提供或同时留空"
        return

    for name, value, (low, high), label in (
        ("latitude", latitude, LATITUDE_RANGE, "纬度"),
        ("longitude", longitude, LONGITUDE_RANGE, "经度"),
    ):
        if not _is_number(value):
            invalid[name] = f"{label}必须是数字"
            continue
        # NaN 与 ±inf 同样被拒：与边界比较恒为 False。
        # 超大整数（如 10**400）转 float 会 OverflowError，属于「不是可用数字」。
        try:
            number = float(value)
        except (OverflowError, ValueError):
            invalid[name] = f"{label}超出可用范围"
            continue
        if not low <= number <= high:
            invalid[name] = f"{label}必须在 {low}–{high} 之间"


def validate_location(payload: Mapping[str, Any]) -> LocationValidation:
    """校验 `POST /api/locations` 的请求体。

    与衣物校验一致的口径：
    - 必填字段为空 → `missing`（只报字段名）；
    - 类型/范围不对 → `invalid`（可直接展示的中文）；
    - 未知字段（例如 `user_id`、`is_current`）→ `unknown`，绝不静默丢弃。
      `user_id` 由服务端会话决定；`is_current` 走 `PUT /{id}/current`。
    """
    if not isinstance(payload, Mapping):
        return LocationValidation(invalid={"body": "请求体必须是 JSON 对象"})

    missing = tuple(
        name
        for name in REQUIRED_FIELDS
        if _is_blank(payload.get(name)) or not isinstance(payload.get(name), str)
    )

    invalid: dict[str, str] = {}
    city = payload.get("city")
    if city is not None and not isinstance(city, str):
        invalid["city"] = "城市必须是字符串或留空"
    _check_coordinates(payload, invalid)

    unknown = tuple(name for name in payload if name not in ALLOWED_FIELDS)

    return LocationValidation(missing=missing, invalid=invalid, unknown=unknown)


def clean_name(value: Any) -> str:
    """去掉首尾空白；调用前必须已经通过 `validate_location`。"""
    return str(value).strip()


def clean_city(value: Any) -> str | None:
    """空字符串按「未填写」存 `None`；只是归一，不是产品规则。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def clean_coordinate(value: Any) -> float | None:
    """空字符串 / None 统一成 `None`，避免把 `''` 交给存储层当成越界坐标。"""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return float(value)


__all__ = [
    "ALLOWED_FIELDS",
    "LATITUDE_RANGE",
    "LONGITUDE_RANGE",
    "LocationValidation",
    "clean_city",
    "clean_coordinate",
    "clean_name",
    "validate_location",
]
