"""W2–W4 天气：解析、缓存隔离、路由（真实 PostgreSQL 测试库）。

网络层全部用注入的 fake fetcher，**不发真实网络请求**：验收不依赖外网。

缓存口径（项目负责人 2026-12-10 修订）：键是 `(user_id, latitude, longitude)`，
不同用户即使坐标相同也不共享，以符合 MVD §10「不做天气共享缓存」。
"""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.api.weather import (
    WeatherUnavailable,
    WeatherCache,
    fetch_weather,
    parse_open_meteo,
)
from app.core.models import Weather
from app.db.connect import connect
from app.db.locations import create_location

# ---- 一份真实的 Open-Meteo 响应形状（字段裁剪到本项目用到的部分）----

SAMPLE = {
    "latitude": 30.27,
    "longitude": 120.15,
    "timezone": "Asia/Shanghai",
    "current": {
        "time": "2026-12-10T14:00",
        "temperature_2m": 8.4,
        "apparent_temperature": 6.1,
        "precipitation": 0.0,
        "wind_speed_10m": 12.3,
        "weather_code": 3,
    },
    "daily": {
        "time": ["2026-12-10"],
        "temperature_2m_max": [11.2],
        "temperature_2m_min": [3.8],
        "precipitation_probability_max": [20],
    },
}


def _user(dsn, username: str = "owner") -> str:
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        uid = str(cur.fetchone()[0])
        conn.commit()
    return uid


def _location_with_coords(dsn, user_id: str, lat=30.27, lng=120.15) -> str:
    with connect(dsn) as conn:
        created = create_location(
            conn,
            user_id=user_id,
            name="家",
            city="杭州",
            latitude=lat,
            longitude=lng,
            is_current=True,
        )
        conn.commit()
    return created.id


# ---- W2：解析 ----


def test_parse_maps_every_field():
    weather = parse_open_meteo(SAMPLE)

    assert isinstance(weather, Weather)
    assert weather.temperature_c == pytest.approx(8.4)
    assert weather.apparent_temperature_c == pytest.approx(6.1)
    assert weather.precipitation_mm == pytest.approx(0.0)
    assert weather.wind_speed_kmh == pytest.approx(12.3)
    assert weather.weather_code == 3
    assert weather.temp_max_c == pytest.approx(11.2)
    assert weather.temp_min_c == pytest.approx(3.8)
    assert weather.precipitation_probability == 20


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("current"),
        lambda d: d["current"].pop("temperature_2m"),
        lambda d: d.pop("daily"),
        lambda d: d["daily"].pop("precipitation_probability_max"),
        lambda d: d["daily"].update(temperature_2m_max=[]),
    ],
)
def test_parse_refuses_incomplete_payloads(mutate):
    """缺字段就抛错——绝不能填默认值，否则等于编造天气。"""
    payload = {
        "current": dict(SAMPLE["current"]),
        "daily": {k: list(v) if isinstance(v, list) else v for k, v in SAMPLE["daily"].items()},
    }
    mutate(payload)
    with pytest.raises(WeatherUnavailable):
        parse_open_meteo(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("temperature_2m", "8.4"),
        ("temperature_2m", None),
        ("weather_code", "3"),
        ("temperature_2m", True),
    ],
)
def test_parse_refuses_wrong_types(field, value):
    payload = {
        "current": dict(SAMPLE["current"]),
        "daily": {k: list(v) if isinstance(v, list) else v for k, v in SAMPLE["daily"].items()},
    }
    payload["current"][field] = value
    with pytest.raises(WeatherUnavailable):
        parse_open_meteo(payload)


def test_parse_refuses_a_non_dict_payload():
    with pytest.raises(WeatherUnavailable):
        parse_open_meteo([1, 2, 3])


# ---- W3：抓取 ----


