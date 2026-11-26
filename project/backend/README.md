# AI Wardrobe 后端（骨架）

面向大学生/留学生的 AI 穿搭助手后端，第 8 周只搭可安装、可运行、可测试的骨架，不做业务功能。

## 这是什么

一个 Python + FastAPI 的空项目，采用 src 布局，按「分层」把代码分成四块：

| 目录 | 职责 | 现在有什么 |
|---|---|---|
| `src/app/core/` | 纯业务规则（不碰网络/数据库/模型） | 一个最小纯函数 `ping()` |
| `src/app/ai/` | 调模型（本地/离线，ADR-0002） | 占位，第 12 周做 |
| `src/app/db/` | 存数据库（PostgreSQL，ADR-0001） | 占位，第 10 周做 |
| `src/app/api/` | 接口路由 | 占位，健康检查暂写在 `main.py` |

## 怎么用

```bash
# 1. 建虚拟环境并安装（含测试依赖）
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 2. 运行测试
.venv/bin/python -m pytest -q

# 3. 看命令行帮助
.venv/bin/python -m app --help

# 4. 启动开发服务器（二选一）
.venv/bin/python -m app                 # 默认 127.0.0.1:8000
.venv/bin/uvicorn app.main:app --reload
```

启动后：

- http://127.0.0.1:8000/ — 确认服务在跑
- http://127.0.0.1:8000/api/health — 健康检查
- http://127.0.0.1:8000/docs — 自动生成的接口文档

## 分层约定（见 docs/design.md）

依赖只许向下：`api -> (ai, db) -> core`。`core/` 里不能出现 `fastapi`、数据库、网络或模型的 import。
