# Stage 20C-2 Phase 1：平台通信验证与最小闭环（2026-12-25）

**分支**：`feat/stage20c-avatar-worker`；**线上版本**：v39（未部署，未改动生产环境）；
**生产数据库**：未连接、未迁移；**费用**：$0.00（未调用任何付费 API）。

## 一、平台能力核实（基于 `appdeploy` CLI / 公开文档，不凭猜测）

| 能力 | 核实结果 | 依据 |
|---|---|---|
| 同项目多容器/多服务 | **不支持** | `appdeploy --help` 无此概念；`deploy --dry-run` 单源码包 + 单 Dockerfile + 单端口（`--port`）；CLI `cmd_deploy`/`cmd_restart`/`cmd_rollback` 按项目操作 |
| 独立 CPU/RAM 配额 | 每项目固定 1 核 / 1GB（`status` 的 `limits`）；项目上限 3 个（`whoami.max_projects=3`） | `appdeploy --json status`、`whoami` |
| 共享 PostgreSQL | 每项目 `db create` 一个库并注入 `DATABASE_URL`；**`DATABASE_URL` 为保留环境变量**（`RESERVED_ENV`），CLI `env set` 明确拒绝设置；平台文档无跨项目数据库共享/授权接口 | CLI `RESERVED_ENV`、`cmd_env`、平台 guide 页 |
| 共享持久化文件 | 每项目独立 `$DATA_DIR`（本地卷）；无共享卷/对象存储接口；公开文档称只有 `$DATA_DIR` 在重启/重发后保留 | CLI/guide「数据写 `$DATA_DIR`」 |
| Worker 独立重启 | 支持项目级 `restart` / `rollback` / `deploy` | CLI |
| Worker 健康检查 | 平台对每个项目做 HTTP 健康检查（启动后 60s 内 `$PORT` 响应）；纯 Worker 需自带最小 HTTP 端点 | guide「监听 `0.0.0.0:$PORT`，60 秒内」 |
| 服务间私有网络 | 无服务发现/私有网络说明；项目间只能通过公网 `https://<name>.app.medscu.cn` | CLI/guide |
| 镜像构建限制 | 10 分钟上限；构建机无法访问 GitHub / Docker Hub 官方源，pip 使用清华镜像；`python:3.12-slim` 为平台已缓存基础镜像 | guide/SKILL |

**结论**：平台是单项目单容器模型。跨项目 Worker 无法直接读 Web 的数据库或 `$DATA_DIR`，
因此采用 **方案 A（独立 Worker + Web 认证文件传输接口）**：Worker 项目仅配置
`AVATAR_WEB_BASE_URL` + `AVATAR_WORKER_TOKEN`，通过 HTTPS 调用 Web 内部接口领取任务、
心跳、上传 GLB、写回结果；Web 仍是数据库与私有文件的唯一所有者。Worker 无需接触数据库、
无需共享磁盘、无需平台新增能力；跨项目通信走平台已有的公网 HTTPS。独立 Worker 项目
自带 `GET /health` 最小 HTTP 端点以满足平台健康检查（不暴露业务 API）。

方案比较：
- **A（采用）**：改动最少、无需平台新功能；Worker 只持有服务令牌；私有文件、数据库、
  路径计算全部留在 Web；噪声：GLB 约 0.5 MB 经 HTTPS 回传可接受。
- B（共享 PostgreSQL + 私有对象存储）：平台不支持共享 DB 注入与对象存储，不可行。
- C（外部独立计算服务）：需要额外服务器/部署渠道，超出当前平台边界，不采用。
- 同容器加载 Anny/Torch：已实测 1GB 余量仅 ~3%，明确禁止。

## 二、方案 A 实现（已完成并测试）

Web 端（`src/app/api/worker_bridge.py`，前缀 `/api/internal/worker/`）：
- 认证：环境变量 `AVATAR_WORKER_TOKEN`（≥16 字符）→ 请求头 `X-Worker-Token`，恒定时间比较；
  未配置或错误一律 **404**（不泄露端点）。全局 CSRF 中间件仅在该前缀且令牌正确时放行，
  其余所有接口的 CSRF 规则保持不变。
