# Demo 运行手册（AI Wardrobe MVP）

本文件给**今晚演示**用：怎么起服务、用什么账号、数据从哪来。

## 1. 前置条件

- PostgreSQL 16 已运行，`ai_wardrobe_demo` 库已由管理员创建。
- 环境变量（由启动者注入，不写进仓库、不提交 `.env`）：
  - `DATABASE_URL` → `.../ai_wardrobe_demo`（**只能**指向演示库）
  - `TEST_DATABASE_URL` → `.../ai_wardrobe_test`
  - `VISION_BASE_URL` / `VISION_API_KEY` / `VISION_MODEL`
  - `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL`
  - `UPLOAD_ROOT` 可选；缺省为 `project/backend/var/uploads`

## 2. 初始化与演示数据

```bash
cd project/backend
source .venv/bin/activate
python -m app init-db      # 幂等：建表 + 登记 001–004
python -m app migrate      # 正常应为「没有待应用的迁移」
python scripts/seed_demo.py
```

`seed_demo.py` 只允许写入 `ai_wardrobe_demo`：启动先查 `current_database()`，
不是演示库立即退出（退出码 2）。它按**照片 sha256** 判重，重复执行不会产生
重复衣物或照片；文案调整后重跑会把已有演示衣物的属性对齐到当前定义。

演示账号（本地演示专用，可用 `--username` / `--password` 或 `DEMO_PASSWORD` 覆盖）：

- 用户名：`demo`
- 密码：`demo-pass-2026`

演示衣橱（5 件，每件 1 张真实照片）：

| 衣物 | 品类 | 洗涤状态 | 照片来源 |
|---|---|---|---|
| 深灰色圆领短袖 | top | 可穿 | Wikimedia Commons / CC BY-SA 3.0 |
| 浅蓝色针织毛衣 | top | 可穿 | Wikimedia Commons / Public domain |
| 米色直筒长裤 | bottom | 可穿 | Wikimedia Commons / CC BY-SA 2.0 |
| 白色帆布鞋 | shoes | 可穿 | Wikimedia Commons / CC BY-SA 4.0 |
| 黑色亮片吊带连衣裙 | dress | 待洗 | Wikimedia Commons / CC BY 2.0 |

照片授权与作者逐条记录在 `project/backend/demo_assets/ATTRIBUTION.json`。
演示衣物属性是**预设值**，不是模型识别结果；seed 不调用任何模型。

## 3. 启动

后端：

```bash
cd project/backend
source .venv/bin/activate
python -m app serve --host 127.0.0.1 --port 8000
```

前端：

```bash
cd project/frontend
npm run dev          # 开发期：http://127.0.0.1:5173，/api 代理到 8000
# 或
npm run build && npm run preview
```

浏览器访问 Vite 给出的地址，用演示账号登录。

## 4. 演示路径

1. 登录 `demo / demo-pass-2026`。
2. 衣橱：看到 5 件带照片的衣物。
3. 添加衣物：上传一张单件照片 → 真实 Qwen 识别 → 用户核对/修改属性 → 确认创建。
4. 今日推荐：选地点「上海家」+ 活动 → 真实 DeepSeek 生成 1–3 套 → 显示照片与理由。
5. 刷新页面：登录状态保持；推荐/的天气来自 Open-Meteo，失败时降级为无天气并明确提示。
