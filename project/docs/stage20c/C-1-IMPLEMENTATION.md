# Stage 20C-1 独立人体建模 Worker 架构实施报告（2026-12-25）

**分支**：`feat/stage20c-avatar-worker`（由 `mvp/two-day` 切出；不推送 main）
**状态**：Web 侧私有照片/版本/拟合任务 API 与独立 Worker 代码、测试已完成；仅在标准 PG16
测试库 `ai_wardrobe_test` 验证；**未执行生产数据库迁移、未连接生产数据库、未修改生产
Dockerfile、未部署、未开启 TRYON_ENABLED、未调用任何付费 API**。

---

## 一、平台架构调查结论

依据 `appdeploy --json status`、`appdeploy --help`、CLI 源码（`~/.local/bin/appdeploy`）
与 `appdeploy/SKILL.md`：

| 能力 | 平台现状 | 对独立 Worker 的影响 |
|---|---|---|
| 同项目多容器/多服务 | **不支持**：一个 appdeploy 项目 = 一个源码包 + 一个 `Dockerfile` + 一个端口（`--port`）、一个 `PORT`，部署/重启/回滚以项目为单位 | 独立 Worker 只能作为**第二个 appdeploy 项目**（独立构建、独立 1 核/1GB、独立重启） |
| 独立 CPU/RAM 配额 | 每项目固定 `limits: {cpu: 1.0, memory_mb: 1024}`（当前项目 `disk_mb: 2` 仅为配额字段） | Worker 项目同样 1 核/1GB；无法给单个项目单独加内存（需联系管理员） |
| 共享 PostgreSQL | 每项目 `db create` 一个数据库并注入各自的 `DATABASE_URL`；当前项目 `has_database=true`（`p_ai_wardrobe`） | 第二个项目默认拿不到同一 `DATABASE_URL`；要让 Worker 访问**同一数据库**，需要在 Worker 项目用 `appdeploy env set DATABASE_URL=...` 注入相同连接串（注意 `DATABASE_URL` 属于 `RESERVED_ENV`，不能用 env set 覆盖）——**该点需要平台管理员确认可行方式**（例如共享数据库授权或平台支持跨项目数据库引用） |
| 共享持久化文件存储 | 每个项目独立 `$DATA_DIR`，容器内本地卷；CLI/文档均无跨项目共享卷/对象存储 | Worker 不能直接写 Web 的 `$DATA_DIR/uploads`；两种合规替代：① Worker 通过 Web 的**内部鉴权接口**下载/上传私有文件（不经公网公开目录）；② Worker 只存数据库参数+测量结果，由 Web 侧渲染/导出网格（但 Anny 只在 Worker 镜像里，需要把 GLB 传回 Web）。本次实现让 Worker 直接按相同 `UPLOAD_ROOT` 布局写文件，用于同机/共享卷场景；生产跨容器时改为经由 Web 内部接口（见第五节） |
| Worker 独立重启/健康检查 | 支持项目级重启（`restart`）与 HTTP 健康检查（60s 内响应 `$PORT`） | Worker 无 HTTP 端口，会被平台健康检查判失败；需要 Worker 项目暴露一个**极简本地 HTTP 健康端点**（仅 `/health` 返回 200，不对外提供业务 API），或由平台确认非 HTTP 服务支持方式 |
| 服务间私有网络通信 | CLI/文档未提供服务发现；项目 URL 为公网 `https://<name>.app.medscu.cn` | 跨项目私有网络需平台确认；当前只能通过公网 HTTPS + 内部签名/令牌做服务间调用 |

**结论**：平台是「单项目单容器」模型。Stage 20C-1 代码按独立 Worker 进程/独立镜像设计
（`python -m app.avatar_worker`，不含 Web 依赖、不加载 Anny 到 Web 进程），同一套 DB 队列协议
既支持「独立 appdeploy 项目」（跨容器需解决共享 DB 凭据、文件传输与健康检查，见第五节），
也能在本机/同机测试中用于独立进程验收。**未擅自采用同容器方案**。

---

## 二、Web 服务实施

