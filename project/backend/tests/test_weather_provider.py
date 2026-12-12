"""生产天气 provider（`app.ai.weather_provider`）。

用注入替换 `fetch_weather`，不发真实网络请求。覆盖：
- 有坐标 → 返回天气并带 source/fetched_at；
- 无坐标 → None（生成照常）；
- 上游不可用 → None，不编造；
- 同一坐标短时间复用缓存，失败不缓存。
"""

from __future__ import annotations

import app.ai.weather_provider as provider
from app.core.models import Location


def _location(lat=31.2, lng=121.4) -> Location:
    return Location(
        id="loc",
        user_id="u",
        name="家",
        city="上海",
        latitude=lat,
        longitude=lng,
        is_current=True,
    )


class _Fake:
    def __init__(self, *, fail=False):
        self.calls = 0
        self.fail = fail

    def __call__(self, lat, lng):
        self.calls += 1
        if self.fail:
            from app.api.weather import WeatherUnavailable

            raise WeatherUnavailable("down")
        from app.core.models import Weather

        return Weather(
            temperature_c=12.0,
            apparent_temperature_c=10.0,
            precipitation_mm=0.0,
            wind_speed_kmh=5.0,
            weather_code=2,
            temp_max_c=15.0,
            temp_min_c=8.0,
            precipitation_probability=10,
        )


def test_provider_returns_weather_with_source_and_fetch_time(monkeypatch):
    provider.clear_cache()
    fake = _Fake()
    monkeypatch.setattr(provider, "fetch_weather", fake)

    result = provider.open_meteo_provider(_location())

    assert result is not None
    assert result.temperature_c == 12.0
    assert result.source == "open-meteo"
    assert result.fetched_at is not None


def test_provider_returns_none_without_coordinates(monkeypatch):
    provider.clear_cache()
    fake = _Fake()
    monkeypatch.setattr(provider, "fetch_weather", fake)

    assert provider.open_meteo_provider(_location(lat=None, lng=None)) is None
    assert fake.calls == 0


def test_provider_returns_none_when_upstream_fails(monkeypatch):
    provider.clear_cache()
    fake = _Fake(fail=True)
    monkeypatch.setattr(provider, "fetch_weather", fake)

    assert provider.open_meteo_provider(_location()) is None


def test_provider_caches_by_coordinate_and_does_not_cache_failures(monkeypatch):
    provider.clear_cache()
    fake = _Fake()
    monkeypatch.setattr(provider, "fetch_weather", fake)

    provider.open_meteo_provider(_location())
    provider.open_meteo_provider(_location())
    assert fake.calls == 1  # 第二次命中缓存

    provider.clear_cache()
    failing = _Fake(fail=True)
    monkeypatch.setattr(provider, "fetch_weather", failing)
    provider.open_meteo_provider(_location())
    provider.open_meteo_provider(_location())
    assert failing.calls == 2  # 失败不缓存，每次都重试
