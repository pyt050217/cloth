# AI Wardrobe 两天 MVP — 实施计划

**版本：1.4（衣物照片与视觉识别：同步 MVD 1.8；新增 cleanup-photos CLI 与照片相关路由）**
**状态：已获项目负责人批准，进入 TDD 实施。**
**决策依据：`project/docs/mvp-decisions.md`（下称 MVD）。本计划不重复产品讨论，只做任务分解。**
**分支：`mvp/two-day`**

> 关于 Superpowers：开工前已核查（`~/.claude/plugins/marketplaces/superpowers-marketplace` 只有 README/LICENSE，无已安装插件，`/plugin install` 未被执行），**Superpowers 插件与技能不可用**。
> 因此 `writing-plans`、`requesting-code-review`、`verification-before-completion` 无法作为技能调用。本文件按同等结构手工实现：
> 文件级任务、每任务测试命令、依赖图、验收标准、净工时估算、TDD 顺序，
> 并把代码评审与完工验证落成真实步骤（T7.3、T7.4）。不得声称调用了不存在的 Skill。

---

## 0. 执行约定

| 项 | 约定 |
|---|---|
| 工作目录 | `project/backend`、`project/frontend` |
| 后端解释器 | `project/backend/.venv/bin/python`（AGENTS.md：只能装在 `.venv`） |
| 后端测试 | `cd project/backend && .venv/bin/python -m pytest -q <路径>` |
| 前端构建 | `cd project/frontend && npm run build` |
| 数据库 | `DATABASE_URL`（运行库）、`TEST_DATABASE_URL`（测试库），只从环境变量读 |
| 模型接入 | **课程提供的 OpenAI 兼容代理**，不使用 `https://api.deepseek.com`。三个环境变量：`DEEPSEEK_BASE_URL`（如 `http://<代理地址>:3000/v1`）、`DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL`（当前 `deepseek-v4.1-flash`）；Endpoint `/chat/completions`；请求固定带 `chat_template_kwargs: {"thinking": false}`；标准库 `urllib`，不新增 `openai` 依赖；超时 15s、重试 1 次、错误抛 `ModelUnavailable`；密钥不打印、不写文件、不写日志 |
| 日志 | `project/logs/app.log`（JSON 行，已被 `.gitignore` 覆盖） |
| 提交粒度 | 每个任务完成并测试通过后提交一次，只 `git add` 该任务涉及的文件 |
| 禁止 | `git add -A/.`、`push`、`reset --hard`、`clean`、`checkout -- .`、`commit --amend`、创建 `.env`、Dockerfile、CI 配置 |

**TDD 顺序（每个任务内部）：** 写失败测试 → 跑测试确认 Red → 最小实现 → 跑测试确认 Green → 重构 → 再跑。

**并行纪律（subagent-driven）：** 见 §3 的分工表。每个工作流只碰自己名下的文件；跨流共享文件（`settings.py`、`main.py`、`pyproject.toml`、`requirements.lock`、`core/models.py`）由**集成负责人一人改**，其他流只读。

---

## 1. 目标文件结构（本期新增，全部在 `project/` 下）

```
project/backend/
  pyproject.toml                  [改] 增加 psycopg[binary]
  requirements.lock               [改] 重新生成
  src/app/
    settings.py                   [新] 环境变量读取与校验
    main.py                       [改] 装配路由、中间件、静态目录
    cli.py                        [改] init-db / db-check / serve / check / cleanup-photos
    core/
      models.py                   [新] 纯数据类（全项目共享词汇）
      garments.py                 [新] 最低字段、候选资格、待洗判定
      candidates.py               [新] 正常/待洗拆分
      looks.py                    [新] Look 结构、ID 白名单、缺项说明
      wear.py                     [新] 规则甲（每日 3 条）、规则乙（按天去重）、撤销决策
      cpw.py                      [新] Decimal CPW
    ai/
      client.py                   [新] urllib 传输、超时、重试、元数据脱敏
      prompts.py                  [新] 提示词与精简输入
      compose.py                  [新] 组请求、严格解析模型输出
    db/
      schema.sql                  [新] 建表 DDL
      connect.py                  [新] 连接与 DSN
      users.py                    [新]
      sessions.py                 [新]
      locations.py                [新]
      garments.py                 [新]
      outfits.py                  [新]
      wears.py                    [新] 事务、advisory lock、幂等
      logs.py                     [新] model_calls、event_logs
    api/
      security.py                 [新] PBKDF2、令牌哈希
      deps.py                     [新] current_user
      errors.py                   [新] 统一错误响应
      middleware.py               [新] 请求日志
      auth.py                     [新] 注册/登录/登出/me
      garments.py                 [新] 衣橱 CRUD
      locations.py                [新] 地点 CRUD + 当前地点
      weather.py                  [新] Open-Meteo 薄 I/O
      outfits.py                  [新] 候选→模型→严格校验→保存计划
      wears.py                    [新] 确认/撤销/次数/CPW
  scripts/
    seed_demo.py                  [新] 演示数据（幂等）
  tests/
    conftest.py                   [新]
    test_core_garments.py         [新]
    test_core_candidates.py       [新]
    test_core_looks.py            [新]
    test_core_wear.py             [新]
    test_core_cpw.py              [新]
    test_db_schema.py             [新]
    test_db_users.py              [新]
    test_db_garments.py           [新]
    test_db_wears.py              [新]
    test_ai_client.py             [新]
    test_ai_compose.py            [新]
    test_api_auth.py              [新]
    test_api_garments.py          [新]
    test_api_outfits.py           [新]
    test_api_wears.py             [新]
    test_api_isolation.py         [新]

project/frontend/src/
  types.ts                        [新]
  api/client.ts                   [新]
  App.tsx                         [改] 登录门 + 四页面切换
  pages/LoginPage.tsx             [新]
  pages/WardrobePage.tsx          [新]
  pages/RecommendPage.tsx         [新]
  pages/WearPage.tsx              [新]
  components/LookCard.tsx         [新]
  components/ErrorBanner.tsx      [新]
  App.css                         [改]
project/frontend/vite.config.ts   [改] /api 代理
```

