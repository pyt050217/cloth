# Week 08 — AI Reading Record

## 1. 任务原话

> 说明：用户在本周各次会话里给 AI 的**逐字提示词**无法从现有记录取得。以下任务原话依据可核实的固定书面指引（AGENTS.md、课程模板）与提交记录整理，**非逐字引用**。

### 1.1 设计起草（对应提交 efa6227）

固定书面指引如下（逐字摘自课程模板与 AGENTS.md）：

- `weeks/week08/design_template.md`：「你先把设计要求写进 AGENTS.md；这份文档由代理按 brief 和 AGENTS.md 起草（模块叫什么、几张表、哪些接口都由它定），需要你决定的地方它会以 ADR 的形式列出选项问你；然后让它按 docs/templates/design_review.md 自审、修改。」
- `weeks/week08/adr_template.md`：「问题和选项由代理从设计里找出来、列好处和代价问你；你选哪个，它再写决定和后果。决定是你的，理由要你认。」

据此整理的任务是：由 AI 按 `project/docs/brief.md` 与 AGENTS.md 起草 `project/docs/design.md`（分层与模块、数据模型、接口清单等由 AI 定），把需要用户拍板的技术选型以 ADR 形式列选项问用户，再按设计审查清单自审修改。提交 `efa6227` 的正文 "Record architecture design and five human-approved technical decisions." 印证了「五份 ADR 的决定由人工批准」。

### 1.2 生成骨架（对应提交 429f776）

固定书面指引如下（逐字摘自 AGENTS.md「Week 08 开发规矩」）：

- 规则 1：「后端放在 `project/backend`，使用 Python 包 `app` 和 src 布局，包含 `core/`、`ai/`、`db/`、`api/` 子包、`cli.py`，支持 `python -m app` 运行。前端放在 `project/frontend`，使用 React + TypeScript + Vite。具体设计遵循 `project/docs/design.md`。」
- 规则 3（依赖管理）与规则 5（密钥从环境变量读取、不建 `.env`）等也约束骨架。

据此整理的任务是：按 design.md 的分层设计生成可安装、可运行、可测试的骨架——后端 FastAPI + src 布局（core/ai/db/api + cli.py + `python -m app`），前端 React + TypeScript + Vite。提交 `429f776` 标题为 "feat(project): generate backend and frontend skeleton"，正文 "Add initial FastAPI and React application scaffolding."

## 2. 工具

- **工具**：Claude Code（AI 代理）。用于设计起草、五份 ADR、两轮设计审查、后端/前端骨架生成、两轮骨架审查、移除 oxlint。
- **模型名**：**待核实**。本会话（2026-11-27）环境报告底层模型为 deepseek-v4-pro；但设计起草与骨架生成发生在 2026-11-26 的更早会话，其确切模型名无法从现有记录确认。`AI_USAGE.md` 的 Week04 记录曾写「Claude Code（DeepSeek v4 Pro）」，不能据此推断 Week08 各会话的模型，故此处不猜测。

## 3. 草稿提交的编号

| 阶段 | 提交编号 | 作用 |
|---|---|---|
| 设计 | `efa6227` `docs(project): add AI-generated design and ADRs` | 提交 `project/docs/design.md` 与五份 ADR（0001 数据库、0002 模型服务、0003 天气来源、0004 用户身份、0005 照片存储）。是设计起草与 ADR 的首次提交，正文注明五个技术决定经人工批准。 |
| 骨架 | `429f776` `feat(project): generate backend and frontend skeleton` | 生成后端（FastAPI + src 布局）与前端（React + TS + Vite）骨架，共 29 个文件、2203 行，含 `.env.example`、`.gitignore`、`pyproject.toml`、`requirements.lock`、`tests/test_smoke.py` 等。 |

## 4. ADR 问答（AI 问了什么、我答了什么、为什么）

本节区分两组完全不同的决策，不要混淆：

- **第一组：五项 ADR 技术决策** —— AI 从设计里找出必须由用户拍板的技术选型，以 ADR 形式列选项（好处/代价）问用户，用户选哪个，AI 再写「决定」与「后果」。
- **第二组：三个设计审查人工问题** —— 设计审查末尾「审查看不出、要你自己回答」的三个问题，答案均为 A（见下）。

