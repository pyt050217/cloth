# 项目骨架检查（第 1 次）

检查对象：`project/`（最近一次提交 `31d8d96 fix(project): align environment guidance with agent rules`）
依据：AGENTS.md「结课项目」+「Week 08 开发规矩」、project/docs/design.md、project/docs/adr/（0001–0005）
环境：Python 3.12.3、Node v22.23.2、npm 10.9.8

> 结论只用三种：PASS / FAIL / PARTIAL。每条证据都标注来源：
> - **（人工验收）**＝用户亲自在本机执行的结果，AI 未重跑，不冒充 AI 测试。
> - **（AI 静态检查）**＝AI 直接读当前仓库文件、git 状态、目录树得到的证据。

---

## 人工验收记录（用户亲自完成，原样记录）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 后端虚拟环境 | `.venv`（实际位于仓库根目录 `/mnt/d/ai/aiae201-2023141210142/.venv`，不在 `project/` 下） |
| 2 | 后端安装 | `pip install -e "project/backend[dev]"` 成功 |
| 3 | 后端测试 | `pytest -q project/backend`：**3 passed**，另有 1 条 StarletteDeprecationWarning |
| 4 | CLI 帮助 | `python -m app --help` 正常输出帮助信息 |
| 5 | 依赖锁定 | `pip freeze --exclude-editable` 已生成 `requirements.lock`，文件没有内容差异 |
| 6 | 前端安装 | `npm install` 成功，`npm audit` 0 vulnerabilities |
| 7 | 前端构建 | `npm run build`：TypeScript 编译 + Vite production build 成功 |

---

## 任务一：10 条清单逐项检查