**核心不变量（实现时逐条对照 MVD §6、§7、§8）：**
1. `core/` 不 import fastapi / psycopg / urllib / httpx / app.ai / app.db / app.api。
2. 模型返回的 Look 含任一非候选 ID → 整份拒绝（MVD R2）。
3. 计划 Look 永不改变穿着次数。
4. 次数 = 有效事件覆盖的不同北京时间日期数，永远重算（MVD §6.1 规则乙）。
5. 每日有效事件 ≤ 3，事务内 + advisory lock（MVD §6.1 规则甲、R8）。
6. 撤销按 R4 与 MVD §6.3.1 检查其他有效记录、比对 `wash_state_version` 后再恢复衣物状态（不允许连撤两条停在待洗）。
7. `model_calls` 与日志不含提示词、模型原文、衣物 ID 清单、用户名、城市名、密钥。

---

## 2. 任务清单

> 工时 = 净开发时间（不含等 CI、不含沟通）。「测试命令」在该任务完成前必须真实跑通一次 Red→Green。

### 阶段 0：环境（阻塞项，需项目负责人配合）

| ID | 任务 | 涉及文件 | 测试/验证命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T0.1** | 建 PostgreSQL 角色与库 | 无（人操作） | `psql -d ai_wardrobe -c 'select 1'`；`psql -d ai_wardrobe_test -c 'select 1'` | — | 两条命令均返回 1；当前用户可建表 | 15m（人） |
| **T0.2** | 建 venv、装 psycopg、更新锁 | `pyproject.toml`、`requirements.lock` | `.venv/bin/python -c "import psycopg;print(psycopg.__version__)"` | T0.1 不必先完成 | 导入成功；锁文件含 psycopg；`pip check` 无冲突 | 25m |
| **T0.3** | `settings.py` 与 CLI 骨架 | `src/app/settings.py`、`src/app/cli.py`、`tests/test_settings.py` | `.venv/bin/python -m pytest -q tests/test_settings.py` | T0.2 | 缺 `DATABASE_URL` 时抛明确错误；`python -m app --help` 列出 `init-db`/`db-check`/`serve`；任何路径都不打印密钥 | 45m |