### 第一组：五项 ADR 技术决策

| ADR | 问题 | 用户的选择 | 为什么（摘自各 ADR「决定」，摘要） |
|---|---|---|---|
| 0001 数据库 | 数据存哪里、重启后还在、按用户隔离 | **B PostgreSQL** | 以后不用换（AIAE202 接着用）；按 user_id 隔离、并发写、JSON 原生类型现成。不选 A（SQLite）因换库返工；不选 C（MySQL）因课程演示用 B、无更多好处。 |
| 0002 模型服务 | 调哪个模型 | **D 本地/离线模型** | 最看重 NFR-3/NFR-4 隐私边界（数据不出机器）、NFR-2 降级可控。不选 A/B/C（云端）因要 key、活动原文与衣物属性会出网。 |
| 0003 天气来源 | 天气数据从哪来 | **A Open-Meteo** | 免费无 key（省密钥管理，符合「不建 .env」）；按经纬度查询契合「手动关联坐标」；返回逐时/逐日趋势。不选 B（要 key、额度有限）、不选 C（国外城市覆盖差，与留学生场景冲突）。 |
| 0004 用户身份 | 数据按谁隔离、身份简到什么程度 | **B 学号/用户名（无密码）** | 按用户隔离、贴近真实多用户又不过度。不选 A（单用户，之后加用户要返工）、不选 C（生产级认证，超出 MVP）。 |
| 0005 照片存储 | 衣物照片存哪里 | **A 文件系统存照片、数据库存路径** | 最简单；照片目录挂卷满足 NFR-1「容器化后重开可见」；库不膨胀。不选 B（BLOB 膨胀慢）、不选 C（对象存储要 key、超单机 MVP）。 |

### 第二组：三个设计审查人工问题（答案均为 A）

对照 `design_review_1.md` 的「审查看不出、要你自己回答的三个问题（人工回答）」，三个问题的答案均为 A：

1. 问题 1「这些决定里，哪一个最可能在第 13 周前被推翻？推翻了要改哪些文件？」→ **A：本地模型（ADR-0002）最可能被推翻**，因为尚未实测结构化输出稳定性；推翻需改 ADR-0002、design.md（架构一句话 / ai 层 / 未决）、后续 ai/client.py 的端点与 key 读取。
2. 问题 2「core 里最复杂的那条规则是什么？不开页面、不调模型，怎样测它？」→ **A：candidates.py 候选集筛选最复杂**（按地点、洗涤状态、最低字段过滤出候选衣物 ID），用 pytest 独立测试、不依赖前端/数据库/AI。
3. 问题 3「代理生成的骨架里，哪些文件你现在还解释不了？」→ **A：大部分骨架文件不熟悉，需要逐个解释**。

### 人工决策记录（本次）

- **未批准 oxlint**（额外 lint 依赖），决定删除，暂不增加其他 lint 工具。依据 AGENTS.md 第 8 周规则 3「前端只使用 Vite 官方模板已有依赖，新增库必须先询问我」。

## 5. 审查意见处理

### 5.1 设计审查表（对照 `design_review_1.md` 与 `design_review_final.md`）

第一轮 11/12，最终 12/12。唯一变化是第 12 条「已提交」由不通过→通过。

