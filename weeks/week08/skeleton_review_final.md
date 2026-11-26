# 项目骨架检查（最终）

检查对象：`project/`（最近一次提交 `31d8d96 fix(project): align environment guidance with agent rules`，前端另有本次未提交的修改）
依据：AGENTS.md「结课项目」+「Week 08 开发规矩」、project/docs/design.md、project/docs/adr/（0001–0005）
环境：Python 3.12.3、Node v22.23.2、npm 10.9.8

> 结论只用三种：PASS / FAIL / PARTIAL。证据来源：
> - **（人工验收）**＝用户亲自执行；**（AI 静态检查）**＝AI 读当前仓库文件；**（AI 执行）**＝AI 本次实际跑的命令。

---

## 人工决策记录（本次）

- **决策**：未批准额外 lint 依赖，因此移除 oxlint，回到最简洁的 Vite 官方模板结构。
- **依据**：AGENTS.md 第 8 周规则 3「前端只使用 Vite 官方模板已有依赖，新增库必须先询问我」；oxlint 未经批准，属新增库。
- **执行内容**（仅前端构建配置，未动业务代码）：
  1. `package.json` 删除 `"lint": "oxlint"` 脚本；
  2. `package.json` 删除 `devDependencies` 里的 `"oxlint": "^1.94.0"`；
  3. 删除 `project/frontend/.oxlintrc.json`；
  4. `npm install` 重新生成 `package-lock.json`（移除 oxlint 及 3 个传递依赖），`node_modules` 同步清理；
  5. 未新增 ESLint 或其他 lint 工具。
- **未做**：未 `git add` / `git commit` / `git push`。

## 变更范围与一致性核对

| 检查项 | 结果 |
|---|---|
| `package.json` 与 `package-lock.json` 一致 | （AI 执行）`grep oxlint` 两个文件均无命中；`package-lock.json` 根 `packages[""].devDependencies` 与 `package.json` 的 `devDependencies` 逐项一致（@types/node、@types/react、@types/react-dom、@vitejs/plugin-react、typescript、vite） |
| 构建通过 | （AI 执行）`npm run build` 成功：`tsc -b && vite build` → `✓ 16 modules transformed`、`✓ built in 1.93s`，`dist/` 已产出 |
| 无 oxlint 残留 | （AI 静态检查）`find project/frontend -name "*oxlint*"`（排除 node_modules）无结果 |
| Git diff | （AI 静态检查）仅 3 个文件：`package.json`（-2 行）、`package-lock.json`（-373 行，oxlint 及其传递依赖）、`.oxlintrc.json`（删除，-8 行）；合计 3 改 / 383 删，未触碰业务代码 |

---

## 任务一（最终）：10 条清单逐项检查

