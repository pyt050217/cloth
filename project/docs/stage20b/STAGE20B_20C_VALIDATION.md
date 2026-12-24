# Stage 20B 迁移验证与 Stage 20C 部署可行性验证报告（2026-12-24）

**范围**：本报告只记录在标准 PG16 测试库 `ai_wardrobe_test` 与本机 WSL 研究环境中的验证；
未连接或修改生产数据库，未修改生产 Dockerfile/requirements.lock，未安装依赖，未下载模型，
未调用付费 API，未部署，`TRYON_ENABLED = false` 未变。

**基线**：Git `f7c55de`（`mvp/two-day`），PiAPI 余额 `$3.171`，剩余正式集成测试预算 `$0.12` 未动。

---

## 第一部分：Stage 20B 数据库迁移验证

### 1.1 迁移审查与最终改动

审查 `008_avatar_schema.sql` 与回滚脚本后，在移入 `db/migrations/` 时做了以下加固：

| 问题 | 加固 |
|---|---|
| `avatar_versions.confirmed` 状态未强制 `user_confirmed=true` | CHECK 改为 `(status in ('confirmed','superseded') and user_confirmed) or (status not in (...) and not user_confirmed)` |
| `avatar_version_photos → avatar_photos` 使用 `RESTRICT` 会阻塞「删除用户」时父表级联顺序 | 改为 `ON DELETE NO ACTION`：同一语句中版本级联删除关联行后可正常删用户；单独硬删仍被版本引用的照片仍被拒绝（测试验证） |
| `avatar_version_photos` 不允许同版本多个 `extra` 照片 | 改为部分唯一索引 `(avatar_version_id, role) WHERE role <> 'extra'` |
| `avatar_assets` 软删除后无法重新登记同类资产 | 改为部分唯一索引 `(avatar_version_id, asset_kind) WHERE deleted_at IS NULL` |
| 照片/资产路径约束可被 `..` 或非 UUID 目录绕过 | 收紧为 `^avatars/<uuid>/photos/<safe-name>$` 与 `^avatars/<uuid>/<uuid>/<ver>/(mesh|views|realistic)/<safe-name>$`（文件名不允许以 `.` 开头） |
| `consent_third_party_ai` 只记版本文本与时间，无法证明当时展示的告知文本内容 | 新增 `consent_text_sha256 bytea(32)`，为 true 时与版本文本、时间必须齐全且长度 32；审计可核对文本哈希 |
| 普通清理 reason 可能把 `avatars/` 路径（含历史版本网格/写实图）入队 | 新增 `photo_file_deletions_avatar_path_check`：`avatars/` 路径只允许 `avatar_photo_deleted`/`avatar_photo_expired`（仅 `photos/`）或 `avatar_asset_discarded`（仅 `(mesh|views|realistic)/`）；普通 reason 不得触碰 `avatars/` |
| 回滚脚本需覆盖新约束 | 回滚脚本同步 `drop constraint if exists photo_file_deletions_avatar_path_check` |

保留的语义：
- 一个用户一个 `avatars` 行（`user_id` 唯一）；多历史版本（`(avatar_id, version_no)` 唯一）；
- 每用户至多一个 `is_current` 版本（部分唯一索引），且仅 `confirmed + user_confirmed=true` 可为当前版本；
- 未确认版本不可试穿；`superseded` 保留历史，`confirmed_at/superseded_at` 与状态一致；
- 照片软删除（`deleted_at`）不影响版本与资产；`photo_reference_id` 使用列级 `ON DELETE SET NULL (photo_reference_id)`；被 `avatar_version_photos` 引用的照片硬删除被拒；
- 跨用户通过组合外键 `(user_id, xxx_id)` 拒绝；
- 照片、网格/三视角/写实图分别在 `avatar_photos` 与 `avatar_assets` 独立管理。

### 1.2 迁移同步

- `backend/src/app/db/migrations/008_avatar_schema.sql`（正式迁移，已从 `docs/stage20b/` 移入）；
- `backend/src/app/db/schema.sql` 同步全部 6 张新表、索引与约束（`photo_file_deletions` 的 reason 与路径绑定约束直接写入表定义）；
- `docs/stage20b/008_avatar_schema.sql` 删除，回滚草案保留为 `docs/stage20b/008_avatar_schema_rollback.sql`（仅测试/演练）。

### 1.3 测试结果（标准 PG16 `ai_wardrobe_test`）

环境：`TEST_DATABASE_URL=postgresql://ai_wardrobe@127.0.0.1:5432/ai_wardrobe_test`，`DATABASE_URL=postgresql://ai_wardrobe@127.0.0.1:5432/ai_wardrobe`（仅用于 guard 测试，未连接/修改生产库）。

