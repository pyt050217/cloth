# 部署根目录：project/（多阶段：Node 22 构建前端 → Python 3.12 运行）。
# 平台使用 Docker 旧构建器（非 BuildKit）：不要用挂载式缓存、heredoc 或语法指令。
# 构建上下文只包含 .dockerignore 允许的源码；真实用户照片在 backend/var/ 下已被排除。

# ---------- 阶段 1：构建前端 ----------
FROM node:22-slim AS frontend

WORKDIR /build/frontend

# 先复制依赖清单，利用层缓存；npm ci 严格按 lock 文件安装。
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --registry https://registry.npmmirror.com

COPY frontend/ ./
RUN npm run build

# ---------- 阶段 2：Python 运行环境 ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 迁移前备份需要 pg_dump（postgresql-client）；只装客户端，不装服务端。
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# 按 lock 文件安装固定版本，再用 editable 方式装入本项目：
# editable 让 `app.settings.BACKEND_ROOT` 仍解析到 /app（静态目录与日志路径依赖它）。
COPY backend/pyproject.toml backend/requirements.lock backend/README.md ./
COPY backend/src/ ./src/
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple \
        -r requirements.lock \
    && pip install --no-cache-dir --no-deps -e . \
    && pip check

# 静态资源：Vite 构建产物由 FastAPI 托管（<后端根>/static）。
# 只复制 build 结果，`/src`、`node_modules` 等不会进入运行镜像。
COPY --from=frontend /build/frontend/dist/ /app/static/

COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh

# 非 root 运行；$DATA_DIR 由平台注入并持久化（照片写到 $DATA_DIR/uploads）。
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/var \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# 入口：检查 DATABASE_URL → init-db → migrate → exec uvicorn（监听 0.0.0.0:$PORT）。
ENTRYPOINT ["/app/docker-entrypoint.sh"]