### 阶段 1：core（纯函数，TDD 主力）

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T1.1** | 共享数据类 + 衣物校验 | `core/models.py`、`core/garments.py`、`tests/test_core_garments.py` | `pytest -q tests/test_core_garments.py` | T0.3 | 最低必填 = 名称/类别/地点/洗涤状态（**无照片**，MVD R1）；缺失返回具体字段名；`status` 枚举校验；`confirmed` 必须为真才可入候选 | 60m |
| **T1.2** | 候选集拆分 | `core/candidates.py`、`tests/test_core_candidates.py` | `pytest -q tests/test_core_candidates.py` | T1.1 | 正常候选 = confirmed + 当前地点 + `available` + 未删除；待洗单列；其他地点/未确认/已删除/未知状态一律排除；**待洗绝不混入正常**（MVD D6） | 45m |
| **T1.3** | Look 结构与 ID 白名单 | `core/looks.py`、`tests/test_core_looks.py` | `pytest -q tests/test_core_looks.py` | T1.1 | 结构 = 上衣+下装（+可选鞋）或 连衣裙（+可选鞋），见 D23；**任一 ID 不在候选集 → 整份拒绝，返回违规 ID 与套序号**；不提供「过滤后继续」的返回形态（MVD R2）；缺项产出 `insufficient_note`；计划 Look 校验函数与计数函数分离 | 60m |
| **T1.4** | 规则甲与规则乙 | `core/wear.py`、`tests/test_core_wear.py` | `pytest -q tests/test_core_wear.py` | T1.1 | 规则甲：同日 confirmed 事件数 ≥3 时第 4 条返回 `daily_limit_reached`；规则乙：同日多事件同衣物只计 1；跨日计 2；同事件重复只计 1；**两个函数不得互相调用**（MVD R7） | 60m |
| **T1.5** | 撤销决策 | `core/wear.py`、`tests/test_core_wear.py` | `pytest -q tests/test_core_wear.py` | T1.4 | 撤销时逐件判断「是否还有其他有效事件含该衣物」；有则**不恢复**，无则在 `wash_state_version == chain_version_baseline` 时恢复到链起始状态 `wash_status_before`，版本已变则保留用户修改。**强制 4 个测试（MVD §6.3.2）：①单事件撤销回到原状态；②多事件撤销——撤第一个不恢复、撤最后一个回到原状态（不得停在待洗）；③用户手动改状态后撤销不覆盖；④重复撤销幂等。** | 45m |
| **T1.6** | CPW | `core/cpw.py`、`tests/test_core_cpw.py` | `pytest -q tests/test_core_cpw.py` | T1.1 | 分存整数 + Decimal；`ROUND_HALF_UP` 两位；无价 → `no_price`；0 次 → `no_wear`；两者都不返回值；不引入浮点 | 30m |

### 阶段 2：数据库

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T2.1** | DDL + 连接 + 建表命令 | `db/schema.sql`、`db/connect.py`、`cli.py`、`tests/conftest.py`、`tests/test_db_schema.py` | `pytest -q tests/test_db_schema.py` | T1.1、T0.3 | 表：`users`、`sessions`、`locations`、`garments`、`outfit_plans`、`wear_events`、`wear_event_items`、`model_calls`、`event_logs`；`garments` **无 photo 列**，含 `wash_state_version`（非负整数，默认 0）；`wear_event_items` 唯一 `(event_id, garment_id)`，含 `wash_status_before`、`wash_status_source_event`、`chain_version_baseline`；`wear_events` 唯一 `(user_id, idempotency_key)`；`model_calls` 无自由文本列；`python -m app init-db` 幂等可重跑 | 75m |
| **T2.2** | 用户与会话 | `db/users.py`、`db/sessions.py`、`tests/test_db_users.py` | `pytest -q tests/test_db_users.py` | T2.1 | 用户名唯一（大小写不敏感）；只存 `password_hash`/`salt`/`iterations`；会话只存令牌 SHA-256；可查过期；删除用户级联 | 60m |
| **T2.3** | 地点与衣物 | `db/locations.py`、`db/garments.py`、`tests/test_db_garments.py` | `pytest -q tests/test_db_garments.py` | T2.2 | 所有查询强制 `user_id`；切换当前地点互斥（同用户仅一个 `is_current`）；软删除；价格存储为分（整数）+ 可空 | 60m |
| **T2.4** | 计划 Look | `db/outfits.py`、`tests/test_db_outfits.py` | `pytest -q tests/test_db_outfits.py` | T2.3 | 保存计划；读回衣物 ID 列表；**保存不触碰 `wear_events` 与衣物状态**（断言） | 40m |
| **T2.5** | 穿着事件（事务/并发/幂等） | `db/wears.py`、`tests/test_db_wears.py` | `pytest -q tests/test_db_wears.py` | T2.4 | 确认在单事务内：`pg_advisory_xact_lock(user,date)` → 数当日 confirmed → 插入 → 置待洗并写链字段、`wash_state_version += 1`；第 4 条拒绝（`DailyLimitReached`）；同 `idempotency_key` 重复提交返回同一事件且不重复计数；撤销幂等并按 MVD §6.3.1 协议恢复状态；**双线程并发只成功 3 条**；次数由 `distinct date` 重算；**DB 层同样断言 MVD §6.3.2 的四个场景** | 90m |
| **T2.6** | 日志表 | `db/logs.py`、`tests/test_db_logs.py` | `pytest -q tests/test_db_logs.py` | T2.1 | `model_calls` 写 feature/耗时/ok/error_type/http_status/token/summary 计数；**传入含提示词或衣物的字段时类型层面就不接受**（用显式参数而非 `**kwargs`）；`event_logs` 同 | 35m |