| 测试 | 结果 |
|---|---|
| 新增 `tests/test_db_migration_008.py`（18 项）：发现与建表、init-db 与 007→008 结构一致、旧数据保留、SQL 重复执行、回滚脚本→再升级、唯一约束、每用户单当前版本、状态与确认一致性、跨用户 FK 拒绝、删除用户级联、软删照片保留版本/资产、硬删被引用照片被拒、硬删未引用照片仅置空引用、资产软删后重生成、路径/kind CHECK、授权成对与可审计、拟合任务幂等与状态时间约束、删除队列 reason/path 绑定 | **18 passed** |
| 原有迁移/备份/守卫测试：`test_db_init_and_migrate.py`、`test_db_migration_safety.py`、`test_db_backup.py`、`test_db_migration_007.py` | **35 passed** |
| 全量后端测试（含数据库与非数据库，两项 URL 均设置） | **1411 passed, 1 warning**（1017 s，Starlette/httpx 弃用警告） |
| 生产库连接 | 无；`test_db_guard_live` 仍以只读方式验证生产库拒绝清理，未写入 |

迁移/回滚/幂等结论：通过；生产迁移未执行，需另行审批。

---

## 第二部分：Stage 20C 部署可行性验证（研究环境，不改生产依赖）

### 2.1 最小依赖清单

从研究 venv 实测（Python 3.12.3，CPU 版 torch）：

| 包 | 版本 | 体积（site-packages） | 许可 | 说明 |
|---|---|---:|---|---|
| `anny` | 0.6.2 | 103.6 MB（含 `data/mpfb2` 64.5MB、`data/cached` 17.1MB、`data/soma` 16.6MB、`faceunits01` 1.0MB、`keypoints` 1.7MB、`topology` 1.8MB） | 代码 Apache-2.0；mpfb2/faceunits01 CC0；soma Apache-2.0；不使用 smplx | 必需 |
| `torch` | 2.16.0+cpu | 827 MB | Apache-2.0 等 | 必需（Anny 可微前向） |
| `numpy` | 2.5.5 | 35 MB | BSD-3-Clause | 必需 |
| `scipy` | 1.18.1 | 88 MB | BSD-3-Clause | 必需（ConvexHull） |
| `trimesh` | 5.2.5 | 4.5 MB | MIT | 必需（网格几何检查/导出） |
| `roma` | 1.8.1 | 0.3 MB | BSD-3-Clause | Anny 声明依赖 |
| `safetensors` | 0.8.0 | 1.3 MB | Apache-2.0 | Anny 声明依赖 |
| `warp-lang` | 1.20.1 | 383 MB | Apache-2.0 | Anny 声明依赖；本拟合路径未直接 import，但 Anny 安装声明依赖，需在 20C 确认能否剔除（若剔除需验证 Anny import/运行不失败） |
| `psycopg` | 3.3.10 | 已在生产 venv | — | worker 访问测试/正式库 |
| 其他 Anny 传递依赖 | `Pillow`、`requests`、`pyyaml` | Pillow 已在生产；requests/pyyaml 各 ~1MB | — | 仅用于其他模块，可要求安装 |

最小集合（按拟合路径实际 import）：`anny==0.6.2`、`torch==2.16.0+cpu`、`numpy`、`scipy`、`trimesh`、`roma`、`safetensors`；`warp-lang` 视 Anny 安装/启动是否强制而定。体积合计约 **1.06 GB–1.44 GB**（含 torch 与 warp）；远超现有 84MB 后端 venv 与平台上传压缩包 100MB 上限，**不能走源码包上传**，只能在镜像构建阶段从国内镜像源安装（构建限时 10 分钟需实测）。

### 2.2 Anny 数据资产加载时间与体积

`out/bench_load.json`（研究 venv，冷启动新进程，10 线程默认）：
- import `anny` + `torch`：2.87 s；Anny 模型加载：1.50 s；首次 forward：1.60 s；RSS：起点 11.6 MB → import 后 228.5 MB → 加载后 398.6 MB → 首次 forward 后 821.7 MB（VmHWM 821.7 MB）。
- Anny 包 103.6 MB，数据资产主要 `mpfb2` 64.5 MB、`cached` 17.1 MB（`anny.pth` 11.4 MB、`soma.pth` 6.5 MB）、`soma` 16.6 MB。
- 单线程 pinned 1 CPU 加载 0.67–0.70 s、首次 forward 1.07 s（Warp CPU kernel 已缓存）；缓存目录默认 `~/.cache/warp`（容器内需可写或预生成）。
- 注：研究 venv 的 `ANNY_CACHE_DIR` 未设置；生产需在镜像或 `$DATA_DIR` 预置 cache，避免首次运行写只读目录。