| # | 条目 | 结论 | 位置与理由（证据） | 怎么改（仅 FAIL/PARTIAL） |
|---|---|---|---|---|
| 1 | 目录结构符合约定 | **PASS** | （AI 静态检查）`project/backend/pyproject.toml` 存在；`src/app/` 下 `__init__.py`、`__main__.py`、`cli.py` 齐全，`core/` `ai/` `db/` `api/` 四个子包各有 `__init__.py`；`tests/test_smoke.py` 存在；`project/frontend/` 有 `package.json`、`index.html`、`src/`；`project/docs/` 有 `brief.md`、`design.md`、`adr/0001~0005-*.md`；`project/.env.example` 存在。（`git ls-files project` 全量核对） | — |
| 2 | 骨架只是骨架 | **PASS** | （AI 静态检查）`core/__init__.py` 只有一个最小纯函数 `ping()`（无输入无副作用）；`ai/` `db/` `api/` 只有占位 `__init__.py`；`cli.py` 只做 argparse 解析、`--check` 时调 `core.ping()`、默认启动开发服务器，无业务规则；全仓无 Dockerfile、compose、`.github/workflows`、`.pre-commit-config.yaml`（find 结果为空） | — |
| 3 | 新 venv 里 `pip install -e "project/backend[dev]"` 成功 | **PASS** | （人工验收）`pip install -e "project/backend[dev]"` 成功。注：skeleton_review.md 要求「新建临时 venv」复验，任务四限制「不安装/升级依赖」，AI 未复验；`[dev]` 在 `pyproject.toml` 里声明为 `pytest`、`httpx`，与测试用得到的事实一致 | — |
| 4 | `pytest` 通过且至少 1 个测试 | **PASS** | （人工验收）`pytest -q project/backend` 输出 **3 passed**（另 1 条 StarletteDeprecationWarning，见「其他建议」）。（AI 静态检查）`tests/test_smoke.py` 有 3 个测试函数：`test_health_endpoint_ok`、`test_root_endpoint_mentions_service`、`test_core_ping_is_pure_and_ok` | — |
| 5 | `python -m app --help` 能运行、退出码 0 | **PASS** | （人工验收）`python -m app --help` 正常输出帮助信息。（AI 静态检查）`__main__.py` 委托 `app.cli:main`；`cli.py` 的 `build_parser()` 定义了 `--version`/`--host`/`--port`/`--check`，`--version` 走 `action="version"`，正常路径退出码 0 | — |
| 6 | 依赖干净且锁定 | **PASS** | （AI 静态检查）`pyproject.toml` `dependencies`＝fastapi、uvicorn；`dev`＝pytest、httpx。四项都在行内注释给出用途：fastapi（design.md api 层）、uvicorn（ASGI 开发服务器）、pytest（冒烟测试）、httpx（TestClient 依赖 + ADR-0003 天气）。`requirements.lock` 非空且含 fastapi==0.165.0、uvicorn==0.54.0、pytest==9.2.0、httpx==0.28.1 | — |
| 7 | core 不碰外界 | **PASS** | （AI 静态检查）`src/app/core/` 只有 `__init__.py`，内容仅一个 `def ping(): return "ok"`，没有任何 import（不 import fastapi/psycopg/asyncpg/sqlite3/requests/httpx/openai/sqlalchemy，也不 import app.ai/app.db/app.api） | — |
| 8 | 前端能构建 | **PARTIAL** | 构建三项通过、依赖说明一项不通过：①（人工验收）`npm run build` 成功，`dist/` 已生成（磁盘确认存在）；②（AI 静态检查）`package.json` `devDependencies` 有 `vite`（^8.4.0），`package-lock.json` 存在；③（AI 静态检查）`devDependencies` 里的 **`oxlint`（^1.94.0）及配套 `.oxlintrc.json`、`"lint": "oxlint"` 脚本** 是 Vite react-ts 官方模板之外的依赖，而 design.md、AGENTS.md、frontend/README.md 三处都没有它的用途说明；④ 其余依赖（react、react-dom、@types/*、@vitejs/plugin-react、typescript、vite）均为模板自带 | 需人工先确认 oxlint 是否为官方模板自带；若不是（即「新增库」），按 AGENTS.md 第 8 周规则 3 须先询问后再保留，并在 design.md 补一行用途，或删掉 oxlint/`.oxlintrc.json`/`lint` 脚本改用模板的 eslint |
| 9 | 密钥与产物不进仓库 | **PASS** | （AI 静态检查）`git ls-files project` 无任何 `.env`（只有 `.env.example`）、无 `.venv/` `venv/` `__pycache__/` `*.egg-info/` `node_modules/` `dist/`；`project/.env.example` 只有占位值 `DATABASE_URL=postgresql://user:password@localhost:5432/ai_wardrobe`（`user:password` 为占位，非真实凭据），无 `sk-` 开头或超长随机串 | — |
| 10 | 已提交且能看到过程 | **PASS** | （AI 静态检查）`git status --porcelain -- project` 输出为空；`git log -- project` 可见骨架生成提交 `429f776 feat(project): generate backend and frontend skeleton` 与之后至少一次修改提交 `31d8d96 fix(project): align environment guidance with agent rules`，标题可区分（feat=生成 / fix=修改） | — |

**结论：PASS 9 / 10，PARTIAL 1（第 8 条）**

---

## 任务二：审查问题分析

### FAIL / PARTIAL 汇总

| 条目 | 问题 | 类型 |
|---|---|---|
| 8 | `oxlint`（+ `.oxlintrc.json` + `lint` 脚本）是前端依赖中唯一一个 design.md/AGENTS.md/README 都没说明用途、且疑似 Vite 官方 react-ts 模板之外的库 | PARTIAL |

### 阻塞 / 非阻塞

- **非阻塞（构建层面）**：前端 `npm run build` 本身通过、`dist/` 正常产出，骨架可交付、可继续开发。这条**不阻塞下周 v0.1 工作**。
- **阻塞（规则合规层面，须人工决定）**：AGENTS.md 第 8 周规则 3 明确「前端只使用 Vite 官方模板已有依赖，新增库必须先询问我」。若 `oxlint` 确属新增库，则当前状态违反该规则，且 skeleton_review 第 8 条要求「模板外依赖能在 design.md 找到用途」——这条不满足，导致第 8 条只能 PARTIAL、达不到 10/10。

### 最小修正建议（不扩大 MVP 范围，二选一）

1. **保留 oxlint**：由你确认「oxlint 是我有意加进来的」→ 在 `design.md` 前端一栏补一句「用 oxlint 做 lint（替代模板默认 eslint）」即可让第 8 条转 PASS。改文档属任务四禁止范围，需你点头后我下次做。
2. **回到模板默认**：删掉 `package.json` 的 `oxlint`、`"lint"` 脚本与 `.oxlintrc.json`，换回 Vite 模板自带的 eslint（或干脆骨架阶段不设 lint）。

> 因为规则要求「先询问」，这一步由你决定，我不擅自改。

### 其他建议（不计入 10 条）

- **StarletteDeprecationWarning**（人工验收第 3 项）：fastapi 0.165.0 / starlette 1.10.0 组合下的弃用警告，当前不影响 3 个测试通过，暂不处理；接 api 层时留意升级即可。
- **`.venv` 在仓库根目录**而非 `project/backend/.venv`：不影响 git（已 gitignore），只是与「后端放 `project/backend`」的目录习惯略有出入，可不动。
- **`cli.py` 默认动作是 `uvicorn.run(...)`**：比 skeleton_review「只做解析参数、调 core、打印」多了一步启动服务器，但这不是业务规则，design.md 的 cli 行也允许「启动开发服务器」，故未判 FAIL。
- **人工验收用 `npm install` 而非 `npm ci`**：`package-lock.json` 已存在，`npm ci` 同样可行；不影响结论。

---

## 任务三：人工学习记录（按当前真实文件，逐项说明）

> 只列仓库里真实存在的文件；每个给「干什么」+「依赖谁 / 被谁依赖」。

### 后端 `project/backend/`

| 文件 | 用途 | 依赖关系 |
|---|---|---|
| `pyproject.toml` | Python 项目的「身份证 + 购物清单」：声明包名 `ai-wardrobe`、版本、要装的依赖（fastapi/uvicorn）、测试依赖（pytest/httpx）、从哪里找包（src 布局）。相当于前端的 `package.json` | 被 `pip install -e` 读取；是全部后端依赖的源头 |
| `requirements.lock` | 把当前环境里每个包的实际版本「冻结」成一份精确清单（pip freeze 生成），保证换台机器装出来版本一致 | 由 `pip freeze --exclude-editable` 生成；不是手写的 |
| `src/app/__init__.py` | 让 `app` 成为一个可 import 的 Python 包；docstring 里写清分层规则 | 是后面所有 `from app.xxx import ...` 的根 |
| `src/app/__main__.py` | `python -m app` 的入口：把活交给 `cli.py` 的 `main()` | 依赖 `app.cli` |
| `src/app/cli.py` | 命令行入口：用 argparse 解析 `--version/--host/--port/--check`；`--check` 时调 `core.ping()`，否则启动 uvicorn 服务器 | 依赖 `app.__version__`、`app.core.ping`、`uvicorn`、`app.main:app` |
| `src/app/main.py` | FastAPI 应用装配点：创建 `app`，挂了 `/` 和 `/api/health` 两个健康检查路由 | 依赖 `fastapi`；被 `cli.py` 的 `uvicorn.run("app.main:app")` 引用 |
| `src/app/core/__init__.py` | **最重要**：业务规则唯一归属地，现在只有一个纯函数 `ping()`。规则是「不 import 任何 Web 框架/数据库/网络/模型」 | 不依赖任何东西（最底层）；被 `cli.py`、测试引用 |
| `src/app/ai/__init__.py` | 占位：第 12 周接模型调用（本地/离线模型，ADR-0002） | 将来依赖 core，不依赖 db/api |
| `src/app/db/__init__.py` | 占位：第 10 周做 PostgreSQL 存储（ADR-0001） | 将来依赖 core |
| `src/app/api/__init__.py` | 占位：后续各资源路由放这里 | 将来依赖 core、ai、db |
| `tests/test_smoke.py` | 3 个冒烟测试：健康检查返回 200、根路径说自己是 AI Wardrobe、`ping()` 返回 "ok" | 依赖 `fastapi.testclient`、`app.core.ping`、`app.main.app` |

依赖方向（务必记住，只许向下）：`api → (ai, db) → core`；`core` 谁都不依赖。

### 前端 `project/frontend/`

| 文件 | 用途 | 依赖关系 |
|---|---|---|
| `package.json` | npm 项目清单：脚本（dev/build/lint/preview）+ 依赖（react、vite、typescript、oxlint 等） | 被 `npm install/ci` 读取 |
| `package-lock.json` | 前端依赖的精确版本锁（对应后端 requirements.lock） | 由 npm 自动生成 |
| `index.html` | 页面入口，`<div id="root">` 是 React 要挂载的位置 | 引 `src/main.tsx` |
| `src/main.tsx` | React 入口：`createRoot` 把 `<App/>` 渲染进 `#root` | 依赖 `react-dom`、`App.tsx`、`index.css` |
| `src/App.tsx` | 首页组件，显示项目名 + 后端健康检查占位说明 | 被 `main.tsx` 使用 |
| `src/index.css` / `src/App.css` | 样式 | 被 `main.tsx` / `App.tsx` 引用 |
| `vite.config.ts` | Vite 构建配置，启用 React 插件 | 依赖 `@vitejs/plugin-react` |
| `tsconfig.json` / `tsconfig.app.json` / `tsconfig.node.json` | TypeScript 编译配置（`npm run build` 里的 `tsc -b` 读它） | 被 `tsc` 读取 |
| `.oxlintrc.json` | oxlint 代码检查规则（本次审查唯一需要人工确认的点） | 被 `npm run lint` 读取 |

前端与后端**只通过 `/api` 接口通信**，不在前端写业务规则（后端为准）。

### 文档与配置 `project/`

| 文件 | 用途 |
|---|---|
| `docs/brief.md` | 需求（做什么）：用户、流程 F-1~F-4、用户故事 US-1~4、验收标准 AC、AI 边界、NFR |
| `docs/design.md` | 设计（怎么做）：分层与模块表、数据模型、接口清单、故事到层映射 |
| `docs/adr/0001~0005-*.md` | 五个技术决策：数据库 PostgreSQL、模型本地/离线、天气 Open-Meteo、身份简化学号、照片存文件系统 |
| `.env.example` | 环境变量模板（`DATABASE_URL` 占位值）；真实密钥只走环境变量，不建 `.env` |
| `.gitignore` | 告诉 git 忽略 `.env`、`.venv/`、`node_modules/`、`dist/`、`__pycache__/` 等 |

### 建议你重点理解的文件（按优先级）

1. `project/docs/design.md` 的「分层与模块」表 —— 全项目最重要的架构图，看懂「每层放什么、不放什么、依赖谁」。
2. `project/backend/pyproject.toml` —— 理解依赖如何声明，对应前端 `package.json`。
3. `project/backend/src/app/cli.py` + `__main__.py` —— 理解 `python -m app` 是怎么跑起来的。
4. `project/backend/src/app/core/__init__.py` —— 理解「core 不碰外界」这条最硬的分层规则。
5. `project/backend/tests/test_smoke.py` —— 下周日（第 9 周）要「把 v0.1 验收标准写成测试」，这个文件就是测试的样板。
6. `project/frontend/src/main.tsx` + `App.tsx` —— 理解 React 是怎么被挂到页面上的。

### 回答 skeleton_review.md 末尾的两个问题

1. 骨架里我现在还解释不了的文件：**没有**。所有文件的用途都在上表列出并核对过实际内容。
2. 下周日要把 v0.1 验收标准写成测试：第一个测试文件建议叫 `tests/test_garments.py`，测 `core/garments.py` 里的最低字段校验函数（对应 AC-1.1、AC-1.3「缺最低字段返回具体缺失项、不写入」），因为那是 v0.1 最先要实现的 core 规则。