### 阶段 3：认证与隔离（Day 1 必达）

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T3.1** | 密码与令牌原语 | `api/security.py`、`tests/test_api_security.py` | `pytest -q tests/test_api_security.py` | T1.1 | PBKDF2-HMAC-SHA256 / 600000 / 16B 盐；`verify` 用 `compare_digest`；同密码两次哈希不同；令牌 32B、库里只存 SHA-256；**不打印明文** | 35m |
| **T3.2** | 注册/登录/登出/me + 中间件 | `api/auth.py`、`api/deps.py`、`api/errors.py`、`api/middleware.py`、`main.py`、`tests/test_api_auth.py` | `pytest -q tests/test_api_auth.py` | T3.1、T2.2 | 注册校验长度与重复；登录成功下发 `HttpOnly; SameSite=Lax; Path=/`，`Secure` 受 `COOKIE_SECURE` 控制；过期后 401；登出后令牌失效；未认证访问受保护资源 401；日志不含 Cookie/密码 | 75m |
| **T3.3** | 多用户隔离 | `tests/test_api_isolation.py` | `pytest -q tests/test_api_isolation.py` | T3.2、T2.3 | A 的衣物/地点/计划/事件对 B 全部 404 或空；B 无法用 A 的 ID 做任何写操作 | 45m |

> 执行顺序调整（评审要求）：**T3.1–T3.3 在 Day 1 完成**，不得挪到 Day 2。

### 阶段 4：AI 层

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T4.1** | 提示词与严格解析 | `ai/prompts.py`、`ai/compose.py`、`tests/test_ai_compose.py` | `pytest -q tests/test_ai_compose.py` | T1.3 | 请求体只含 MVD §8.1 白名单字段（断言无用户名/城市/坐标）；解析要求 JSON 对象、3 套数组、字段齐全；**解析阶段不做 ID 过滤**，只做结构校验并把原始 ID 交 core 判定 | 60m |
| **T4.2** | 传输层 | `ai/client.py`、`settings.py`、`tests/test_ai_client.py` | `pytest -q tests/test_ai_client.py` | T4.1 | 从 `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL` 读配置（缺失即报错、不猜测、不回退公网）；`urllib` 拼接 `{BASE_URL}/chat/completions`，`timeout=15`，请求体含 `chat_template_kwargs={"thinking": false}`；仅超时/连接/5xx/429 重试 1 次；累计 >20s 不再重试；`ModelUnavailable`；**fake client 测试断言 URL、请求参数（model / thinking / response_format）与错误处理**；**测试断言日志与返回值不含提示词、回复原文、密钥**；密钥出现在异常文本时被脱敏 | 70m |

### 阶段 5：API 业务

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T5.1** | 衣橱/地点/天气路由 | `api/garments.py`、`api/locations.py`、`api/weather.py`、`main.py`、`tests/test_api_garments.py` | `pytest -q tests/test_api_garments.py` | T3.3、T2.3 | 衣橱 CRUD ~~全部 JSON（**无 multipart、无文件字段**）~~ **【1.3 修订（MVD 1.5）：衣物创建支持 multipart 照片，见 R1′/D12′】**；缺字段 400 带 `missing`；地点切换；天气按坐标取 Open-Meteo 并转统一结构，30 分钟内存缓存，失败 503 且不编造 | 90m |
| **T5.2** | 生成 Look + 保存计划 | `api/outfits.py`、`tests/test_api_outfits.py` | `pytest -q tests/test_api_outfits.py` | T4.2、T5.1、T2.4 | 流程：校验地点与场景 → 取天气 → 取候选 → 调模型 → core 校验 → **任一越界 ID 整份 502 且不落库不返回套** → 否则返回 1–3 套 + `insufficient_note`；模型不可用 503 且响应保留输入摘要；保存计划 `201` 且次数不变 | 90m |
| **T5.3** | 确认/撤销/次数/CPW | `api/wears.py`、`tests/test_api_wears.py` | `pytest -q tests/test_api_wears.py` | T5.2、T2.5 | 确认返回 201；第 4 条 409；重复 `idempotency_key` 返回同一事件；撤销后次数与 CPW 重算且衣物状态按 R4 处理；次数接口返回 `wear_days` 与 `cpw_status` | 75m |

### 阶段 6：前端