def test_fetch_uses_coordinates_and_requests_json():
    seen = {}

    def fake(url: str, timeout: float) -> dict:
        seen["url"] = url
        seen["timeout"] = timeout
        return SAMPLE

    weather = fetch_weather(30.27, 120.15, http_get=fake)

    assert weather.weather_code == 3
    assert "latitude=30.27" in seen["url"]
    assert "longitude=120.15" in seen["url"]
    assert "current=" in seen["url"]
    assert "daily=" in seen["url"]
    assert seen["timeout"] > 0


def test_fetch_wraps_transport_errors():
    def boom(url: str, timeout: float) -> dict:
        raise OSError("network down")

    with pytest.raises(WeatherUnavailable):
        fetch_weather(30.27, 120.15, http_get=boom)


def test_fetch_error_message_does_not_leak_the_url():
    """错误文本会进 503 响应与日志，不能带出坐标。"""
    def boom(url: str, timeout: float) -> dict:
        raise OSError(f"failed for {url}")

    with pytest.raises(WeatherUnavailable) as exc:
        fetch_weather(30.27, 120.15, http_get=boom)

    assert "120.15" not in str(exc.value)
    assert "30.27" not in str(exc.value)


# ---- W4：缓存隔离 ----


class _Counter:
    def __init__(self, payload=None):
        self.calls: list[tuple[float, float]] = []
        self.payload = payload or SAMPLE
        self.lock = threading.Lock()

    def __call__(self, lat, lng):
        with self.lock:
            self.calls.append((lat, lng))
            time.sleep(0.05)  # 放大并发窗口
        return parse_open_meteo(self.payload)


def test_same_user_same_coordinates_hit_the_cache():
    cache = WeatherCache(ttl_seconds=1800)
    fake = _Counter()

    first = cache.get("user-a", 30.27, 120.15, fetcher=fake)
    second = cache.get("user-a", 30.27, 120.15, fetcher=fake)

    assert len(fake.calls) == 1
    assert first == second
    assert first.fetched_at == second.fetched_at


def test_different_users_do_not_share_the_cache():
    """修订一：键是 (user_id, lat, lng)，同坐标不同用户必须各抓一次。"""
    cache = WeatherCache(ttl_seconds=1800)
    fake = _Counter()

    cache.get("user-a", 30.27, 120.15, fetcher=fake)
    cache.get("user-b", 30.27, 120.15, fetcher=fake)

    assert len(fake.calls) == 2


def test_different_coordinates_for_the_same_user_do_not_share():
    cache = WeatherCache(ttl_seconds=1800)
    fake = _Counter()

    cache.get("user-a", 30.27, 120.15, fetcher=fake)
    cache.get("user-a", 39.90, 116.40, fetcher=fake)

    assert len(fake.calls) == 2


def test_cache_expires_after_the_ttl():
    cache = WeatherCache(ttl_seconds=0.05)
    fake = _Counter()

    cache.get("user-a", 30.27, 120.15, fetcher=fake)
    time.sleep(0.12)
    cache.get("user-a", 30.27, 120.15, fetcher=fake)

    assert len(fake.calls) == 2


