"""T5.1 地点校验（core，纯函数）。

业务规则只放在 core：字段白名单、名称非空、坐标成对与范围。
本文件不连接数据库，也不经过 HTTP。
"""

from __future__ import annotations

import pytest

from app.core.locations import (
    ALLOWED_FIELDS,
    LATITUDE_RANGE,
    LONGITUDE_RANGE,
    clean_city,
    clean_name,
    validate_location,
)
from app.db.locations import LATITUDE_RANGE as DB_LATITUDE_RANGE
from app.db.locations import LONGITUDE_RANGE as DB_LONGITUDE_RANGE


def test_only_the_contract_fields_are_allowed():
    """契约（计划 §5）：`{name, city, latitude, longitude}`，不含 user_id / is_current。"""
    assert ALLOWED_FIELDS == {"name", "city", "latitude", "longitude"}


def test_coordinate_ranges_agree_with_the_storage_layer():
    """两处规则必须一致，否则接口放行的值会在库里炸成 500。"""
    assert LATITUDE_RANGE == DB_LATITUDE_RANGE
    assert LONGITUDE_RANGE == DB_LONGITUDE_RANGE


def test_a_name_is_required():
    result = validate_location({})
    assert result.missing == ("name",)
    assert not result.is_valid


@pytest.mark.parametrize("name", ["", "   ", None, 123])
def test_a_blank_or_non_string_name_is_missing(name):
    assert validate_location({"name": name}).missing == ("name",)


def test_a_complete_payload_is_valid():
    result = validate_location(
        {"name": "家", "city": "杭州", "latitude": 30.27, "longitude": 120.15}
    )
    assert result.is_valid


def test_coordinates_are_optional():
    assert validate_location({"name": "未关联天气"}).is_valid


def test_empty_string_coordinates_count_as_absent():
    """空字符串与 None 同义：前端清空输入框时不该报「半对坐标」。"""
    assert validate_location(
        {"name": "家", "latitude": "", "longitude": ""}
    ).is_valid


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "家", "latitude": 30.27},
        {"name": "家", "longitude": 120.15},
        {"name": "家", "latitude": 30.27, "longitude": None},
    ],
)
def test_a_half_coordinate_pair_is_invalid(payload):
    result = validate_location(payload)
    assert not result.is_valid
    assert set(result.invalid) <= {"latitude", "longitude"}
    assert result.invalid


def test_a_half_pair_points_at_the_missing_side():
    missing_longitude = validate_location({"name": "家", "latitude": 30.27})
    assert "longitude" in missing_longitude.invalid

    missing_latitude = validate_location({"name": "家", "longitude": 120.15})
    assert "latitude" in missing_latitude.invalid


@pytest.mark.parametrize(
    "latitude,longitude",
    [(90, 180), (-90, -180), (0, 0)],
)
def test_boundary_coordinates_are_accepted(latitude, longitude):
    assert validate_location(
        {"name": "家", "latitude": latitude, "longitude": longitude}
    ).is_valid


@pytest.mark.parametrize(
    "latitude,longitude",
    [
        (90.0001, 120.15),
        (-90.0001, 120.15),
        (30.27, 180.0001),
        (30.27, -180.0001),
        (float("nan"), 120.15),
        (30.27, float("inf")),
    ],
)
def test_out_of_range_or_non_finite_coordinates_are_invalid(latitude, longitude):
    result = validate_location(
        {"name": "家", "latitude": latitude, "longitude": longitude}
    )
    assert not result.is_valid
    assert set(result.invalid) & {"latitude", "longitude"}


@pytest.mark.parametrize(
    "latitude,longitude",
    [("30.27", 120.15), (30.27, "120.15"), (True, False)],
)
def test_non_numeric_coordinates_are_invalid(latitude, longitude):
    """字符串数字与布尔都不接受：不替客户端猜类型。"""
    result = validate_location(
        {"name": "家", "latitude": latitude, "longitude": longitude}
    )
    assert not result.is_valid


def test_an_astronomically_large_integer_is_reported_not_raised():
    """JSON 能表达任 precision 的整数；转 float 溢出属于「非法输入」而不是 500。"""
    result = validate_location({"name": "家", "latitude": 10**400, "longitude": 1})
    assert not result.is_valid
    assert "latitude" in result.invalid


def test_a_non_string_city_is_invalid():
    result = validate_location({"name": "家", "city": 123})
    assert "city" in result.invalid


@pytest.mark.parametrize("field", ["user_id", "is_current", "deleted_at", "id"])
def test_unknown_fields_are_reported_not_dropped(field):
    result = validate_location({"name": "家", field: "x"})
    assert result.unknown == (field,)
    assert not result.is_valid


def test_unknown_fields_never_reach_identity():
    """`user_id` 是未知字段：身份只能来自会话。"""
    result = validate_location(
        {"name": "家", "user_id": "00000000-0000-0000-0000-000000000000"}
    )
    assert "user_id" in result.unknown


def test_clean_name_trims_whitespace():
    assert clean_name("  家  ") == "家"


def test_clean_city_treats_blank_as_absent():
    assert clean_city(None) is None
    assert clean_city("") is None
    assert clean_city("   ") is None
    assert clean_city(" 杭州 ") == "杭州"