新增（均复用既有 Cookie 会话、`current_user`、全局 CSRF 中间件、统一错误包
`{error,message,details}`、`PhotoStorage`、`storage/images.normalize_image`）：

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/avatars/consent-notice` | 返回第三方 AI 处理告知文本与版本（当前不上传第三方：文本明确「仅私有存储、未来另行同意」） |
| POST | `/api/avatars/photos` | 上传私有照片（face/front_full_body/side_full_body/back_full_body；JPG/PNG/WebP；5MB；去 EXIF 重编码），返回质量报告与授权记录 |
| GET | `/api/avatars/photos` | 当前用户未删除照片列表 |
| GET | `/api/avatars/photos/{id}` | 仅本人可读的二进制流（`Cache-Control: private, no-store`、`nosniff`、`no-referrer`）；他人/不存在/已删统一 404 |
| DELETE | `/api/avatars/photos/{id}` | 软删除（`deleted_at`）+ `avatar_photo_deleted` 清理入队；不删版本与资产 |
| GET/POST | `/api/avatars/versions` | 版本列表 / 创建草稿版本（下一 `version_no`；记录 `user_inputs`、`parameter_sources`、`measurement_caliber`、`appearance_config`、照片引用；越界目标明确 422 `avatar_out_of_range`，不裁剪） |
| GET/PATCH | `/api/avatars/versions/{id}` | 读取版本（含 assets、jobs）/ 仅 `draft` 或 `fit_failed` 可修改输入与外观 |
| POST | `/api/avatars/versions/{id}/fit` | 提交拟合任务（必填 `idempotency_key`）；重复键返回同一任务 `idempotent_replay=true`；同版本已有进行中任务返回 409 `avatar_fit_in_progress` |
| POST | `/api/avatars/versions/{id}/confirm` | 仅 `fit_ready` 可确认；同一事务把旧当前版本置 `superseded`，新版本 `confirmed + is_current + user_confirmed` |
| POST | `/api/avatars/versions/{id}/discard` | 仅未确认草稿/失败/待确认可放弃；资产软删并入队 `avatar_asset_discarded`；照片不动、历史版本不动 |
| GET | `/api/avatars/assets/{id}` | 仅本人可读的派生资产二进制（GLB 等） |
| GET | `/api/avatars/jobs/{id}` | 任务状态（仅本人） |
| GET | `/api/avatars/current` | 当前已确认版本契约（无已确认 → 409 `avatar_not_confirmed`） |
| POST | `/api/avatars/tryon/validate` | 试穿绑定校验：仅接受当前已确认 `avatar_version_id`；旧版本 409 `avatar_version_stale`；携带上次试穿/外部人物图字段 400 `rejected_chained_person_input`；`TRYON_ENABLED=false` 不生成图片 |

安全与隐私：
- 所有查询带 `user_id`；跨用户读取返回 404。
- 私有文件只写 `$UPLOAD_ROOT/avatars/<user>/photos/<uuid>.<ext>` 与
  `avatars/<user>/<avatar>/<ver>/(mesh|views|realistic)/<file>`；`ensure_cleanable` 拒绝
  `avatars/`，普通清理 reason 不可入队（DB 约束 + 存储守卫双重防护）。
- 上传照片 `consent_third_party_ai` 默认 false；为 true 时记录 `consent_text_version` +
  `consent_text_sha256` + 时间，供审计核对告知文本；未知版本被拒。
- 质量检查为确定性图像统计（分辨率/构图比例/亮度/对比度/清晰度）；单人、全身、遮挡、
  角度、姿态、宽松衣物、透视畸变明确列为「需用户自行确认」，**不伪装成自动识别**。
- 错误码新增并登记在 `api/errors.py`：`avatar_not_confirmed`(409)、`avatar_version_stale`(409)、
  `rejected_chained_person_input`(400)、`avatar_state_conflict`(409)、`avatar_out_of_range`(422)、
  `avatar_fit_in_progress`(409)。

---

## 三、独立 Worker 实施

入口：`python -m app.avatar_worker [--once] [--worker-id ID]`（`src/app/avatar_worker/`）

| 模块 | 职责 |
|---|---|
| `settings.py` | 仅从环境变量读取：`DATABASE_URL`、`AVATAR_WORKER_ID`、`AVATAR_WORKER_MAX_ATTEMPTS`(默认3)、`AVATAR_WORKER_STALE_SECONDS`(默认180)、`AVATAR_WORKER_POLL_SECONDS`、`AVATAR_WORKER_HEARTBEAT_SECONDS`、`AVATAR_WORKER_TORCH_THREADS`(默认1)、`ANNY_CACHE_DIR`、`ANNY_MODEL_DIR`、`UPLOAD_ROOT` |
| `engine.py` | Anny 0.6.2 女性拟合（Method C 分阶段 Adam：4 phenotype + 9 local changes）、可微 proxy、numpy/scipy 精确截面测量、网格几何检查、GLB 导出（Z-up→Y-up）；`skinning_method="lbs"`，不依赖 warp-lang |
| `runner.py` | 领取任务（DB `FOR UPDATE SKIP LOCKED`）→ 后台心跳线程 → 校验目标（与 Web 共用 `core.avatar.validate_targets`）→ 真实拟合 → 精确测量 → 写 GLB 资产（原子写）→ 写 `fitted_dimensions_cm` / `fitting_errors_cm` / `anny_parameters` / `result_summary` → 任务 `succeeded`、版本 `fit_ready`；异常统一记固定 `error_code`（不写异常文本/路径）并把版本置 `fit_failed` |
| `__main__.py` | CLI 退出码：成功 0；失败 1；缺配置 2 |

队列语义（`db/avatar.py::claim_next_job`）：
- 过期 `running`（心跳早于 `reclaim_stale_seconds`）：若 `attempts < max_attempts` 重置为 `queued`
  重新领取；否则置 `failed` + `error_code='worker_timeout'`，版本 `fit_failed`。
- `queued` 且 `attempts >= max_attempts` 直接置 `worker_timeout`，避免无限排队。
- 领取时 `attempts += 1`，因此总执行次数上限 = max_attempts（默认 3），不存在无限重试。
- `heartbeat_job` 按 `(job_id, status='running', worker_id)` 更新；任务被回收后旧 worker 心跳失败。
- `complete_job` / `fail_job` 均以 `(id, user_id, avatar_version_id, status='running')` 为条件，
  **不会修改其他用户或其他版本的数据**；不存在重复创建 `avatar_version`（版本由 Web 创建，
  Worker 只更新该版本）。
- 同一用户同一幂等键重复提交：Web 返回已有任务；DB 唯一约束兜底并发竞态。
- 失败保留 `error_code` 与脱敏 `result_summary`；异常文本不入库、日志仅记录 job/version/异常类名。

---

## 四、依赖与构建核实

| 问题 | 核实结论 |
|---|---|
| `warp-lang` 是否必要 | **不需要**：Anny 默认尝试 `warp_lbs`，失败回退 `lbs`（`anny/models/rigged_model.py:202-212`）。实测屏蔽 `warp` 导入并用 `skinning_method="lbs"`，拟合结果逐项一致（M1：height +0.076 / bust −0.212 / waist −0.242 / hip −0.063 / shoulder +0.027，与 warp 版完全相同），`warp` 未加载；并可将 256 个 local changes 缩到拟合实际使用的 9 个，使峰值 RSS 从 ~930 MB 降到 ~585 MB。风险：Anny 的 `pip` 元数据仍声明 `warp-lang`，安装时用 `--no-deps` 分项安装或构建镜像时排除它，需在镜像内验证 `import anny` 不报错（本地已验证无 warp 可运行）。 |
| Anny 能否不加载 warp 运行 | **可以**（见上）；`skinning_method="lbs"` 是 Anny 官方回退路径。 |
| Torch 是否可固定 CPU 版本 | **可以**：`torch==2.16.0+cpu`，CPU wheel URL 可访问（`https://download.pytorch.org/whl/cpu/torch-2.16.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl`，HTTP 200，223,049,694 字节），安装后约 827 MB。 |
| 模型数据能否随镜像构建 | **可以**：`anny` wheel 已包含 `data/mpfb2`(64.5MB, CC0)、`data/cached`(17.1MB)、`data/soma`(16.6MB)、`data/faceunits01`(1MB) 等共 103.6 MB；不运行时下载。首次以空 `ANNY_CACHE_DIR` 构建 `build_model_data`/`build_compact_model_data`/`load_data` 缓存（合计约 980 MB safetensors）耗时 **~100 s**（单核，峰值 RSS 3.5 GB — 仅构建/初始化阶段）；缓存就绪后加载 0.03–0.1 s、RSS 263 MB。镜像构建阶段可在 1GB 容器内不预构建缓存，运行时首次任务慢约 100 s 并写持久卷；或构建机内存足够时预构建。**注意**：空缓存首次构建 3.5GB RSS 无法在 1GB 平台容器中完成，生产需在构建镜像阶段（平台构建机限制未知）或单独初始化后放入持久卷。 |
| 是否满足 10 分钟构建限制 | 依赖安装体积大（下载 torch 223MB + anny 等，预计 2–4 分钟，需平台国内镜像/外网可达）；Anny 缓存预构建 ~100 s；预计总构建 5–8 分钟，**必须在真实平台构建验证**，若超时则去掉未使用的 requests/networkx 无法省（torch 依赖），需改用预构建 wheel/镜像策略。本轮未改生产 Dockerfile、未发起构建。 |
| 依赖锁定方案 | 新增 `backend/deploy/avatar-worker.requirements.lock`（独立 Worker 锁文件，`anny==0.6.2`、`torch==2.16.0+cpu`、`numpy==2.5.5`、`scipy==1.18.1`、`trimesh==5.2.5`、`roma==1.8.1`、`safetensors==0.8.0`、`Pillow==13.0.0`、`PyYAML==6.0.5`、`requests==2.34.2`、`filelock/fsspec/jinja2/MarkupSafe/mpmath/networkx/sympy/typing_extensions`、`psycopg[binary]==3.3.10`）；**不写入** `project/backend/requirements.lock` 与生产 Web 镜像，确保持久 Web 进程不加载 Anny/torch。 |
| Worker 镜像草案 | `backend/deploy/avatar-worker.Dockerfile`（仅设计交付，未被部署，也不影响现有 `project/Dockerfile`）：`python:3.12-slim` + 上述 lock + 源码 editable；不含 Web 前端构建。安装后体积估算：**约 1.14 GB**（torch 827 + anny 108 + scipy 88 + sympy 43 + numpy 35 + networkx 14 + Pillow 7 + 其余 ~20；另有 ~1.1 GB 为 wheel 层缓存，`--no-cache-dir`）。压缩上传不适用（镜像在平台构建）。 |
| Web 进程不加载 Anny 的保证 | 生产 `.venv` 无 anny/torch/numpy/scipy/trimesh（测试 `test_worker_cli_runs_as_separate_process` 断言 `find_spec('anny') is None and find_spec('torch') is None`），Web 进程只能通过 DB 队列与 Worker 交互。 |