def test_concurrent_requests_for_the_same_key_are_coalesced():
    """同一用户并发同坐标只应触发一次上游请求。"""
    cache = WeatherCache(ttl_seconds=1800)
    fake = _Counter()
    results: list[Weather] = []
    errors: list[BaseException] = []

    def worker():
        try:
            results.append(
                cache.get("user-a", 30.27, 120.15, fetcher=fake)
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 6
    assert len(fake.calls) == 1
    assert all(r.fetched_at == results[0].fetched_at for r in results)


def test_concurrent_requests_for_different_users_are_not_coalesced():
    cache = WeatherCache(ttl_seconds=1800)
    fake = _Counter()

    threads = [
        threading.Thread(
            target=cache.get, args=(f"user-{i}", 30.27, 120.15), kwargs={"fetcher": fake}
        )
        for i in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(fake.calls) == 4


def test_failed_fetch_is_not_cached():
    cache = WeatherCache(ttl_seconds=1800)
    calls = []

    def flaky(lat, lng):
        calls.append((lat, lng))
        if len(calls) == 1:
            raise WeatherUnavailable("upstream down")
        return parse_open_meteo(SAMPLE)

    with pytest.raises(WeatherUnavailable):
        cache.get("user-a", 30.27, 120.15, fetcher=flaky)

    # 失败不应留下半成品缓存；下一次必须重新尝试。
    recovered = cache.get("user-a", 30.27, 120.15, fetcher=flaky)
    assert recovered.weather.weather_code == 3
    assert len(calls) == 2


# ---- W5：路由 ----


def _sign_in(app, username: str):
    client = TestClient(app)
    client.__enter__()
    token = client.get("/api/auth/csrf").cookies.get("csrf_token")
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "correct-horse-9"},
        headers={"X-CSRF-Token": token},
    )
    assert resp.status_code == 201, resp.text
    return client, resp.json()["user"]


def _weather_app(api, fetcher):
    api.app.state.weather_cache = WeatherCache(ttl_seconds=1800)
    api.app.state.weather_fetcher = fetcher
    return api


def test_weather_returns_the_unified_structure(api):
    fake = _Counter()
    _weather_app(api, fake)
    client, user = _sign_in(api.app, "alice")
    location_id = _location_with_coords(api.app.state.dsn, user["id"])

    resp = client.get(f"/api/locations/{location_id}/weather")

    assert resp.status_code == 200
    body = resp.json()["weather"]
    assert body["temperature_c"] == pytest.approx(8.4)
    assert body["weather_code"] == 3
    assert body["source"] == "open-meteo"
    assert body["fetched_at"].endswith("+00:00")
    assert "city" not in resp.text
    assert "120.15" not in resp.text


def test_weather_requires_a_session(api):
    resp = api.get("/api/locations/00000000-0000-0000-0000-000000000000/weather")
    assert resp.status_code == 401
    assert resp.json()["error"] == "unauthorized"


def test_weather_for_another_users_location_is_404(api):
    _weather_app(api, _Counter())
    alice_client, alice = _sign_in(api.app, "alice")
    bob_client, bob = _sign_in(api.app, "bob")
    alices = _location_with_coords(api.app.state.dsn, alice["id"])

    resp = bob_client.get(f"/api/locations/{alices}/weather")

    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"


def test_weather_for_an_unknown_location_is_404(api):
    _weather_app(api, _Counter())
    client, _ = _sign_in(api.app, "alice")
    resp = client.get(
        "/api/locations/00000000-0000-0000-0000-000000000000/weather"
    )
    assert resp.status_code == 404


def test_weather_without_coordinates_is_400_and_does_not_fetch(api):
    fake = _Counter()
    _weather_app(api, fake)
    client, user = _sign_in(api.app, "alice")
    with connect(api.app.state.dsn) as conn:
        created = create_location(conn, user_id=user["id"], name="未关联", is_current=True)
        conn.commit()

    resp = client.get(f"/api/locations/{created.id}/weather")

    assert resp.status_code == 400
    assert resp.json()["error"] == "validation_error"
    assert fake.calls == []


def test_weather_upstream_failure_is_503_without_inventing_data(api):
    def boom(lat, lng):
        raise WeatherUnavailable("upstream timeout")

    _weather_app(api, boom)
    client, user = _sign_in(api.app, "alice")
    location_id = _location_with_coords(api.app.state.dsn, user["id"])

    resp = client.get(f"/api/locations/{location_id}/weather")

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"] == "weather_unavailable"
    assert "weather" not in body