| # | 条目 | 第一轮→最终 | 审查意见（摘要） | 修改或不修改 | 理由 |
|---|---|---|---|---|---|
| 1 | 结构齐全 | 通过→通过 | 七段二级标题齐全，无 `<…>` 占位（最终轮补充：接口响应里的 `{…}`/`[…]` 是数据形状写法，非占位） | 不修改 | 两轮均通过，未改动 |
| 2 | 架构一句话 | 通过→通过 | 四样齐全（前端 React+TS+Vite、后端 FastAPI、PostgreSQL、本地/离线模型），无「不做」项 | 不修改 | 两轮均通过 |
| 3 | 只写怎么做 | 通过→通过 | 页面/接口对应 US-1~US-4、F-1~F-4，无 GPS/照片识别/生产级认证等「不做」项，未新增功能 | 不修改 | 两轮均通过 |
| 4 | 六层都有，依赖向下 | 通过→通过 | core/ai/db/api/cli/frontend 六行齐全，依赖只向下 | 不修改 | 两轮均通过 |
| 5 | 业务规则只在 core | 通过→通过 | 校验/状态流转/候选集硬约束均在 core，其余层写「不写业务规则」 | 不修改 | 两轮均通过 |
| 6 | AI 和 core 分开 | 通过→通过 | AI-1/AI-2 落 ai 模块，仅 client.py 调模型，core 不 import app.ai | 不修改 | 两轮均通过 |
| 7 | 数据模型覆盖要保存的东西 | 通过→通过 | 八张表覆盖全部实体，日志的 model_call/event_log 有实体 | 不修改 | 两轮均通过 |
| 8 | 接口清单覆盖首个版本 | 通过→通过 | 每条 AC 有对应接口，错误路径有失败响应 | 不修改 | 两轮均通过 |
| 9 | 映射表完整 | 通过→通过 | US-1~US-4 四行六列填满，无 AI 的故事 ai 列写「—」 | 不修改 | 两轮均通过 |
| 10 | NFR 落到设计 | 通过→通过 | NFR-1~NFR-4 各有一行设计做法（模块+机制） | 不修改 | 两轮均通过 |
| 11 | ADR 合格 | 通过→通过 | 五份 ADR 四段齐全，选项≥2 且含好处/代价 | 不修改 | 两轮均通过 |
| 12 | 已提交 | **不通过→通过** | 第一轮 design.md 与 ADR 尚未提交（git log 无记录、工作区有未跟踪改动） | **修改** | 提交 `efa6227` 后复审通过（`git log` 可见、`git status --porcelain -- project/docs/` 为空） |

> 说明：条目 1~11 第一轮即通过，最终轮只是复审时的理由表述更细（例如第 1、3、8 条），设计文档本身未因它们改动。`design_review_final.md` 另有两项「其他建议（不计入 12 条）」：清单模板的「NFR-5 日志」与本 brief 的 NFR-4 编号差异、以及「目的地天气」数据来源待确认，均未阻塞结论。

### 5.2 骨架审查表（对照 `skeleton_review_1.md` 与 `skeleton_review_final.md`）

第一轮 9/10（第 8 条 PARTIAL），最终 10/10。唯一变化是第 8 条「前端能构建」由 PARTIAL→PASS。

| # | 条目 | 第一轮→最终 | 审查意见（摘要） | 修改或不修改 | 理由 |
|---|---|---|---|---|---|
| 1 | 目录结构符合约定 | PASS→PASS | pyproject.toml、src/app 四子包 + cli.py、tests、frontend、docs、.env.example 齐备 | 不修改 | 两轮均通过 |
| 2 | 骨架只是骨架 | PASS→PASS | core 仅 ping()，ai/db/api 占位，cli 无业务规则，无 Dockerfile/compose/CI | 不修改 | 两轮均通过 |
| 3 | 新 venv 里 `pip install -e "project/backend[dev]"` 成功 | PASS→PASS | 人工验收安装成功；[dev]=pytest+httpx | 不修改 | 两轮均通过 |
| 4 | pytest 通过且至少 1 测试 | PASS→PASS | 人工验收 3 passed（另有 1 条 StarletteDeprecationWarning，非失败） | 不修改 | 两轮均通过 |
| 5 | `python -m app --help` 退出码 0 | PASS→PASS | 人工验收正常输出帮助信息 | 不修改 | 两轮均通过 |
| 6 | 依赖干净且锁定 | PASS→PASS | dependencies=fastapi/uvicorn、dev=pytest/httpx，均有用途注释；requirements.lock 非空 | 不修改 | 两轮均通过 |
| 7 | core 不碰外界 | PASS→PASS | core/__init__.py 仅 ping()，无任何 import | 不修改 | 两轮均通过 |
| 8 | 前端能构建 | **PARTIAL→PASS** | 第一轮：构建三项通过，但 `oxlint`（+ `.oxlintrc.json` + `lint` 脚本）是 Vite react-ts 模板外依赖，且 design.md/AGENTS.md/README 三处无用途说明，不符合依赖审批规则 | **修改** | 用户未批准 oxlint → 删除 `package.json` 的 oxlint 与 `lint` 脚本、删除 `.oxlintrc.json`、`npm install` 重建 lock；删除后 devDependencies 全为模板自带，第 8 条转 PASS |
| 9 | 密钥与产物不进仓库 | PASS→PASS | 无 .env（仅 .env.example 占位值）、无 .venv/__pycache__/node_modules/dist | 不修改 | 两轮均通过 |
| 10 | 已提交且能看到过程 | PASS→PASS | git log 可见骨架生成 `429f776` 与之后修改提交；最终轮 git status 有本次 3 个前端文件改动（未提交，属预期） | 不修改 | 两轮均通过；该 3 文件后续由 `f439f1d` 提交 |