- 接口：`GET /health`；`POST /jobs/claim?worker_id=&max_attempts=&reclaim_stale_seconds=`
  （复用 `claim_next_job` 的 `FOR UPDATE SKIP LOCKED`、过期回收、最大次数）；
  `POST /jobs/{id}/heartbeat`；`POST /jobs/{id}/glb?worker_id=`（仅 `glTF` 魔数、≤4MB，
  服务端按 job 的 user/avatar/version 计算私有路径 `avatars/<u>/<a>/<v>/mesh/mesh.glb`，
  **忽略客户端任何路径提示**）；`POST /jobs/{id}/complete`（写回拟合尺寸、误差、参数、摘要）；
  `POST /jobs/{id}/fail`。所有更新限定 `job.status='running' AND worker_id=...`，错误 worker
  或旧任务返回 404，不会覆盖其他用户/版本。
- 新增 `.env` 变量名：`AVATAR_WORKER_TOKEN`（Web 与 Worker 共享；只在平台 `env set` 注入）。

Worker 端（`src/app/avatar_worker/`）：
- `http_transport.py`：`HttpBridge`（标准库 urllib，不新增依赖；令牌只放请求头，不写日志）；
- `runner.py`：`run_one_job_http` / `run_worker` 按 `AVATAR_WEB_BASE_URL` 自动切换 HTTP 模式；
  复用相同 Anny 拟合、精确测量、心跳、错误码与单次运行语义；
- `health.py`：`GET /health` 最小 HTTP 服务（在 `$PORT` 后台线程监听，供平台健康检查）；
- `settings.py`：新增 `AVATAR_WEB_BASE_URL`、`AVATAR_WORKER_TOKEN`、`AVATAR_WORKER_HEALTH[_PORT]`
  环境变量；`--check-health` 可测试 Web 桥连通性。

## 三、验证结果（标准 PG16 测试库 `ai_wardrobe_test`）

| 测试 | 结果 |
|---|---|
| `tests/test_worker_bridge.py`（7 项：令牌缺失/错误 404、未配置关闭、claim→heartbeat→GLB→complete 全流程、服务端私有路径落盘与所有者可读/他人 404、非 GLB 拒绝、fail、过期回收、路径注入/错误 worker/超大体拒绝、普通接口 CSRF 不受影响） | **7 passed** |
| `tests/test_avatar_worker.py` 新增 3 项（HTTP 进程内桥真实 Anny 拟合且无 DB/不触碰本地盘；Worker `/health`；**真实 uvicorn Web + 独立 Worker 子进程仅凭 bridge URL+token、无 `DATABASE_URL`/`UPLOAD_ROOT` 环境变量完成真实拟合并回传 GLB**） | **3 passed**（原有 8 项仍通过） |
| 回归：`test_worker_bridge.py` + `test_api_avatar.py` + `test_api_photos.py` | **98 passed** |

## 四、下一步（Phase 2）与需要确认事项

Phase 2 目标：正式 React 网站「我的形象 → 上传照片」上传/预览/删除私有照片（无需先填三围）。
上线 Phase 2 需要：
1. **生产迁移 008**（新增 6 张 avatar 表 + `photo_file_deletions` reason 扩展；已有 001–007 验证，
   迁移由容器入口 `backup-db → migrate` 自动执行并提供备份；本轮未执行、未连接生产库）。需要批准在生产执行。
2. **部署 v40**：需要把本分支改动（008 迁移 + `/api/avatars` API + 前端页面）部署到 `ai-wardrobe`。
   当前生产 v39 尚未包含这些代码。请确认可合并/部署到 `mvp/two-day` 并发布。
3. Phase 3 才需要新建第二个 appdeploy 项目 `avatar-worker`（Worker 镜像、构建时间与平台 10 分钟
   限制需实测）并配置 `AVATAR_WEB_BASE_URL`、`AVATAR_WORKER_TOKEN`。