def test_weather_is_cached_per_user_on_the_route(api):
    fake = _Counter()
    _weather_app(api, fake)
    alice_client, alice = _sign_in(api.app, "alice")
    bob_client, bob = _sign_in(api.app, "bob")
    alice_loc = _location_with_coords(api.app.state.dsn, alice["id"])
    bob_loc = _location_with_coords(api.app.state.dsn, bob["id"])

    alice_client.get(f"/api/locations/{alice_loc}/weather")
    alice_client.get(f"/api/locations/{alice_loc}/weather")
    assert len(fake.calls) == 1

    bob_client.get(f"/api/locations/{bob_loc}/weather")
    assert len(fake.calls) == 2


# ---- P2：阻塞式 urllib 不能跑在事件循环上 ----


def _weather_endpoint():
    from app.api.weather import router

    for route in router.routes:
        if getattr(route, "path", "") == "/api/locations/{location_id}/weather":
            return route.endpoint
    raise AssertionError("找不到天气路由")


def test_weather_endpoint_is_sync_so_fastapi_runs_it_in_a_threadpool():
    """`urllib` 是阻塞调用。同步 `def` 路由会被 FastAPI 放进线程池，
    不会卡住事件循环；一旦改成 `async def` 就会阻塞整个服务。

    这条测试是防退化用的：它不测行为，只钉住「不要把它改成 async」。
    """
    import inspect

    endpoint = _weather_endpoint()
    assert not inspect.iscoroutinefunction(endpoint), (
        "天气路由必须是同步 def：它内部是阻塞式 urllib，"
        "改成 async def 会阻塞事件循环。若确实要异步化，"
        "应改用非阻塞客户端或显式 run_in_threadpool。"
    )


# ---- 第三轮：按坐标查询（「使用当前位置」）----


def _csrf(client) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def test_coordinate_weather_returns_weather_without_creating_a_location(api):
    fake = _Counter()
    _weather_app(api, fake)
    client, user = _sign_in(api.app, "alice")

    before = client.get("/api/locations").json()["locations"]
    resp = client.post(
        "/api/locations/by-coordinates/weather",
        json={"latitude": 31.2, "longitude": 121.4},
        headers=_csrf(client),
    )

    assert resp.status_code == 200
    assert resp.json()["weather"]["temperature_c"] == 8.4
    assert resp.json()["coordinates"] == {"latitude": 31.2, "longitude": 121.4}
    # 不落库：地点数量不变。
    assert client.get("/api/locations").json()["locations"] == before
    # 真正调用了上游一次。
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"latitude": "x", "longitude": 1},
        {"latitude": 100, "longitude": 1},
        {"latitude": 1, "longitude": 200},
        {"latitude": True, "longitude": 1},
    ],
)
def test_coordinate_weather_rejects_bad_coordinates(api, body):
    fake = _Counter()
    _weather_app(api, fake)
    client, _ = _sign_in(api.app, "alice")

    resp = client.post(
        "/api/locations/by-coordinates/weather", json=body, headers=_csrf(client)
    )

    assert resp.status_code == 400
    assert fake.calls == []


def test_coordinate_weather_upstream_failure_is_503(api):
    def boom(lat, lng):
        raise WeatherUnavailable("timeout")

    _weather_app(api, boom)
    client, _ = _sign_in(api.app, "alice")

    resp = client.post(
        "/api/locations/by-coordinates/weather",
        json={"latitude": 31.2, "longitude": 121.4},
        headers=_csrf(client),
    )

    assert resp.status_code == 503
    assert "weather" not in resp.json()


def test_coordinate_weather_requires_a_session(api):
    resp = api.post(
        "/api/locations/by-coordinates/weather",
        json={"latitude": 31.2, "longitude": 121.4},
    )
    assert resp.status_code == 403  # CSRF 先于认证


def test_coordinate_weather_is_cached_per_user(api):
    fake = _Counter()
    _weather_app(api, fake)
    client, _ = _sign_in(api.app, "alice")

    for _ in range(2):
        client.post(
            "/api/locations/by-coordinates/weather",
            json={"latitude": 31.2, "longitude": 121.4},
            headers=_csrf(client),
        )

    assert len(fake.calls) == 1