| ID | 任务 | 涉及文件 | 测试命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T6.1** | 类型、请求封装、应用外壳 | `types.ts`、`api/client.ts`、`App.tsx`、`vite.config.ts`、`App.css` | `npm run build` | T3.2 已完成（接口形状可先按契约写） | `fetch` 统一 `credentials:"include"`；401 时回到登录页；四页面切换；无新增 npm 依赖 | 60m |
| **T6.2** | 登录/注册页 | `pages/LoginPage.tsx` | `npm run build` | T6.1 | 注册与登录切换；错误提示可见；成功后进入衣橱页；密码框 `type=password` | 45m |
| **T6.3** | 衣橱页 | `pages/WardrobePage.tsx`、`components/ErrorBanner.tsx` | `npm run build` | T6.1、T5.1 | 列表 + 新增/编辑/删除；必填校验错误可读；洗涤状态可切换；**无上传控件**；地点选择器 | 75m |
| **T6.4** | 推荐页 | `pages/RecommendPage.tsx`、`components/LookCard.tsx` | `npm run build` | T6.3、T5.2 | 场景标签 + 天气展示；生成中显示「最多约 30 秒」与「停止等待」；返回 1–3 套卡；每套显示理由与「待洗」标记；替换单品（仅候选内）；保存计划；502/503 显示错误并保留输入 | 90m |
| **T6.5** | 穿着记录页 | `pages/WearPage.tsx` | `npm run build` | T6.4、T5.3 | 从计划确认、手动勾选、撤销；显示次数与 CPW（不可算显示原因）；第 4 条与重复提交的错误提示 | 75m |

### 阶段 7：集成与收尾

| ID | 任务 | 涉及文件 | 验证命令 | 依赖 | 验收标准 | 工时 |
|---|---|---|---|---|---|---|
| **T7.1** | 演示数据与端到端走查 | `scripts/seed_demo.py` | `.venv/bin/python -m app init-db && .venv/bin/python scripts/seed_demo.py && .venv/bin/python -m pytest -q` | T5.3、T6.5 | 固定衣橱覆盖：正常/待洗/他地/未确认/已删除/缺类别；脚本可重复执行；全量测试绿 | 60m |
| **T7.2** | 真实代理冒烟（手工，不进自动化） | 无 | 环境变量指向课程代理后 `.venv/bin/python scripts/deepseek_smoke.py` | T5.2 | 真实调用 1 次成功或**如实记录失败**；记录 Base URL 主机（不含密钥）、模型名、耗时、返回套数、是否触发整份拒绝；结果写入验收报告；**通过前不得宣称 AI 接入完成** | 30m |
| **T7.3** | 代码评审（requesting-code-review 手工化） | 无（产出 `weeks/week10/code-review.md`） | 评审清单逐条核对 + `pytest -q` + `npm run build` | T7.1 | 逐条核对 MVD §3 R1–R10 与 §6 不变量；每条给出「文件:行」证据；未通过项列出并修复或明确记为已知缺陷 | 45m |
| **T7.4** | 完工验证与验收报告 | `weeks/week10/acceptance.md` | `pytest -q`；`npm run build`；五步手工流程 | T7.2、T7.3 | 每个验收用例标注「通过/失败/未执行」并附命令与输出摘要；NFR-1 明确记「未完成」；X1（按天去重）逐字声明为规则变更 | 45m |

---

## 3. 并行分工（subagent-driven，避免共享文件冲突）

| 工作流 | 独占文件 | 只读依赖 | 可并行于 |
|---|---|---|---|
| **WS-A core** | `core/*`、`tests/test_core_*.py` | `core/models.py`（T1.1 冻结后） | WS-B、WS-D |
| **WS-B db** | `db/*`、`tests/test_db_*.py`、`tests/conftest.py` | `core/models.py` | WS-A、WS-D |
| **WS-C auth** | `api/security.py`、`api/auth.py`、`api/deps.py`、`api/errors.py`、`api/middleware.py`、`tests/test_api_auth.py`、`tests/test_api_isolation.py`、`tests/test_api_security.py` | `db/users.py`、`db/sessions.py` | WS-A 完成后 |
| **WS-D ai** | `ai/*`、`tests/test_ai_*.py` | `core/models.py`、`core/looks.py` | WS-A、WS-B |
| **WS-E api 业务** | `api/garments.py`、`api/locations.py`、`api/weather.py`、`api/outfits.py`、`api/wears.py`、`tests/test_api_garments.py`、`tests/test_api_outfits.py`、`tests/test_api_wears.py` | WS-B/C/D 的模块 | WS-C 之后 |
| **WS-F 前端** | `frontend/src/**`、`vite.config.ts` | 接口契约（MVD + 本计划 §5） | WS-E 之前即可开工 |
| **集成负责人（单人）** | `settings.py`、`main.py`、`cli.py`、`pyproject.toml`、`requirements.lock`、`core/models.py`、`scripts/*` | — | 串行 |

