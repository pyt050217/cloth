# 部署指南（ai-wardrobe）

本文说明如何把 AI Wardrobe 发布到学生应用部署平台，以及发布、重启、看日志、
故障恢复与回滚的操作方式。所有密钥只通过平台环境变量注入，任何命令都不打印取值。

> 平台 CLI 的权威用法以 `appdeploy --help` 为准；本文与之一致。

## 1. 部署架构

单容器、多阶段 Docker 构建，运行一个 Uvicorn 进程：

```
浏览器
  │  HTTPS（平台域名 https://<项目名>.app.medscu.cn）
  ▼
平台反向代理（TLS / 路由 / 端口注入）
  ▼
容器：uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1
  ├─ FastAPI：/api/* 业务接口（认证、衣橱、照片识别、穿搭、购衣建议）
  ├─ 静态托管：/ 与 /assets/* 返回 Vite 构建产物，其余前端路由 SPA 回退
  └─ /docs、/openapi.json：FastAPI 自带文档
  ▼
PostgreSQL（平台数据库，DATABASE_URL 注入）
  ▼
$DATA_DIR/uploads（持久化照片；容器重建后保留）
```

- **构建阶段**：`node:22-slim` 用 `npm ci` + `npm run build` 生成 `frontend/dist`。
- **运行阶段**：`python:3.12-slim`，安装 `requirements.lock` 固定版本，把 Vite 产物
  复制到 `/app/static`，以非 root 用户运行。
- 平台使用 Docker 旧构建器：Dockerfile 不含 BuildKit 专属语法。
- 单 worker 是刻意选择：限流计数在进程内，单实例时口径一致且无额外依赖。

## 2. 平台控制台配置

| 项 | 值 / 做法 |
|---|---|
| 项目名 | `ai-wardrobe`（全平台唯一，决定网址） |
| 端口 | 平台注入 `PORT`，容器监听 `0.0.0.0:$PORT` |
| 数据库 | 控制台或 `appdeploy db create` 开通 PostgreSQL |
| 环境变量 | 在控制台或 `appdeploy env set` 设置，见第 3 节 |
| 持久化 | 平台提供 `DATA_DIR`，照片写入 `$DATA_DIR/uploads` |
| 资源 | 1 核 / 1 GB，单容器 |

## 3. 环境变量清单（只列名称）

平台自动注入、不要手动设置：

- `PORT`
- `DATA_DIR`
- `DATABASE_URL`
- `LLM_BASE_URL`
- `LLM_API_KEY`

应用读取（可选或部署时设置）：

| 名称 | 说明 |
|---|---|
| `DEEPSEEK_MODEL` | 文本模型名，部署值 `deepseek-v4.1-flash` |
| `VISION_MODEL` | 视觉模型名，部署值 `qwen3.5-27b` |
| `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` | 可选；缺省回退 `LLM_*` |
| `VISION_BASE_URL` / `VISION_API_KEY` | 可选；`VISION_API_KEY` 依次回退 `LLM_API_KEY`、`DEEPSEEK_API_KEY` |
| `UPLOAD_ROOT` | 可选；部署默认 `$DATA_DIR/uploads` |
| `FRONTEND_DIST` | 可选；部署默认 `<后端根>/static` |
| `COOKIE_SECURE` | 线上 HTTPS 设为 `1` |
| `RATE_LIMIT_PER_MINUTE` | 每个访客每窗口的模型请求上限，默认 20 |
| `RATE_LIMIT_WINDOW_SECONDS` | 限流窗口秒数，默认 60 |
| `TRUSTED_PROXY_CIDRS` | 可信反代网段；未设置则不信任任何 `X-Forwarded-For` |

密钥只通过 `appdeploy env set KEY=VALUE`（或控制台）设置，绝不写入代码或提交。

## 4. 数据库初始化过程

容器启动时 `docker-entrypoint.sh` 依次执行：

1. 检查 `DATABASE_URL`，缺失则打印错误并以非零状态退出，不启动服务。
2. 创建 `$DATA_DIR/uploads`。
3. `python -m app init-db`：幂等建表，**不删除数据**，已存在结构保持不变。
4. `python -m app backup-db`：**有未应用迁移时**先用 `pg_dump` 把当前库只读导出到
   `$DATA_DIR/backups/`（文件名含版本号与 UTC 时间戳）；没有待应用迁移则跳过。
   导出失败（缺 `pg_dump`、非零退出、空文件）会拒绝启动，绝不在未备份时迁移。
