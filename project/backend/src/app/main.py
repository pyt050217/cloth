"""FastAPI 应用装配点：创建 app 实例并挂最少的接口。

业务规则不放在这里；骨架阶段只有健康检查。
"""

from fastapi import FastAPI

app = FastAPI(
    title="AI Wardrobe",
    description="根据天气与活动、从用户衣橱推荐穿搭的 AI 助手（后端骨架）。",
    version="0.1.0",
)


@app.get("/")
def root() -> dict[str, str]:
    """根路径：方便浏览器直接确认服务已启动。"""
    return {"service": "AI Wardrobe", "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
def health() -> dict[str, str]:
    """健康检查：前端用它判断后端是否在线。"""
    return {"status": "ok"}
