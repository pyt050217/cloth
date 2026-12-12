"""应用装配：挂中间件、错误处理器与路由（业务规则不在这里）。

`create_app()` 每次返回新实例，测试据此隔离依赖覆盖；
模块级 `app` 供 `uvicorn app.main:app` 使用。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from app import __version__
from app.api.advisor import router as advisor_router
from app.api.auth import router as auth_router
from app.api.errors import register_error_handlers
from app.api.garments import router as garments_router
from app.api.locations import router as locations_router
from app.api.middleware import CsrfMiddleware
from app.api.photos import router as photos_router
from app.api.outfits import router as outfits_router
from app.api.plans import router as plans_router
from app.api.wears import router as wears_router
from app.api.weather import router as weather_router
from app.core import ping


def create_app(*, weather_provider: Any = None) -> FastAPI:
    """组装应用。

    `weather_provider` 为 `None` 时使用真实 Open-Meteo（生产启动路径）；
    测试显式传入 provider 或覆盖 `app.state.weather_provider`，不会访问网络。
    """
    application = FastAPI(
        title="AI Wardrobe",
        description="根据天气与活动、从用户衣橱推荐穿搭的 AI 助手。",
        version=__version__,
    )
    application.add_middleware(CsrfMiddleware)
    register_error_handlers(application)
    application.include_router(auth_router)
    application.include_router(garments_router)
    application.include_router(locations_router)
    application.include_router(weather_router)
    application.include_router(outfits_router)
    application.include_router(plans_router)
    application.include_router(advisor_router)
    application.include_router(wears_router)
    application.include_router(photos_router)

    if weather_provider is None:
        from app.ai.weather_provider import open_meteo_provider

        weather_provider = open_meteo_provider
    application.state.weather_provider = weather_provider

    @application.get("/")
    def root() -> dict[str, str]:
        """根路径：方便浏览器直接确认服务已启动。"""
        return {"service": "AI Wardrobe", "docs": "/docs", "health": "/api/health"}

    @application.get("/api/health")
    def health() -> dict[str, str]:
        """健康检查：前端用它判断后端是否在线。"""
        return {"status": "ok"}

    @application.get("/api/core/ping")
    def core_ping() -> dict[str, str]:
        return {"ping": ping()}

    return application


app = create_app()