**冲突规则：**
1. `core/models.py` 只在 T1.1 写一次，之后任何人需要改字段必须先停手，由集成负责人统一改。
2. `main.py` 被 WS-C、WS-E 同时需要挂路由 → 双方只提交**自己路由模块**，由集成负责人一次性挂载。
3. `tests/conftest.py` 只归 WS-B；其他流只使用其中 fixture，不改。
4. 每个工作流独立提交，禁止跨流 `git add`。

---

## 4. 依赖图

```
T0.1 ─┐
T0.2 ─┴→ T0.3 → T1.1 ─┬→ T1.2 ─┐
                      ├→ T1.3 ─┼→ T1.4 → T1.5 ─┐
                      └→ T1.6 ─┘                 │
                                                 │
T1.1 ─→ T2.1 → T2.2 → T2.3 → T2.4 → T2.5 ────────┤
              └→ T2.6                            │
                                                 │
T2.2 + T3.1 → T3.2 → T3.3 ───────────────────────┤
T1.3 → T4.1 → T4.2 ──────────────────────────────┤
                                                 ▼
T3.3 + T4.2 + T2.4 → T5.1 → T5.2 → T5.3 → T7.1
T3.2 → T6.1 → T6.2 → T6.3 → T6.4 → T6.5 ─┘
T7.1 → T7.2 → T7.3 → T7.4
```

**关键路径：** T0.3 → T1.1 → T2.1 → T2.5 → T3.2 → T5.2 → T6.4 → T7.1。
T2.5（事务与并发）是本计划最重的一环，宁可多留 30 分钟也不要压缩。

---

## 5. 接口契约（前后端与测试共用，先冻结）

| 方法 | 路径 | 请求（JSON） | 成功 | 失败 |
|---|---|---|---|---|
| GET | `/api/auth/csrf` | — | 204 + `csrf_token` Cookie（非 HttpOnly） | — |
| POST | `/api/auth/register` | `{username, password}` | 201 `{user}` + 会话 Cookie | 400 校验 / 409 `username_taken` / 403 `csrf_failed` |
| POST | `/api/auth/login` | `{username, password}` | 200 `{user}` + 会话 Cookie | 401 / 403 `csrf_failed` |
| POST | `/api/auth/logout` | — | 204 | 401 / 403 `csrf_failed` |
| GET | `/api/auth/me` | — | 200 `{user}` | 401 |
| GET | `/api/locations` | — | 200 `{locations}` | 401 |
| POST | `/api/locations` | `{name, city, latitude, longitude}` | 201 `{location}` | 400 |
| PUT | `/api/locations/{id}/current` | — | 200 `{location}` | 404 |
| GET | `/api/locations/{id}/weather` | — | 200 `{weather}` | 400 未关联坐标 / 503 不可用 |
| GET | `/api/garments?location_id=` | — | 200 `{garments}` | 401 |
| POST | `/api/garments` | **multipart/form-data**：`name, category, location_id, wash_status, photo_ids[1..3], color?, style_tags?, warmth_level?, price_cents?` | 201 `{garment, photos}` | 400 / **422 `photo_required`**（无照片） |
| PATCH | `/api/garments/{id}` | 同上可选字段 | 200 `{garment}` | 404 |
| DELETE | `/api/garments/{id}` | — | 204 | 404 |
| POST | `/api/photos/batches` | **multipart**：`kind`（`single_garment`/`daily_photo`）+ `images[1..8]` | 201 `{batch}` | 400 / **413 `payload_too_large`** / 401 / 403 |
| POST | `/api/photos/batches/{id}/detect` | — | 200 `{batch_id, regions[], notes[]}` | 404 / 502 / 503 |
| GET | `/api/photos/batches/{id}` | — | 200 `{batch_id, regions[], notes[]}` | 404 |
| POST | `/api/photos/batches/{id}/crops` | `{region_ids[]}` | 200 `{crops[], skipped[]}` | 400 / 404 |
| POST | `/api/locations/by-coordinates/weather` | `{latitude, longitude}` | 200 `{weather, coordinates}` | 400 / 401 / 503 |
| GET | `/api/garments/{id}/photos` | — | 200 `{photos[]}` | 404 / 401 |
| DELETE | `/api/garments/{id}/photos/{pid}` | — | 204 | 404 / **422 `photo_required`**（剩 0 张） |
| GET | `/api/photos/{photo_id}` | — | 200 图片二进制 | 404 / 401 |
| POST | `/api/outfits/generate` | `{location_id, activity_tag, manual_weather?}` | 200 `{looks: [1..3], insufficient_note, weather}` | 400 / 502 模型输出不合规 / 503 不可用 |
| POST | `/api/outfits` | `{location_id, activity_tag, look, reason?}` | 201 `{outfit}` | 400 |
| GET | `/api/plans?date=` | — | 200 `{date, plans[]}` | 400 / 401 |
| POST | `/api/advisor/suggestions` | — | 200 `{profile, suggestions[0..6], note}` | 401 / 502 输出不合规 / 503 不可用 |
| POST | `/api/plans` | `{date, location_id, activity_tag, garment_ids, reason?}` | 201 `{plan}` | 400 / 409 每日 3 套 |
| PUT | `/api/plans/{id}` | `{garment_ids, reason?, activity_tag?}` | 200 `{plan}` | 400 / 404 |
| DELETE | `/api/plans/{id}` | — | 204 | 404 |
| GET | `/api/wears/summary?sort=cpw\|wear` | — | 200 `{items:[{garment_id, wear_days, cpw_status, cpw?, last_worn, price_cents}], total_price_cents}` | 401 |
| GET | `/api/wears?date=` | — | 200 `{wear_events[]}` | 400 / 401 |
| POST | `/api/wears` | `{date?, garment_ids, outfit_id?, idempotency_key}` | 201 `{wear_event}` | 400 / 409 上限 / 200 重复幂等返回 |
| DELETE | `/api/wears/{id}` | — | 200 `{wear_event}` | 404 |

