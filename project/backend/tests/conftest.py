"""测试夹具。

安全底线（项目负责人 T2.1 审核 P0-1）：
1. `TEST_DATABASE_URL` 必须存在。
2. 实际连接后执行 `select current_database()`。
3. 库名必须严格等于 `ai_wardrobe_test`。
4. 不符时在**任何 DROP 之前**终止。
5. 保留「与 `DATABASE_URL` 不同」的检查。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db.connect import DatabaseConfigError, load_guarded_test_database_url
from app.db.schema import reset_public_schema


@pytest.fixture(scope="session")
def test_dsn() -> str:
    """护栏完整通过后才交给测试使用。"""
    try:
        return load_guarded_test_database_url()
    except DatabaseConfigError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture(scope="session")
def schema_sql() -> str:
    path = (
        Path(__file__).resolve().parents[1] / "src" / "app" / "db" / "schema.sql"
    )
    return path.read_text(encoding="utf-8")


@pytest.fixture()
def db(test_dsn, schema_sql):
    """每个测试一个干净的 schema；库名护栏在 DROP 之前执行。"""
    reset_public_schema(test_dsn, schema_sql)
    yield test_dsn
    reset_public_schema(test_dsn, schema_sql)


@pytest.fixture()
def api(db, monkeypatch, tmp_path):
    """真实 PostgreSQL 测试库上的 FastAPI 应用。

    连接工厂按请求打开测试库连接；请求成功即提交，异常即回滚。
    `COOKIE_SECURE` 默认关闭，只有显式测试 Secure 属性时才打开。
    """
    from fastapi.testclient import TestClient

    from app.api.deps import get_db
    from app.db.connect import connect
    from app.main import create_app

    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    # 每个测试独立的 UPLOAD_ROOT：绝不写真实 var/uploads。
    upload_root = Path(tmp_path) / "uploads"
    upload_root.mkdir()
    monkeypatch.setenv("UPLOAD_ROOT", str(upload_root))
    # 测试绝不访问真实天气服务：注入「无天气」provider。
    # 需要天气的用例自行覆盖 `app.state.weather_provider`。
    application = create_app(weather_provider=lambda _location: None)
    application.state.upload_root = upload_root
    from app.storage.photos import PhotoStorage

    application.state.photo_storage = PhotoStorage(root=upload_root)
    application.state.dsn = db

    def _test_db():
        with connect(db) as conn:
            yield conn
            conn.commit()

    application.dependency_overrides[get_db] = _test_db
    with TestClient(application) as client:
        yield client


@pytest.fixture()
def csrf(api):
    """拿到 CSRF Cookie 与对应的请求头（所有写操作都要带）。"""
    resp = api.get("/api/auth/csrf")
    assert resp.status_code == 204
    token = api.cookies.get("csrf_token")
    assert token
    return {"X-CSRF-Token": token}