> 说明：第 8 条的处置是「删除 oxlint、暂不增加其他 lint 工具」（未改用 ESLint），据此最终 PASS 10/10。骨架审查另有「其他建议（不计入 10 条）」：StarletteDeprecationWarning、`.venv` 在仓库根目录、`cli.py` 默认启动 uvicorn、人工验收用 `npm install` 而非 `npm ci`，均不影响结论。

## 6. 逐文件表

以 `git ls-files project/backend project/frontend` 实际提交的文件为准（不含 node_modules、dist、.venv 等生成目录；`.oxlintrc.json` 已在 `f439f1d` 删除、不再列出）。

### 6.1 后端 `project/backend/`（12 个文件）

| 文件 | 作用 | 谁使用它 |
|---|---|---|
| `README.md` | 说明后端骨架用法（建 venv、安装、测试、`python -m app` 启动）与分层约定 | 开发者阅读 |
| `pyproject.toml` | 声明包名 `ai-wardrobe`、版本、src 布局（`where=["src"]`）、依赖 fastapi/uvicorn、dev 依赖 pytest/httpx | `pip install -e` 读取；是全部后端依赖源头 |
| `requirements.lock` | 把环境里每个包的实际版本冻结成精确清单（pip freeze 生成） | 锁定/复现环境，供 `pip` 对照 |
| `src/app/__init__.py` | 让 `app` 成为可 import 的包；写分层规则；定义 `__version__` | 所有 `from app.xxx import ...` 的根 |
| `src/app/__main__.py` | `python -m app` 的入口，把控制权交给 `cli.main()` | `python -m app` 命令 |
| `src/app/cli.py` | 命令行入口：argparse 解析 `--version/--host/--port/--check`；`--check` 调 `core.ping()`，默认启动 uvicorn | `__main__.py`；`python -m app` |
| `src/app/main.py` | FastAPI 应用装配点：创建 app，挂 `/` 与 `/api/health` 两个健康检查路由 | `cli.py` 的 `uvicorn.run("app.main:app")`；测试 |
| `src/app/core/__init__.py` | **业务规则唯一归属地**，骨架阶段只有最小纯函数 `ping()`；约束「不 import 任何框架/数据库/网络/模型」 | `cli.py`、测试；被上层依赖 |
| `src/app/ai/__init__.py` | 占位：第 12 周接模型调用（本地/离线，ADR-0002） | 将来由 api 调用 |
| `src/app/db/__init__.py` | 占位：第 10 周做 PostgreSQL 存储（ADR-0001） | 将来由 api/cli 调用 |
| `src/app/api/__init__.py` | 占位：后续各资源路由放这里（健康检查暂写 main.py） | 将来由 main.py 挂载 |
| `tests/test_smoke.py` | 3 个冒烟测试：健康检查 200、根路径说明、`ping()` 返回 "ok" | `pytest` |

依赖方向（只许向下）：`api → (ai, db) → core`；`core` 谁都不依赖。

### 6.2 前端 `project/frontend/`（14 个文件）

