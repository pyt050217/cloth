"""部署准备：前端静态托管、SPA fallback、API 404 与原有行为不回归。

刻意不依赖数据库：只验证应用装配层，路由用 TestClient 直接访问。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def _dist(tmp_path: Path) -> Path:
    dist = tmp_path / "static"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><title>AI Wardrobe</title><div id=root></div>",
        encoding="utf-8",
    )
    (dist / "assets" / "index-abc.js").write_text("console.log('hi')", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    return dist


@pytest.fixture()
def spa_client(tmp_path):
    app = create_app(
        weather_provider=lambda _location: None, frontend_dist=_dist(tmp_path)
    )
    with TestClient(app) as client:
        yield client


def test_root_serves_the_frontend_index(spa_client):
    resp = spa_client.get("/")

    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "<div id=root>" in resp.text


def test_built_assets_are_served(spa_client):
    js = spa_client.get("/assets/index-abc.js")
    icon = spa_client.get("/favicon.svg")

    assert js.status_code == 200
    assert "console.log" in js.text
    assert icon.status_code == 200
    assert "image/svg" in icon.headers["content-type"]


def test_client_side_routes_fall_back_to_index(spa_client):
    for path in ("/wardrobe", "/garments/123/photos", "/any/deep/route"):
        resp = spa_client.get(path)
        assert resp.status_code == 200, path
        assert "<div id=root>" in resp.text, path


def test_unknown_api_path_returns_json_404_not_html(spa_client):
    resp = spa_client.get("/api/does-not-exist")

    assert resp.status_code == 404
    assert "application/json" in resp.headers["content-type"]
    assert resp.json()["error"] == "not_found"
    assert "<div id=root>" not in resp.text


def test_api_health_keeps_its_original_behaviour(spa_client):
    resp = spa_client.get("/api/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_openapi_and_docs_are_not_swallowed_by_the_fallback(spa_client):
    assert spa_client.get("/openapi.json").status_code == 200
    docs = spa_client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()


def test_without_a_dist_root_keeps_the_json_hint(tmp_path):
    app = create_app(
        weather_provider=lambda _location: None, frontend_dist=None
    )
    # 显式传一个不存在的目录：与本地开发/测试一致，不接管静态托管。
    missing = create_app(
        weather_provider=lambda _location: None,
        frontend_dist=tmp_path / "missing",
    )

    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert resp.json()["service"] == "AI Wardrobe"

    with TestClient(missing) as client:
        assert client.get("/").json()["health"] == "/api/health"
        assert client.get("/wardrobe").status_code == 404


def test_post_to_an_unknown_api_path_is_still_404(spa_client):
    # 写请求要过 CSRF；这里验证的只是「不回 index.html」。
    resp = spa_client.post("/api/does-not-exist")
    assert resp.status_code in (403, 404)
    if resp.status_code == 404:
        assert resp.headers["content-type"].startswith("application/json")


def test_static_report_directory_serves_its_own_index(tmp_path):
    dist = _dist(tmp_path)
    report = dist / "tryon-report"
    report.mkdir()
    (report / "index.html").write_text("<title>report</title>", encoding="utf-8")
    app = create_app(weather_provider=lambda _location: None, frontend_dist=dist)
    with TestClient(app) as client:
        resp = client.get("/tryon-report/")
        assert resp.status_code == 200
        assert "report" in resp.text
        assert "<div id=root>" not in resp.text
        assert client.get("/tryon-report").status_code == 200
        assert "report" in client.get("/tryon-report").text
