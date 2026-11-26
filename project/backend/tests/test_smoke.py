"""冒烟测试：验证应用能导入、健康检查能响应、core 纯函数可用。"""

from fastapi.testclient import TestClient

from app.core import ping
from app.main import app

client = TestClient(app)


def test_health_endpoint_ok():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_root_endpoint_mentions_service():
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["service"] == "AI Wardrobe"


def test_core_ping_is_pure_and_ok():
    assert ping() == "ok"