| # | 条目 | 结论 | 位置与理由（证据） |
|---|---|---|---|
| 1 | 目录结构符合约定 | **PASS** | （AI 静态检查）`backend/pyproject.toml`；`src/app/` 有 `__init__.py`、`__main__.py`、`cli.py` + `core/ ai/ db/ api/` 四子包（各有 `__init__.py`）；`tests/test_smoke.py`；`frontend/` 有 `package.json`、`index.html`、`src/`；`docs/` 有 `brief.md`、`design.md`、`adr/0001~0005`；`.env.example` 存在 |
| 2 | 骨架只是骨架 | **PASS** | （AI 静态检查）`core/__init__.py` 仅一个纯函数 `ping()`；`ai/db/api` 仅占位 `__init__.py`；`cli.py` 只解析参数/调 core/启动服务器，无业务规则；无 Dockerfile、compose、`.github/workflows`、pre-commit |
| 3 | 新 venv 里 `pip install -e "project/backend[dev]"` 成功 | **PASS** | （人工验收）安装成功；`[dev]`=pytest+httpx（pyproject.toml 内声明并注明用途） |
| 4 | `pytest` 通过且至少 1 测试 | **PASS** | （人工验收）3 passed（另有 1 条 StarletteDeprecationWarning，非失败）；`test_smoke.py` 有 3 个测试函数 |
| 5 | `python -m app --help` 运行、退出码 0 | **PASS** | （人工验收）正常输出帮助信息；`cli.py` 的 `--version` 走 `action="version"` |
| 6 | 依赖干净且锁定 | **PASS** | （AI 静态检查）`dependencies`=fastapi/uvicorn、`dev`=pytest/httpx，四项均有 design.md/ADR 用途注释；`requirements.lock` 非空且含全部四项 |
| 7 | core 不碰外界 | **PASS** | （AI 静态检查）`core/__init__.py` 只有 `ping()`，无任何 import |
| 8 | 前端能构建 | **PASS** | （AI 执行）`package.json` `devDependencies` 有 `vite`（^8.4.0）、有 `package-lock.json`、`npm run build` 成功且 `dist/` 产出；**移除 oxlint 后，`devDependencies` 全部为 Vite react-ts 模板自带（react、react-dom、@types/*、@vitejs/plugin-react、typescript、vite），无模板外依赖**，符合 AGENTS.md 规则 3 |
| 9 | 密钥与产物不进仓库 | **PASS** | （AI 静态检查）`git ls-files project` 无 `.env`（仅 `.env.example`）、无 `.venv/` `__pycache__/` `*.egg-info/` `node_modules/` `dist/`；`.env.example` 仅占位值，无真实密钥 |
| 10 | 已提交且能看到过程 | **PASS** | （AI 静态检查）`git status --porcelain -- project` 现为本次 3 个前端文件改动（未提交，属预期）；`git log -- project` 可见骨架生成 `429f776` 与之后修改 `31d8d96` |

**结论：PASS 10 / 10**

---

## 任务二（最终）：审查问题分析

第一次审查（`skeleton_review_1.md`，原始记录保留未改动，9/10）中唯一 PARTIAL 的**第 8 条已解决**：

| 原问题 | 处置 | 现状 |
|---|---|---|
| `oxlint` 是 Vite react-ts 模板之外、且 design.md 无用途说明的依赖 | 人工决策：未批准额外 lint 依赖 → 移除 oxlint、`.oxlintrc.json`、`lint` 脚本，并同步 `package-lock.json` | 已消除，第 8 条由 PARTIAL → PASS，最终 10/10 |

**当前无 FAIL / 无 PARTIAL、无阻塞问题。**

### 遗留（非阻塞，不计入 10 条，均来自第一次审查）

- StarletteDeprecationWarning（fastapi 0.165.0 / starlette 1.10.0 下的弃用警告）：不影响测试通过，接 api 层时留意即可。
- `.venv` 位于仓库根目录而非 `project/backend/.venv`：已 gitignore，不影响，可不动。
- `cli.py` 默认动作 `uvicorn.run(...)` 略超出「只解析参数+调 core+打印」，但非业务规则、design.md 允许，未判 FAIL。
- 人工验收用 `npm install` 而非 `npm ci`：`package-lock.json` 存在，`npm ci` 同样可行。

---

## 命令输出（本次实际执行）

```
$ cd project/frontend && npm install
removed 3 packages, and audited 29 packages in 7s
9 packages are looking for funding
  run `npm fund` for details
found 0 vulnerabilities

$ npm run build
> frontend@0.0.0 build
> tsc -b && vite build
vite v8.4.0 building client environment for production...
transforming...
✓ 16 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.46 kB │ gzip:  0.30 kB
dist/assets/index-B7qJ8g7q.css    0.23 kB │ gzip:  0.19 kB
dist/assets/index-DucGhUvx.js   219.47 kB │ gzip: 68.87 kB
✓ built in 1.93s

$ git diff --stat -- project/frontend
 project/frontend/.oxlintrc.json    |   8 -
 project/frontend/package-lock.json | 373 ----------------
 project/frontend/package.json      |   2 -
 3 files changed, 383 deletions(-)
```
