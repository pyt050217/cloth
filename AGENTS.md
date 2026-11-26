
# AGENTS.md

## 数据约定
- 数据来自欧洲的仪器，小数点可能写成逗号：3,5 就是 3.5，要按数值解析，不算坏行
- 空行静默跳过；其他无法解析的行写到错误流，格式固定为：WARN 第<行号>行: <原文>（行号从 1 开始）
- 没有任何可用数据时：错误流输出"没有可用数据"，退出码 2

## 改动约定
- 每次修改代码，在 weeks/week04/CHANGELOG.md 末尾追加一行：- 日期 改了什么
- 只改 stats.py 和 CHANGELOG.md，不要改数据文件
- 完成修改后运行 `bash weeks/week04/check.sh`，只有输出 PASS 才算完成。
## Git 规矩
- 每完成一个独立的改动就提交一次；标题格式：类型(stats): 一句话，类型只用 feat / fix / docs / test
- 每次提交都要有一行正文，写为什么
- 只 add 点名的文件；不许 git add -A、git add .
- 不许 push、reset --hard、clean、checkout -- .、commit --amend

## 结课项目
- 需求在 project/docs/brief.md，动手前先读
- 只做 brief 里「首个版本」的功能；不在里面的，先问我，不要自作主张加
- 项目代码只放在 project/ 下
- 不得绕过衣橱地点筛选规则；AI 推荐只能引用规则引擎提供的候选衣物 ID。
- AI 识别、活动解析和实际穿搭匹配结果必须由用户确认后才能写入正式数据。
- 不得把计划穿搭当作实际穿搭；穿着次数只在用户确认实际穿搭后更新。
- 不得编造天气、衣物属性、衣物位置或用户偏好；外部服务不可用时显示错误并保留用户输入。
- 修改需求时先更新 `project/docs/brief.md` 的变更记录，并按课程要求提交。

### Week 08 开发规矩

1. **目录结构：** 后端放在 `project/backend`，使用 Python 包 `app` 和 src 布局，包含 `core/`、`ai/`、`db/`、`api/` 子包、`cli.py`，支持 `python -m app` 运行。前端放在 `project/frontend`，使用 React + TypeScript + Vite。具体设计遵循 `project/docs/design.md`。

2. **分层：** 业务规则只放在 `core/` 中。`core/` 不得 import Web 框架、数据库、网络服务或模型。

3. **依赖管理：** 后端新增依赖必须先询问我，只能安装在 `.venv` 中，修改依赖后更新 `requirements.lock`。前端只使用 Vite 官方模板已有依赖，新增库必须先询问我。

4. **日志：** 运行日志写入 `logs/` 目录下的文件；操作记录和模型调用记录写入数据库表。

5. **密钥管理：** 密钥和数据库连接字符串只能从环境变量读取，不得写入代码，不得创建 `.env` 文件。

6. **开发阶段限制：** 第 14 周之前不得生成 Dockerfile 和 CI 配置。
