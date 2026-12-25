"""应用装配：挂中间件、错误处理器与路由（业务规则不在这里）。

`create_app()` 每次返回新实例，测试据此隔离依赖覆盖；
模块级 `app` 供 `uvicorn app.main:app` 使用。

静态托管（部署准备）：

- 只有在生产/部署环境下（见 `settings.frontend_dist_root`）才接管
  `/`、`/assets/*` 与前端路由的 SPA fallback。
- `/api/*` 永远先交给 API 路由；未知的 `/api/*` 返回 JSON 404，
  **绝不**回退到 `index.html`。
- `/docs`、`/openapi.json` 等 FastAPI 文档路径不受影响。
- 本地开发与测试没有前端构建产物，`/` 仍是原来的 JSON 提示。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.advisor import router as advisor_router
from app.api.auth import router as auth_router
from app.api.avatar import router as avatar_router
from app.api.worker_bridge import router as worker_bridge_router
from app.api.errors import register_error_handlers
from app.api.garments import router as garments_router
from app.api.locations import router as locations_router
from app.api.middleware import CsrfMiddleware, RequestLogMiddleware
from app.api.photos import router as photos_router
from app.api.outfits import router as outfits_router
from app.api.plans import router as plans_router
from app.api.rate_limit import RateLimitMiddleware, SlidingWindowLimiter
from app.api.wears import router as wears_router
from app.api.weather import router as weather_router
from app.core import ping

#: 前端路由（非 API）的 SPA fallback：凡是不以这些前缀开头的 GET/HEAD，
#: 都交给 index.html 由 React 自己决定页面。
_UNMANAGED_PREFIXES = ("api", "docs", "redoc", "openapi.json")


def create_app(
    *,
    weather_provider: Any = None,
    rate_limiter: SlidingWindowLimiter | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    """组装应用。

    `weather_provider` 为 `None` 时使用真实 Open-Meteo（生产启动路径）；
    测试显式传入 provider 或覆盖 `app.state.weather_provider`，不会访问网络。

    `frontend_dist` 为 `None` 时按环境变量决定是否托管前端 build（见
    `_frontend_dist`）；测试与本地开发默认不托管。
    """
    application = FastAPI(
        title="AI Wardrobe",
        description="根据天气与活动、从用户衣橱推荐穿搭的 AI 助手。",
        version=__version__,
    )
    application.add_middleware(CsrfMiddleware)
    # 最外层：给每个响应带请求 ID，并记录 5xx / 未处理异常（已脱敏）。
    application.add_middleware(RequestLogMiddleware)

    from app.settings import (
        load_rate_limit_settings,
        parse_trusted_networks,
        trusted_proxy_cidrs,
    )

    rate_settings = load_rate_limit_settings()
    limiter = rate_limiter or SlidingWindowLimiter(
        limit=rate_settings.limit,
        window_seconds=rate_settings.window_seconds,
    )
    # 未配置可信代理网段时，不读取任何代理头（默认 fail closed）。
    trusted = parse_trusted_networks(trusted_proxy_cidrs())
    application.add_middleware(
        RateLimitMiddleware,
        limiter=limiter,
        trusted_networks=trusted,
        # 显式配置为 0 时仍然挂中间件：0 表示全部拒绝，是明确的关闭开关。
        enabled=True,
    )
    application.state.rate_limiter = limiter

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
    application.include_router(avatar_router)
    application.include_router(worker_bridge_router)

    if weather_provider is None:
        from app.ai.weather_provider import open_meteo_provider

        weather_provider = open_meteo_provider
    application.state.weather_provider = weather_provider

    dist = _frontend_dist(frontend_dist)

    @application.get("/api/health")
    def health() -> dict[str, str]:
        """健康检查：前端用它判断后端是否在线。"""
        return {"status": "ok"}

    @application.get("/api/core/ping")
    def core_ping() -> dict[str, str]:
        return {"ping": ping()}

    if dist is not None:
        # 必须在 API 路由之后注册：catch-all 会先于后注册的路由匹配。
        _mount_frontend(application, dist)
    else:

        @application.get("/")
        def root() -> dict[str, str]:
            """根路径：方便浏览器直接确认服务已启动。"""
            return {
                "service": "AI Wardrobe",
                "docs": "/docs",
                "health": "/api/health",
            }

    return application


def _frontend_dist(explicit: Path | None) -> Path | None:
    """决定是否托管前端 build；目录不存在时不接管，避免部署半成品。"""
    if explicit is not None:
        return explicit if explicit.is_dir() else None
    from app.settings import frontend_dist_root

    candidate = frontend_dist_root()
    if candidate is None or not candidate.is_dir():
        return None
    return candidate


def _mount_frontend(application: FastAPI, dist: Path) -> None:
    """挂载 Vite 构建产物；API 路由优先，其余 GET/HEAD 走 SPA fallback。"""
    index = dist / "index.html"
    assets = dist / "assets"
    if assets.is_dir():
        # 静态资源用 Starlette 托管；它只服务真实存在的文件，
        # 不会处理未知 /api/*（那些由下面的 404 兜底）。
        application.mount("/assets", StaticFiles(directory=assets), name="assets")

    @application.get("/")
    def index_page() -> FileResponse:
        return FileResponse(index)

    @application.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> Any:
        """前端路由回退；API 与文档路径不在这里被吞掉。

        未知 `/api/*` 返回 JSON 404（与其它未知接口一致），
        其它路径返回 `index.html` 交给 React Router。
        """
        first = full_path.split("/", 1)[0]
        if first in _UNMANAGED_PREFIXES:
            return JSONResponse(
                status_code=404,
                content={"error": "not_found", "message": "接口不存在"},
            )
        # 构建产物里的真实文件（favicon、将来的静态图等）直接返回。
        candidate = (dist / full_path).resolve()
        root = dist.resolve()
        if candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        # 目录路径（如 /tryon-report/）优先返回目录下的 index.html，
        # 而不是 SPA 的入口页。
        if candidate.is_dir() and root in candidate.parents:
            nested_index = candidate / "index.html"
            if nested_index.is_file():
                return FileResponse(nested_index)
        return FileResponse(index)


app = create_app()