---

## 五、验收测试结果

环境：标准 PG16 测试库 `ai_wardrobe_test`（`DATABASE_URL` 指向 `ai_wardrobe` 仅用于 guard 测试，未连接/修改生产库）。

### 5.1 Web API（生产 venv，无 Anny）：`tests/test_api_avatar.py`
**23 passed**：包含
- 三个 part 的验收前置：私有照片上传/质量报告/授权审计/本人读取 404 隔离/软删除入队且保留版本/列表隔离；
- 版本创建范围拒绝不裁剪、参数来源（`user_measured` vs `model_estimated`）、`measurement_caliber`、`photo_reference_id`、版本不覆盖；
- 任务幂等（同 key 复用、不同 key 不重复激活）、队列 `FOR UPDATE SKIP LOCKED`、最大尝试次数终止、超时回收、竞态；
- 确认前不可试穿/未确认不可 `current`、确认后旧版本 `superseded`、旧版本绑定 409、链式输入 400、用户隔离、草稿丢弃入队资产且保留历史/照片、已确认不可丢弃。

### 5.2 私有存储与清理：`tests/test_avatar_storage_cleanup.py` + `tests/test_cleanup_photos.py`
**30 passed**：路径格式与越界拒绝、符号链接逃逸、`avatars/` 永不被临时清理、按 reason 分派删除
（照片 reason 只删 `photos/`、资产 reason 只删废弃版本资产、跨 reason 被 DB 约束拒绝）、
照片删除与资产清理互不误删。