### 2.3 连续 3 个拟合任务（单线程、taskset 绑定 1 CPU）

`out/bench_fit3.json`（`fit('C', staged, max_stage_iters=(25,25,20,25))`，与 Stage 18/19 研究服务同一流程；未降低精度）：

| 案例 | 目标 | 耗时 | 迭代 | 全达标 | 最大/各项误差 cm | 进程 VmRSS / VmHWM MB |
|---|---|---:|---:|---|---|---:|
| M1_a_hourglass | H160 B88 W64 H94 SW37 | 31.18 s | 87 | ✅ | height +0.076, bust −0.212, waist −0.242, hip −0.063, shoulder +0.027 | 910.9 / 919.0 |
| M2_h152 | H152 B84 W68 H92 | 20.39 s | 68 | ✅ | height +0.134, bust/waist/hip 均在容差内 | 918.5 / 926.7 |
| M5_waist_plus6 | H160 B87 W75 H93 | 29.03 s | 95 | ✅ | 全部在容差内 | 919.1 / 927.1 |

总计 3 任务 81.3 s（含加载 0.7s），峰值 VmHWM **927.1 MB**，稳定后 VmRSS 919 MB。单任务 20–31 s，与第 17/18 阶段目标（优先 ≤30s）接近；M1 31.18 s 略超 30s（单线程/25+25+20+25 迭代设置下，非精度降级）。

### 2.4 Web + Worker 同容器同时运行 RSS 与响应

`out/bench_combined_web_worker.json`（真实 FastAPI 应用（生产 venv，无 Anny）运行在 127.0.0.1:8791，独立 worker 子进程运行真实 Anny 拟合并保持驻留；均绑定同一 CPU）：

| 指标 | 数值 |
|---|---:|
| Web 空闲 RSS（VmRSS/VmHWM） | 60.9 / 60.9 MB |
| Worker 峰值 VmHWM | 933.2 MB |
| Web + Worker 合计峰值（按实测采样） | **993.8 MB** |
| Web+Worker（idle + worker HWM） | 994.1 MB |
| `/api/health` 延迟（64 次采样，worker 拟合期间） | 中位数 24.5 ms，最大 41.3 ms，失败 0 |
| 是否 ≤ 1 GB | **是（但余量仅约 30 MB）** |

结论：同容器 Web + Anny worker 实测峰值 **993.8 MB**，未超过 1GB，但**安全余量仅 ~30 MB（3%）**；任何额外开销（请求体缓冲、日志、并发请求、Python 内存碎片、另一请求的临时对象、warp 缓存初始化、不同身材迭代上限）都可能触发 1GB OOM 重启。Web 响应在单核绑定下未阻塞（健康检查 24–41 ms，因 worker 独立进程不阻塞 Web 事件循环），但 CPU 争用明显（worker 占满 1 核时 web 延迟升高）。按用户要求「如果同容器方案超过 1GB 内存或影响 Web 响应，停止该方案，转为独立 Worker 设计」，虽然未超 1GB，但余量过小、无安全空间，**建议按超出预算风险处理，不采用同容器方案**，转独立 Worker 容器设计。

### 2.5 Worker 崩溃、重启、重复领取与幂等恢复

`out/worker_tests.json`（测试库 008 `avatar_fit_jobs` 表，真实 worker 子进程）：

| 场景 | 结果 |
|---|---|
| 两 worker 并发抢两个 queued 任务（`for update skip locked`） | 各领取一个，无重复；两任务均 succeeded（attempts=1，worker race-A/race-B）；第三个 worker 返回 `claimed: null` |
| Worker 领取后崩溃（SIGKILL，exit -9） | 任务保持 `running`（attempts=1，worker=crash-worker），`started_at` 保留 |
| 未到回收阈值的普通 worker | 不领取该 running 任务（`claimed: null`） |
| 心跳过期（模拟 5 分钟）后用 `--reclaim-stale 60` 重启 | 重新领取（attempts 增至 3），重新运行真实拟合 **succeeded**，结果 all_pass、elapsed 26.57 s；版本表写回拟合尺寸/参数 |
| 同一用户同一 `idempotency_key` 重复入队 | 数据库唯一约束拒绝（`duplicate_raise: true`），已有任务仅 1 条（同一个 job 可复用） |
| 不同用户同 `idempotency_key` | 互不冲突（008 测试覆盖） |

说明：崩溃回收需要心跳超时阈值与 attempts 上限（研究原型未设置上限，20C 正式实现需加最大重试次数与 `error_code=worker_timeout`/`crashed` 终态）。当前研究 worker 在任务间保持模型常驻（未重新加载），重启后需重新加载（实测 0.7–1.5 s + 2.9 s import，可接受）。

