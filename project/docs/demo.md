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

## 5. 验收结果（2026-12-12，真实模型）

真实调用记录，不使用 FakeClient。

**Qwen 视觉**（`qwen3.8-flash-next`，代理 `192.168.0.12:3000/v1`）：

- 请求：HTTP 200；耗时约 3.9–4.1 秒；prompt 1515 / completion 303 tokens（冒烟样本）。
- 模型输出：`category=top, color=深灰, style_tags=[短袖,圆领,印花,常规版型], warmth_level=1, confidence=high`。
- 解析结果：`regions=1`，坐标 `0,0,1024,1024`（在 1024×1024 图内，通过服务端校验）。

**DeepSeek 穿搭**（`deepseek-v4.1-flash`）：

- 请求：HTTP 200；耗时约 1.9–12.1 秒；返回 1–3 套。
- 示例（活动=上课，真实天气 11.6°C/体感 9.3°C）：3 套均为 上衣+下装+鞋，理由引用了保暖等级与天气。
- 约束核对：只含本人候选衣物 ID；无越界 ID；不出现在其他地点/待洗的衣物；生成不写 `outfit_plans`/`wear_events`（行数为 0）。

**浏览器全流程**（真实 Edge headless，经 Vite 代理）：

- 注册 → 登录 → 上传照片 → Qwen 识别 → 用户修改 → 创建衣物 → 衣橱显示照片与属性：通过。
- 刷新后登录状态保持；错误密码显示「用户名或密码错误」；空衣橱显示空状态；创建后衣橱计数与缩略图正确。
- 推荐页显示每件单品缩略图、理由与天气；天气不可用时显示降级提示。

## 6. 已知限制

- 无 Linux 原生浏览器；浏览器验收用 Windows Edge headless + CDP 完成。
- `cleanup-photos` 等非核心功能未纳入本次演示范围。
- 演示账号 `demo` 的衣物属性是预设值；真实识别结果只在“添加衣物”流程中由 Qwen 产生并经用户确认。