### 5.3 真实 Anny Worker（研究 venv，真实拟合，单线程 taskset 1 CPU）：`tests/test_avatar_worker.py`
**8 passed**（约 3.6 分钟）：
1. 真实拟合单任务端到端：排队→Worker 领取→Anny 拟合 23.8 s→版本 `fit_ready`、误差全部在容差内、写出真实 `mesh.glb`（>100KB，`glTF` 魔数，`model/gltf-binary`）→确认后 `/current` 可见（写实标准人物图未生成故 `person_reference=null`）；
2. 连续三个不同人体拟合：160/152/168 cm 三案例全部 `fit_ready`、各自误差达标、版本号 1/2/3 且参数不同；
3. 两个线程并发调用 `claim_next_job`（`FOR UPDATE SKIP LOCKED`）：各领不同任务，第三个拿空，无重复；
4. Worker 崩溃（领取后心跳过期）：普通 worker 不抢；`reclaim_stale_seconds=60` 恢复 worker 重新领取（attempts=2）并真实拟合 `succeeded`；max_attempts=1 时超时置 `failed/worker_timeout` + 版本 `fit_failed`；
5. 同幂等键重复提交：返回同一 job，`idempotent_replay=true`，Worker 只跑 1 次（第二次 `run_one_job` 返回 None，表内 1 条 job）；
6. 用户隔离：两个用户各自任务各自拟合，结果分隔路径不同，跨用户读资产/任务 404；
7. 私有照片删除 → 清理只删照片、网格仍保留；丢弃草稿 → 清理只删网格；
8. 独立进程：`python -m app.avatar_worker --once` 子进程真实完成拟合；同时断言生产 Web venv 无 anny/torch。