### 2.6 同容器方案 vs 独立 Worker 容器方案比较

| 维度 | A 同容器独立 worker 进程 | B 独立 Worker 容器/服务 |
|---|---|---|
| 峰值内存实测/预计 | Web 61MB + Worker 933MB = **994MB**（余量 ~30MB，单任务、单线程、无并发） | Worker 独占 ~933MB（+系统/缓存余量仍接近 1GB 限额；若平台单容器 1GB 需预留同样多；可申请更高内存或选更轻配置） |
| Web 响应 | 独立进程不阻塞事件循环，但 1 核共享时延迟从 ~5ms 升到 24–41ms | Web 不受 worker CPU/内存影响 |
| CPU | 1 核被 worker 长时间占满，Web 与 worker 竞争 | 各 1 核，互不干扰 |
| 部署/运维 | 单一应用，entrypoint 启动 uvicorn + worker；需控制 worker 并发=1、优雅退出、启动顺序 | 需平台支持第二容器/服务共享 PostgreSQL 与私有文件（`$DATA_DIR` 不共享），或 Web 提供内部鉴权二进制接口；运维与费用增加 |
| 失败隔离 | Worker OOM 可能触发整个容器重启（Web 同归于尽） | Worker 崩溃不影响 Web，仅任务重试 |
| 成本 | 仅现有 1 个应用额度 | 可能需第二个项目/更高资源配额（需平台确认） |
| 与 Anny 依赖 | 同一镜像安装 Anny（镜像体积 +1GB+，构建需实测 ≤10 分钟） | Worker 镜像含 Anny；Web 镜像保持轻量，可分别构建/发布 |
| 当前决策 | **不推荐直接上线**：实测余量 ~3%，任何波动即 OOM；不通过牺牲精度/砍依赖掩盖 | **推荐**：将 Anny 放在独立 worker；Web 侧仅做 API/队列/鉴权/私有存储 |

> 需要平台侧确认：是否有第二个容器/独立 worker 服务、是否能共享 PostgreSQL（已有）与私有文件存储（或由 Web 内部接口转发私有文件）；若平台只允许一个 1GB 容器，则真实 Anny 拟合无法在现有资源下端到端稳定运行，应保持「API + 队列 + 离线/研究 worker」而不上线真实拟合。

### 2.7 研究脚本与数据

工作区：`~/workspace/ai-wardrobe/research/v19-stage20c/`
- `scripts/bench_load.py`、`bench_fit3.py`、`bench_combined.py`、`research_worker.py`、`worker_tests.py`
- `out/bench_load.json`、`bench_fit3.json`、`bench_combined_web_worker.json`、`worker_tests.json`
- `logs/*.log`

（研究脚本只使用现有研究 venv，未安装任何包；未写生产目录。）

---

## 第三部分：建议与下一阶段计划

1. **Worker 架构建议**：采用独立 Worker（方案 B）承载 Anny 拟合；Web 进程不加载 Anny/torch。若平台暂时无法提供独立 worker，保持 20C 只实现上传/队列/API 与 mock，不启用真实在线拟合。
2. **依赖**：待项目负责人批准后再在 `.venv`/镜像安装（anny 0.6.2、torch 2.16.0+cpu、numpy、scipy、trimesh、roma、safetensors；确认 warp-lang 是否必须），并更新 `requirements.lock`；先测镜像构建时间与体积（当前 100MB 上传限制需评估）。
3. **精度不降级**：本次基准用与研究阶段相同的 `fit('C', staged, 25/25/20/25)`，未改任何损失/容差/测量口径；若上线遇到资源压力，不得通过减参数/放宽容差掩盖。
4. **Stage 20C 正式实施建议顺序**（待批准）：
   - 迁移激活已完成（测试库验证通过）；生产迁移另行审批；
   - 后端：avatar 私有存储扩展（`avatars/` 目录、`PhotoStorage` 守卫、删除队列 avatar reason 执行）、上传/质量检查/删除/读取 API、版本与确认 API、拟合任务 API（入队 + 状态查询）、当前已确认版本读取与试穿契约校验（`TRYON_ENABLED=false` 仅校验/mock）；
   - Worker：独立 worker 进程/容器入口（模型加载缓存、单并发、心跳、超时回收、最大重试、优雅退出、幂等键）；
   - 前端：正式 React 个人形象页（上传/参数/真实三维预览/外观编辑/确认保存/版本历史/试穿入口按当前版本）；
   - 测试：隐私审计（私人照片不入 Git/公开目录/报告/日志）、路径与鉴权测试、真实浏览器验收（Edge）。
5. **本轮未做**：生产迁移、生产依赖安装、Dockerfile/lock 修改、部署、付费 API、TRYON_ENABLED 开启。