**错误体统一：** `{"error": "<稳定代码>", "message": "<可读中文>", "details"?: {...}}`
`error` 取值固定集合：`validation_error`、`unauthorized`、`not_found`、`daily_limit_reached`、`model_unavailable`、`model_output_invalid`、`weather_unavailable`、`username_taken`、`csrf_failed`、`payload_too_large`、`photo_required`。

> **1.3 新增两个错误码（MVD 1.6，P3 已批准）：**
> `payload_too_large` → **413**（单次上传合计超 20 MB）；
> `photo_required` → **422**（新建正式衣物时没有照片，或删除后剩余 0 张）。

### 5.1 认证与会话调用约定（T2.2 定案）

| 项 | 约定 |
|---|---|
| 取 CSRF | 任何注册/登录请求**之前**，先 `GET /api/auth/csrf`；它下发非 HttpOnly 的 `csrf_token` Cookie（`SameSite=Lax`） |
| 写请求头 | 所有 `POST` / `PUT` / `PATCH` / `DELETE` 必须带 `X-CSRF-Token`，值与 `csrf_token` Cookie 相同；否则 403 `csrf_failed` |
| 读请求 | `GET` 不需要 CSRF |
| 校验顺序 | CSRF 在认证之前校验，未登录的跨站写请求得到 403 而不是 401 |
| 会话 Cookie | `session_token`，`HttpOnly; SameSite=Lax; Path=/`；`Secure` 仅当 `COOKIE_SECURE=1` |
| 过期 | 7 天绝对过期；过期会话被出示时即删除 |
| 多设备 | 同一用户可在多台设备各保有独立会话；登录只轮换**当前浏览器**的令牌，登出只删除**当前**会话 |
| 身份 | 只从服务端会话解析；请求体或查询参数里的 `user_id` / `id` 一律忽略 |

---

## 6. 排期（按评审要求重排）

**Day 1 — 后端全部打通（T0.1–T5.3）**
1. 上午：T0.1–T0.3、T1.1–T1.4、T2.1–T2.3
2. 下午：T1.5–T1.6、T2.4–T2.6、T3.1–T3.3
3. 傍晚：T4.1–T4.2、T5.1–T5.3

**Day 2 — 前端与闭环（T6.1–T7.4）**
1. 上午：T6.1–T6.5
2. 下午：T7.1–T7.4

### 工时汇总与风险（如实说明）

| 阶段 | 工时 |
|---|---|
| T0 环境 | 1h25m |
| T1 core | 5h |
| T2 db | 6h |
| T3 auth | 2h35m |
| T4 ai | 2h10m |
| T5 api 业务 | 4h15m |
| T6 前端 | 6h05m |
| T7 收尾 | 3h |
| **合计** | **约 30h** |

**净开发时间约 30 小时，超过两天 16 小时的可用时间。** 这是必须提前说清的结论，不粉饰。
缓解方式（按优先级，需项目负责人挑）：

1. **并行执行**：WS-A/B/D 三个流可同时跑，理论上把 core + db + ai 从 13h 压到约 7h（墙钟），总量仍 30h，只是并行。
2. **砍前端深度**：T6.4 退化为「展示 3 套 + 保存计划」，替换单品与停止等待按钮延后 —— 省 40m。
3. **合并测试任务**：T2.6 并入 T2.1 —— 省 35m。
4. **砍 T5.3 撤销 UI**，仅保留接口与测试 —— 省 30m。
5. **接受 UAT 缺口**：T3.3 只测读隔离不测写隔离 —— 省 20m（**不建议**）。