### 5.4 Worker 引擎基准（移植后的 `app.avatar_worker.engine`，单线程 1 CPU，预热缓存）
- 缓存已存在：加载 **0.09 s**，RSS 263 MB；
- M1_hourglass：**18.65 s**，87 次迭代，全部达标，峰值 VmHWM 579 MB；
- M2_h152：**11.95 s**，68 次，达标，峰值 584 MB；
- M5_waist_plus6：**17.01 s**，95 次，达标，峰值 586 MB；
- 三任务总计 49.7 s（含加载），峰值 RSS **586 MB**（较 Stage 20C 可行性测试的 933 MB 降低 37%）；
- 测量定义、损失函数、容差与研究阶段完全一致（仅 `skinning_method` 改为官方 `lbs` 回退 + 9 个拟合 local changes；误差数值与研究阶段逐位一致），**未降精度**。

结论：独立 Worker 进程 ~586 MB 峰值，可放入 1GB 容器并留 ~430 MB 余量；Web 进程（~61 MB）
独立运行、不加载 Anny。相比 Stage 20C 可行性的同容器 994 MB 方案，安全性显著提高。

### 5.5 全量后端测试
生产 Web venv（无 Anny/torch）全量运行：**1440 passed, 8 skipped**（8 项为 `test_avatar_worker.py`，
在设计上需研究 venv 真实 Anny 运行时执行，已在 5.3 单独通过 8/8；965.96 s）。
`test_api_avatar.py`、`test_avatar_storage_cleanup.py`、`test_cleanup_photos.py` 与既有全部测试均通过。

---

## 六、部署架构说明（建议）

```
浏览器 ──HTTPS──▶ Web 项目（appdeploy ai-wardrobe，1核/1GB，无 Anny/torch）
                     │  读/写 PostgreSQL（avatars/avatar_versions/avatar_photos/avatar_assets/avatar_fit_jobs）
                     │  私有文件 $DATA_DIR/uploads/avatars/...
                     ▼
              PostgreSQL 共享库
                     ▲
Worker 项目（appdeploy avatar-worker，1核/1GB，仅 Anny 拟合）── 轮询 avatar_fit_jobs
```

跨容器需要平台确认的三点（当前 CLI 能力范围内无法自行解决）：
1. **共享数据库凭据**：`DATABASE_URL` 是保留环境变量不能 `env set`；需要平台支持跨项目共享同一数据库，或管理员为 Worker 项目注入同一连接。
2. **私有文件传递**：Worker 写到自己的 `$DATA_DIR`，Web 读不到。可选方案：
   - A. Worker 把 GLB/测量结果通过 Web 的**内部鉴权接口**回传（需服务间令牌，通过平台 env 注入，不经公开目录）；本轮 Worker `runner.py` 已把文件写入抽象为 `PhotoStorage`，改成 HTTP 上传适配即可；
   - B. 平台若支持共享持久卷则直接挂同一 `UPLOAD_ROOT`（本实现的写路径即此布局）。
3. **健康检查/私有网络**：Worker 项目需暴露最小 `/health` 端口以满足平台 60s 健康检查（或平台支持无 HTTP 的 worker 服务），服务间调用需走 HTTPS + 令牌。

在上述 1–3 未确认前，不建议把 Worker 项目正式部署；本轮代码按独立进程可运行、可测试。

---

## 七、文件与提交清单

新增/修改（`feat/stage20c-avatar-worker` 分支）：
- `backend/src/app/core/avatar.py`（纯规则：范围/来源/告知/质量启发式）
- `backend/src/app/storage/photos.py`（`avatars/` 私有路径、守卫、专用删除）
- `backend/src/app/maintenance/cleanup.py`（avatar reason 分派）
- `backend/src/app/db/avatar.py`（版本/照片/资产/任务存储与安全队列领取）
- `backend/src/app/api/avatar.py`（Web API）
- `backend/src/app/api/errors.py`、`main.py`（错误码与路由注册）
- `backend/src/app/avatar_worker/{__init__,__main__,settings,engine,runner}.py`
- `backend/deploy/avatar-worker.requirements.lock`、`avatar-worker.Dockerfile`（设计交付）
- `backend/tests/{test_api_avatar,test_avatar_worker,test_avatar_storage_cleanup}.py`、`test_cleanup_photos.py` 增补
- `project/docs/stage20c/C-1-IMPLEMENTATION.md`（本报告）

未修改：生产 `project/Dockerfile`、`project/backend/requirements.lock`、`project/backend/pyproject.toml`、前端业务代码、`TRYON_ENABLED=false`、生产数据库、旧 v9 与 Stage 17–19 资产。
