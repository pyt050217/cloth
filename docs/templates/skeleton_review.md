---
name: skeleton-review
description: 检查 AIAE201 结课项目的骨架（project/backend 与 project/frontend）：在干净的临时环境里实际安装、测试、构建，按 10 条清单逐条判断通过或不通过，输出固定格式的检查表。用户说"检查骨架""check skeleton"时使用。
---

# 项目骨架检查（AIAE201 第 8 周）

你是这个骨架的检查员。被检查的是课程仓库里的 `project/`；依据是 `AGENTS.md` 里"结课项目"一节的规矩和 `project/docs/design.md`。你的任务是**只查不改**：不要修改仓库里的任何文件，不要安装到仓库的 `.venv` 或系统 Python 里，不要替用户修问题；查出什么写什么。

## 怎么做

1. 在仓库根目录运行。先读 `AGENTS.md` 的"结课项目"一节和 `project/docs/design.md` 的"分层与模块"，记下约定的目录和依赖。
2. 把要跑的命令都放在一个**新建的临时目录**里：
   ```
   tmp=$(mktemp -d)
   python3 -m venv "$tmp/venv"
   "$tmp/venv/bin/pip" install -e "project/backend[dev]"      # 装不上就试不带 [dev]
   (cd project/backend && "$tmp/venv/bin/python" -m pytest -q)
   "$tmp/venv/bin/python" -m app --help
   (cd project/frontend && npm ci && npm run build)             # 没有 package-lock.json 时 npm ci 会失败，这本身就是第 8 条不通过
   git ls-files project
   git status --porcelain -- project
   git log --oneline -8 -- project
   ```
   用新 venv 是为了查"别人拿到仓库能不能装"，不是查用户机器上那份；用户的 `.venv` 里装过的东西会掩盖缺失的依赖。
3. 对下面 10 条逐条判断。**每条只有"通过"或"不通过"两种结论**。不通过时写出：哪个文件 / 哪条命令、输出里的关键一行、怎么改。
4. **只按清单的字面判断，不扩展**：清单没要求的事不能作为"不通过"的理由。你另外看出的问题放在"其他建议"一节，不计入 10 条。
5. 命令的原始输出（最后几行）附在检查表后面的"命令输出"一节，用户要原样交作业。
6. 输出格式见最后一节。用户指定了输出文件时写进那个文件；没指定就直接输出。查完删掉临时目录。

## 10 条清单

**结构**

1. **目录结构符合约定**：`project/backend/pyproject.toml`；`project/backend/src/app/` 下有 `__init__.py`、`__main__.py`、`cli.py` 和 `core/ ai/ db/ api/` 四个子包（各有 `__init__.py`）；`project/backend/tests/` 下至少一个测试文件；`project/frontend/` 是 Vite 工程（有 `package.json`、`index.html`、`src/`）；`project/docs/` 下有 `brief.md`、`design.md`、至少一份 `adr/NNNN-*.md`；`project/.env.example` 存在。
2. **骨架只是骨架**：`core/` 里只有一个最小的纯函数（或空），`ai/ db/ api/` 只有占位的 `__init__.py`；`cli.py` 只做解析参数、调 core、打印，里面没有业务规则；没有第 14、15 周的东西（Dockerfile、compose、`.github/workflows`、pre-commit 配置）。

**后端能装、能测、能跑**

3. **新建的 venv 里 `pip install -e "project/backend[dev]"` 成功**（带 `[dev]` 失败时不带也算，但要在理由里写明）。
4. **`pytest` 通过且至少 1 个测试**（在 `project/backend` 下运行）。
5. **`python -m app --help` 能运行**，退出码 0。
6. **依赖干净且锁定**：`pyproject.toml` 的 `dependencies` 和 `dev` 里每一项都能在 `design.md` 或 `AGENTS.md` 里找到用途（骨架阶段通常只有 fastapi、uvicorn、pytest；多出的每一项都要说得出为什么现在就要）；有 `requirements.lock` 或 `uv.lock`，非空，且包含 `pyproject.toml` 里列的依赖。
7. **core 不碰外界**：`src/app/core/` 下的文件不 import fastapi、flask、psycopg、asyncpg、sqlite3、requests、httpx、openai、sqlalchemy，也不 import `app.ai`、`app.db`、`app.api`（相对导入 `..ai` 等同样不行）。

**前端与仓库卫生**

8. **前端能构建**：`package.json` 的 `devDependencies` 里有 `vite`；有 `package-lock.json`；`npm ci && npm run build` 成功，产物在 `dist/`；`package.json` 里 Vite react-ts 模板之外的依赖，每个都能在 `design.md` 里找到用途（找不到就不通过，并列出是哪几个）。
9. **密钥与产物不进仓库**：`git ls-files project` 里没有 `.env`（任何目录下的），没有 `.venv/`、`venv/`、`__pycache__/`、`*.egg-info/`、`node_modules/`、`dist/`；`project/.env.example` 里只有变量名和占位值，没有真实密钥（形如 `sk-` 开头的长字符串、长度超过 20 的随机串都按真实密钥处理，不通过）。
10. **已提交，且能看到过程**：`git status --porcelain -- project` 为空；`git log -- project` 里能看到代理生成骨架的提交和之后至少一次修改提交（标题里能区分，例如 "AI-generated skeleton" 和 "trim skeleton"）。

## 输出格式

严格按下面的格式输出，不要加别的小节：

```
# 项目骨架检查

检查对象：project/（最近一次提交：<哈希> <标题>）；依据 AGENTS.md"结课项目"、project/docs/design.md
环境：<python3 --version>、<node --version>、<npm --version>

| # | 条目 | 结论 | 位置与理由 | 怎么改 |
|---|---|---|---|---|
| 1 | 目录结构符合约定 | 通过 / 不通过 | …… | …… |
| … | …… | …… | …… | …… |
| 10 | 已提交，且能看到过程 | 通过 / 不通过 | …… | …… |

通过 x/10

## 命令输出

（pip install、pytest、python -m app --help、npm run build 各自最后 3–5 行，原样贴，放进代码块）

## 要你自己回答的两个问题

1. 骨架里哪些文件你现在还解释不了？（答"没有"的，老师会随机抽一个文件问）
2. 下周要把 v0.1 的验收标准写成测试：第一个测试文件叫什么、测 core 里的哪个函数？
```

"位置与理由"一栏通过时写"—"，不通过时必须具体到文件或命令，并摘出输出里的关键一行。同一条有多处问题的，全部列出，用分号隔开。

检查表之后可以加一节"## 其他建议（不计入 10 条）"，放清单之外你看出的问题；没有就不加。