**建议：** 采用并行 + 动作 1、2、3，墙钟约 14–16h，可落进两天；动作 4、5 只有在 Day 2 中午仍明显落后时才启用，并在验收报告写明砍了什么。

**项目负责人批准（1.1）：** 采用**并行开发**（先冻结 §5 接口契约，按 §3 文件所有权分工）、**降低前端视觉复杂度**（优先完整业务交互）、**T2.6 并入 T2.1**（日志隐私要求与对应测试不得删除）。动作 4、5 未批准删除；原有安全不变量不因工时不足而删减。

---

## 7. 评审与完工验证（对应 Superpowers 的两个收尾步骤）

### 7.1 代码评审（T7.3 执行）

逐条核对，每条给出文件与行号证据：

| # | 检查项 |
|---|---|
| 1 | `core/` 无禁止 import（`grep -rn "fastapi\|psycopg\|urllib\|httpx\|app\.db\|app\.ai" src/app/core/` 应为空） |
| 2 | 越界 ID → 整份拒绝，且代码里**不存在**「过滤后继续」的分支 |
| 3 | 计划保存路径不触碰 `wear_events` / `wash_status` |
| 4 | 规则甲与规则乙是两个独立函数、两条独立测试 |
| 5 | 撤销实现与 MVD §6.3.1 伪代码逐行对齐，§6.3.2 四个场景（单事件/多事件/手动修改后/重复撤销）都有测试，且多事件撤销最终回到原状态而非停在待洗 |
| 6 | 确认事务含 advisory lock；`(user_id, idempotency_key)` 唯一索引存在 |
| 7 | `model_calls` 与日志无提示词/回复原文/衣物清单/用户名/城市/密钥 |
| 8 | ~~无 multipart、无文件上传、无 `python-multipart` 依赖~~ **【1.3 修订（MVD 1.5）：允许 `python-multipart`，仅用于衣物照片上传；见 R1′/D12′。仍然禁止：图片二进制写入数据库、未鉴权的图片访问】** |
| 9 | 密钥与 DSN 仅经 `settings.py` 从环境变量读取；仓库无 `.env` |
| 10 | 错误体使用固定 `error` 代码集合 |
| 11 | 全部测试命令可复现；无跳过且无注释掉的断言 |

### 7.2 完工验证（T7.4 执行）

1. 从干净状态：`init-db` → `seed_demo.py` → `pytest -q` → `npm run build` → 起服务。
2. 手工走完：注册 → 登录 → 建地点 → 录 8 件衣物（含 1 件待洗、1 件他地、1 件未确认）→ 取天气 → 生成 3 套 → 替换 1 件 → 保存计划 → 确认穿着 → 看次数与 CPW → 撤销 → 看次数变化 → 再确认第 3、4 套验证上限。
3. 记录：每个用例标「通过/失败/未执行」+ 命令 + 输出摘要。
4. 明示缺口：NFR-1 容器未做；X1 为规则变更；真实模型只在演示前手工验一次。

---

## 8. 项目负责人决定（1.1 已确认）

1. **已批准**进入实现；撤销状态恢复协议按 MVD §6.3.1 / §6.3.2 执行。
2. **T0.1 建库由项目负责人执行**；代理只验证连接。
3. `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL` 使用 WSL 环境变量注入，指向课程提供的 OpenAI 兼容代理；真实 API 冒烟必须在门禁通过，且通过后才写 ai 业务代码。
4. 工时处理：**采用并行 + 降前端视觉深度 + 合并 T2.6**；动作 4、5 未批准。
5. `AGENTS.md` 本期**不改文件**，按 MVD §5.2 解释。
6. **已批准** `psycopg[binary]>=3.2,<4`，`requirements.lock` 精确锁定实际安装版本。

**开工门禁（全部满足后才能进入 T1）：** 分支为 `mvp/two-day`；工作区清楚；数据库连接已验证；`DEEPSEEK_*` 三个变量已注入课程代理且真实调用通过；MVD 与计划已更新；PRD v2 未改动。

**门禁执行记录（2026-12-10）：** 分支 `mvp/two-day`、工作区干净；`ai_wardrobe` 与 `ai_wardrobe_test` 均可 `select 1`；真实代理调用 HTTP 200、模型 `deepseek-v4.1-flash`、`thinking=false` 生效；`python -m app db-check` 当时尚不存在（由 T0.3 补齐后复跑）。