5. `python -m app migrate`：按版本执行未应用的迁移，每个迁移单事务，失败即回滚。
6. `exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1`。

任何初始化、备份或迁移失败都以非零状态退出，健康检查不会假通过。重复启动是安全的：
`init-db` 与 `migrate` 都是幂等的。安全边界：无 `DROP DATABASE`、无
`reset_public_schema`、不改历史迁移、不自动导入本地数据。

> **迁移前备份的位置**：备份写到 `$DATA_DIR/backups/`（持久卷），与照片同在
> 持久化目录，容器重建后仍在。需要人工取回时可在容器内查看该目录；生产库
> 不对公网开放，因此备份不在仓库或本地保存。

> **首次部署顺序**：部署入口会执行数据库初始化。因此正确顺序是
> **先开通数据库（`appdeploy db create`），再首次 `deploy`**。平台在部署/重启时
> 才注入 `DATABASE_URL`，首次部署前若数据库尚未开通，容器会因缺少
> `DATABASE_URL` 而拒绝启动并在日志中说明。

## 5. 模型配置

- 文本模型 `deepseek-v4.1-flash`，视觉模型 `qwen3.5-27b`，均通过 OpenAI 兼容代理调用。
- 地址与密钥优先读 `DEEPSEEK_*` / `VISION_*`；部署平台只注入 `LLM_BASE_URL`、
  `LLM_API_KEY`，代码显式回退（见 `backend/src/app/settings.py`）。
- 仍拒绝公网 `api.deepseek.com`；配置错误只报变量名，不打印取值。
- 模型不可用时接口返回 503，前端显示可读提示，不编造结果。

## 6. 照片持久化

- 部署时照片写到 `$DATA_DIR/uploads`（由 `UPLOAD_ROOT` 决定），容器重建后仍保留。
- 真实用户照片不会进入镜像或源码包：`.dockerignore` 与 `.deployignore` 都排除
  `backend/var/`（本地照片保留，不会被删除）。
- 照片只经认证接口 `/api/photos/...` 读取，**不通过任何 StaticFiles 暴露**。

## 7. 发布与重启

```bash
# 在 project/ 目录（部署根目录）
appdeploy --json deploy --name ai-wardrobe      # 首次
appdeploy --json deploy                         # 之后
appdeploy --json restart                        # 只改环境变量后重启
appdeploy --json status                         # 网址、版本、最近部署
```

发布前可先试运行，确认文件清单：

```bash
appdeploy --json deploy --name ai-wardrobe --dry-run
```

## 8. 日志查看

运行日志输出到标准输出，由平台收集：

```bash
appdeploy --json logs --tail 200     # 运行日志
appdeploy --json logs --build        # 构建日志
```

日志不记录密钥、Cookie、Authorization 或请求体；异常行带请求 ID，便于定位。

## 9. 故障恢复

| 现象 | 排查 |
|---|---|
| 启动即退出，日志提示缺少 `DATABASE_URL` | 先 `appdeploy db create`，再 `deploy` / `restart` |
| 启动日志 `init-db` / `backup-db` / `migrate` 失败 | 看日志中的库名与错误；迁移不一致会安全拒绝，按提示核实版本来源；备份失败则修复后重发（旧版本仍在线） |
| `HEALTHCHECK_FAILED` | 确认监听 `0.0.0.0:$PORT`，启动未阻塞在耗时操作 |
| 模型接口 503 | 检查 `LLM_*` / `DEEPSEEK_*` / `VISION_*` 与模型名；确认额度 |
| 模型接口 429 | 访客触发限流；按需调整 `RATE_LIMIT_PER_MINUTE`，或等窗口结束 |
| 照片看不见 | 确认 `UPLOAD_ROOT` 指向 `$DATA_DIR/uploads` 且目录可写 |

## 10. 回滚

```bash
appdeploy --json rollback            # 回到上一个成功版本
appdeploy --json rollback --to <部署ID>
```

新版本部署失败时旧版本仍在服务；数据库迁移是向前累加的，回滚代码不会回滚数据，
如涉及不兼容迁移需单独评估。`appdeploy destroy` 会删除项目与数据库，仅由负责人确认后执行。

## 11. 本地验证

```bash
cd backend
.venv/bin/python -m pytest -q          # 需要独占测试库 ai_wardrobe_test
pip check
cd ../frontend && npm run build
```