| 文件 | 作用 | 谁使用它 |
|---|---|---|
| `.gitignore` | 忽略 node_modules、dist、logs 等生成/本地文件 | git |
| `README.md` | 说明前端用法（npm ci / dev / build / preview）与目录 | 开发者阅读 |
| `index.html` | 页面入口，`<div id="root">` 是 React 挂载点，引入 `src/main.tsx` | 浏览器 / Vite |
| `package.json` | npm 项目清单：脚本（dev/build/preview）+ 依赖 react/react-dom、devDependencies（vite、typescript、@vitejs/plugin-react、@types/*） | `npm install/ci`、`npm run` |
| `package-lock.json` | 前端依赖精确版本锁（对应后端 requirements.lock） | `npm ci` |
| `public/favicon.svg` | 站点图标 | `index.html` 引用 |
| `src/main.tsx` | React 入口：`createRoot` 把 `<App/>` 渲染进 `#root`，引入 `index.css` | `index.html` 的 `<script>` |
| `src/App.tsx` | 首页组件：显示项目名 + 后端健康检查占位说明 | `main.tsx` |
| `src/App.css` | 首页组件样式（模板遗留；当前 `App.tsx` 未 import 它，暂未被引用） | 暂无（未 import） |
| `src/index.css` | 全局样式（`:root`、`body`） | `main.tsx` 引入 |
| `tsconfig.json` | TS 工程入口，引用 app/node 两个配置 | `tsc -b` |
| `tsconfig.app.json` | `src/` 的 TypeScript 编译配置 | `tsc -b` |
| `tsconfig.node.json` | `vite.config.ts` 的 TypeScript 配置 | `tsc -b` |
| `vite.config.ts` | Vite 构建配置，启用 React 插件 | `vite build` / `vite dev` |

前端与后端**只通过 `/api` 接口通信**，前端不做规则判断（后端为准）。

### 6.3 Python src 布局 / FastAPI / React / TypeScript / Vite 的关系

- **后端**：采用 Python **src 布局**——代码放 `src/app/`，`pyproject.toml` 用 `[tool.setuptools.packages.find] where=["src"]` 把 `app` 包找出来。`app` 包内按分层拆 `core/ ai/ db/ api/` 四个子包 + `cli.py` + `main.py`。`python -m app` 经 `__main__.py` → `cli.py`，默认用 uvicorn 启动 `main.py` 里的 **FastAPI** 应用（提供 `/`、`/api/health`）。`core` 是纯业务规则、不依赖外界，是分层最底层。
- **前端**：Vite 的 react-ts 工程，入口链是 `index.html` → `src/main.tsx`（createRoot）→ `App.tsx`。**TypeScript** 由 `tsconfig*.json` 配置，`npm run build` 先 `tsc -b` 做类型检查再 `vite build` 产出 `dist/`。前端经 `/api` 与后端通信，不做业务规则。

## 7. 它执行的命令（按执行者如实区分）

依据 `skeleton_review_1.md` 的「人工验收记录（用户亲自执行）」与 `skeleton_review_final.md` 的「命令输出（本次实际执行，标 AI 执行）」。

### Claude 执行的命令

- `cd project/frontend && npm install` —— 移除 oxlint 后重建依赖（输出 "removed 3 packages…found 0 vulnerabilities"）。
- `npm run build` —— 复验构建（`tsc -b && vite build`，`✓ 16 modules transformed`、`✓ built in 1.93s`，产出 `dist/`）。
- `git diff --stat -- project/frontend` —— 核对变更（3 文件 / 383 删）。
- 静态检查：`grep oxlint`（无命中）、`find project/frontend -name "*oxlint*"`（无结果）。

### 用户亲自执行的命令（骨架审查人工验收）

- 建虚拟环境（`.venv` 位于仓库根目录，不在 `project/` 下）。
- `pip install -e "project/backend[dev]"` —— 成功。
- `pytest -q project/backend` —— **3 passed**（另 1 条 StarletteDeprecationWarning）。
- `python -m app --help` —— 正常输出帮助信息。
- `pip freeze --exclude-editable` —— 生成/核对 `requirements.lock`，无内容差异。
- `npm install` —— 成功，`npm audit` 0 vulnerabilities。
- `npm run build` —— TypeScript 编译 + Vite production build 成功。

### 无法确认执行者的命令 / 事实（不推断）

- 是否运行过 Vite 脚手架命令（如 `npm create vite@latest`）：**无记录，待核实**。`package.json` 是 react-ts 模板结构，但没有记录显示是脚手架生成还是手写。
- `requirements.lock` 随 `429f776` 提交时已存在（22 行），其**最初生成者**无法从记录确认（可能是生成骨架时执行 `pip freeze`），需核对。
- 首次 `npm install` / `npm run build` 在骨架生成阶段由谁执行：**无法确认**（人工验收记录的是骨架审查时的复跑）。

### 四个具体问题

- **有没有跑模板**：Vite 官方模板命令是否运行过——**待核实**（见上）。
- **有没有装到系统 Python**：**没有**。安装走 `.venv`（`pip install -e`），未装系统 Python；骨架审查规则也要求不装系统 Python。
- **有没有建 `.env`**：**没有创建 `.env` 文件**。仓库只有 `project/.env.example`（占位值）。`31d8d96` 的正文 "Remove instructions to create .env files and use environment variable injection" 说明早期 `.env.example` 里曾有过「创建 .env」的指引措辞，后改为「环境变量注入、不建 .env」。
- **有没有生成构建产物**：**有**。`dist/`（`npm run build` 产出）与 `node_modules/`（`npm install` 产出）都生成过，但均被 `.gitignore` 排除、不进仓库。

## 8. 审查表问题的回答

### 8.1 设计审查的三个问题（`design_review_1.md`，人工回答已确认）

1. 哪个决定最可能被推翻 → **ADR-0002 本地/离线模型**（尚未实测结构化输出稳定性）；推翻需改 ADR-0002、design.md、ai/client.py 的端点与 key 读取。
2. core 最复杂的规则 → **candidates.py 候选集筛选**（地点、洗涤状态、最低字段过滤出候选衣物 ID）；用 pytest 独立测试，覆盖地点过滤、完整性、待洗、候选不足、非法 ID。
3. 骨架里哪些文件解释不了 → 当时**大部分文件都不熟悉**，希望生成后逐个解释。

### 8.2 骨架审查的两个问题（`skeleton_review_1.md`，人工回答已确认）

1. 骨架里哪些文件解释不了 → **没有**（所有文件用途已在上表列出并核对实际内容）。
2. 下周第一个测试文件 → **`tests/test_garments.py`**，测 `core/garments.py` 的最低字段校验函数（对应 AC-1.1、AC-1.3「缺最低字段返回具体缺失项、不写入」）。

## 9. 结论与依据

### 真实 Git 提交（`git log`）

| 提交 | 标题 | 内容 |
|---|---|---|
| `efa6227` | docs(project): add AI-generated design and ADRs | 设计 + 五份 ADR（人工批准） |
| `37dcce7` | docs(project): record week08 design review | 两轮设计审查 + 人工回答 |
| `429f776` | feat(project): generate backend and frontend skeleton | 后端/前端骨架 |
| `31d8d96` | fix(project): align environment guidance with agent rules | 改环境变量注入、不建 .env |
| `f439f1d` | fix(project): finalize frontend skeleton review | 移除 oxlint + 最终骨架审查记录 |

### 人工验证结果（用户亲自执行，非 AI 执行）

- `pytest -q project/backend` → **3 passed**（另有 1 条 StarletteDeprecationWarning）。
- `python -m app --help` → 正常输出帮助信息（退出码 0）。
- `npm run build` → TypeScript 编译 + Vite production build **成功**。
- `pip freeze --exclude-editable` → `requirements.lock` 无内容差异。

### 审查结果（AI 自审 + 人工回答）

- 设计审查：第一轮 **11/12**（第 12 条「已提交」未通过）→ 提交 `efa6227` 后最终 **12/12**。
- 骨架审查：第一轮 **9/10**（第 8 条「前端能构建」因 oxlint 未获批准为 PARTIAL）→ 用户决定删除 oxlint 后最终 **10/10**。

### 区分声明

- 上表中「pytest / CLI / 前端构建」是**人工验收结果**，记录在 `skeleton_review_1.md` 的「人工验收记录」里，**不冒充 AI 执行**；AI 在最终审查时复跑了 `npm install` 与 `npm run build`（记录在 `skeleton_review_final.md` 的「命令输出」），二者已分开标注。
- 本文件不伪造 Git 提交、模型名称、命令输出或测试结果；五项 ADR 决定与三个设计审查人工问题（答案均为 A）已分开如实记录，逐字提示词与模型名称等无法核实处已标「待核实」，未编造。
