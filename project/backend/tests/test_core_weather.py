"""手动天气校验（D24，2026-12-12 增补）。

纯函数测试，不碰数据库/网络。覆盖必填、可选字段、白名单与数字解析
（含欧洲逗号小数），并确保「缺字段不填默认值」。
"""

from __future__ import annotations

import pytest

from app.core.weather import (
    MANUAL_CONDITIONS,
    ManualWeatherError,
    parse_manual_weather,
)


def test_temperature_and_condition_are_required():
    with pytest.raises(ManualWeatherError, match="temperature_c"):
        parse_manual_weather({"condition": "晴"})
    with pytest.raises(ManualWeatherError, match="condition"):
        parse_manual_weather({"temperature_c": 12})


def test_minimal_manual_weather_parses():
    weather = parse_manual_weather({"temperature_c": 12.5, "condition": "多云"})

    assert weather.temperature_c == 12.5
    assert weather.condition == "多云"
    assert weather.apparent_temperature_c is None
    assert weather.wind_speed_kmh is None
    assert weather.precipitation_mm is None


def test_optional_fields_are_kept_when_present():
    weather = parse_manual_weather(
        {
            "temperature_c": 8,
            "condition": "小雨",
            "apparent_temperature_c": 6,
            "wind_speed_kmh": 15,
            "precipitation_mm": 2.5,
        }
    )

    assert weather.apparent_temperature_c == 6
    assert weather.wind_speed_kmh == 15
    assert weather.precipitation_mm == 2.5


def test_european_comma_decimals_are_accepted():
    """数据来自欧洲仪器：3,5 就是 3.5。"""
    weather = parse_manual_weather({"temperature_c": "3,5", "condition": "晴"})
    assert weather.temperature_c == 3.5


@pytest.mark.parametrize("condition", MANUAL_CONDITIONS)
def test_all_whitelisted_conditions_are_accepted(condition):
    assert parse_manual_weather(
        {"temperature_c": 10, "condition": condition}
    ).condition == condition


def test_unknown_condition_is_rejected():
    with pytest.raises(ManualWeatherError, match="condition"):
        parse_manual_weather({"temperature_c": 10, "condition": "彩虹"})


def test_out_of_range_temperature_is_rejected():
    with pytest.raises(ManualWeatherError, match="temperature_c"):
        parse_manual_weather({"temperature_c": 999, "condition": "晴"})


def test_bool_is_not_a_number():
    with pytest.raises(ManualWeatherError):
        parse_manual_weather({"temperature_c": True, "condition": "晴"})


def test_non_object_is_rejected():
    with pytest.raises(ManualWeatherError):
        parse_manual_weather([1, 2])


def test_condition_code_is_stable():
    assert parse_manual_weather(
        {"temperature_c": 5, "condition": "晴"}
    ).weather_code == 0
