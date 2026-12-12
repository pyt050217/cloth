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

## 7. 第二轮体验升级（2026-12-12）

五项功能已实现并通过真实验收：

1. **多图上传与拖拽**：添加衣物页支持「单件衣物（1–3 张）」与「日常照片（1–8 张）」两种模式，可多选、拖拽、缩略图预览、删除单张、继续添加，显示张数与大小，上传前校验格式/数量/大小，上传显示百分比进度与失败提示。
2. **一张日常照片识别多件衣物**：Qwen 对每件衣物各返回一个区域（实测一张 flat-lay 返回 top/bottom/shoes 三个区域）；提示词明确禁止把整套当一件、允许同图多个 top；Parser 保留严格坐标校验，单个非法区域只丢弃自己。
3. **原图检测框/编号/箭头 + 批量审核**：每张照片各一块画布，检测框按服务端坐标换算百分比绘制，编号跨图连续，虚线从编号指向框心；右侧卡片可勾选/取消、逐件编辑，确认后一次批量创建（`POST /api/garments/batch`）。
4. **鞋子可选**：合法穿搭为「上衣+下装（+可选鞋）」或「连衣裙（+可选鞋）」；无鞋衣橱实测可生成 `top+bottom`。
5. **天气展示与手动输入**：推荐页显示自动天气（温度/体感/情况/来源/获取时间）；失败时明确提示并可手动输入（温度与情况必填，体感/风/降水可选），手动天气标记 `manual`、优先且只作用于本次生成。

### 真实验收（第二轮）

- **Qwen 多衣物**：`outfit_flatlay.jpg`（CC0）→ HTTP 200，约 7.4 秒，`regions=3`（top 白/条纹、bottom 深绿、shoes 白），坐标均通过边界校验。
- **场景 A**：3 张同一件衣物照片 → 创建 1 件衣物、3 张照片。
- **场景 B**：1 张 flat-lay → 3 个区域 → 批量创建 3 件衣物。
- **场景 C**：2 张日常照片 → 累计 4 个区域（2 块画布、编号 1–4）→ 去重审核后批量创建。
- **场景 D**：无鞋衣橱 → DeepSeek 生成 `top+bottom`，`insufficient_note=null`。
- **场景 E**：自动天气成功 → 显示 10.5°C/体感/毛毛雨/来源 open-meteo/获取时间。
- **场景 F**：手动天气 -3°C/晴（及 33°C/晴）→ DeepSeek 使用手动天气生成，`source=manual`，未写任何表。
- 全量 `pytest` 通过、`npm run build` 通过、`pip check` 无冲突、`git diff --check` 干净。

## 8. 第三轮（2026-12-12）：衣物删除 + 自动天气

### 衣物删除

- 衣橱每张卡片右上角有「删除」；点击弹出二次确认，显示将删除的衣物名称；取消不改动，确认后调用 `DELETE /api/garments/{id}`。
- 删除中按钮显示「删除中…」并禁用，防重复提交；成功后立即从列表移除；失败显示错误、保留原数据。
- 后端：软删除 `garments.deleted_at`；同一事务内照片路径先入 `photo_file_deletions`（reason=`garment_deleted`）、删照片行、软删衣物；提交后删文件，成功即出队，失败留队由 `cleanup-photos` 退避重试。
- Migration **005** 只把 `garment_deleted` 加入 reason 白名单；清理流程仅对该 reason 允许删正式照片，其它 reason 照旧拒绝。

### 自动天气

- 选地点后自动取该地点天气，展示温度/体感/情况/风/降水/来源/获取时间；切换地点立即清空并重取（旧响应不会覆盖）。
- 地点无坐标时提示「补充坐标或改用手动输入」。
- 「使用当前位置」经浏览器授权后按坐标临时查询（`POST /api/locations/by-coordinates/weather`），**不落库**；拒绝/失败不卡页面，仍可用地点天气或手动输入。
- 自动天气进入 `AiInput` 传给 DeepSeek；手动天气仍优先。

### 真实验收（第三轮）

- Open-Meteo：`GET /api/locations/{id}/weather` 200，约 1.4 秒，返回 10.5°C/体感 8.7°C/毛毛雨/来源 open-meteo/fetched_at。
- DeepSeek：`POST /api/outfits/generate` 200，约 5.1 秒，2 套，理由引用「10°C 左右雨天通勤」；生成不写 `outfit_plans`/`wear_events`。
- 浏览器：删除（确认/取消/移除）、自动天气、切换地点重取、无坐标提示、定位拒绝不卡页面、定位成功按坐标取天气（不落库）均通过。
- 全量 pytest / npm build / pip check / git diff --check 全部通过。

## 9. 第三轮（续）：每日穿搭与 Cost Per Wear

### 每日穿搭

- 「每日穿搭」标签：日期选择器 → 当日最多 3 套计划 → 添加/编辑/替换/删除计划 → 确认已穿着 / 撤销穿着。
- **计划 ≠ 穿着**：保存计划只写 `outfit_plans`，不增加次数、不改衣物状态、不算 CPW；点「确认已穿着」才写 `wear_events`。卡片徽章明确显示「仅计划」或「已确认穿着」。
- **限制**：每天最多 3 套计划（数据库触发器 `plan_slot` 保证）；每天最多 3 条有效穿着（规则甲，409）；同一衣物同一天最多计 1 次（`wear_daily_claims` 主键，规则乙）——两套确认计划都含同一件时仍只算 1。
- 撤销按既有 R4 协议恢复衣物状态（多事件时不会停在待洗），次数与 CPW 立即重算。

### 价格与 CPW

- 添加衣物表单与衣橱卡片均可填/改购买价格（单位元、两位小数、非负，存储为整数分；可留空显示「待填写价格」）。
- 衣橱卡片显示：价格、穿着天数、CPW、最近穿着日期。
- 统计表：价格 / 穿着天数 / CPW / 最后穿着；支持 `?sort=cpw`、`?sort=wear`；未填价格或未穿着显示原因而非 0；底部「购买总额」明确标注是总额、不是平均 CPW。

### 真实验收（每日穿搭）

- API：3 套计划后第 4 套 409；同一衣物两套确认后 `wear_days=1`、CPW 不变。
- 浏览器：新增计划 → 徽章「仅计划」→ 确认 → 「已确认穿着」、CPW ¥100.00、穿着天数 1 → 撤销 → 徽章回「仅计划」、CPW 变「尚未穿着」；价格改为 88.50 生效、非法价格被拒。
- 全量 pytest / npm build / pip check / git diff --check 通过。

## 10. 下一阶段：洗涤状态手动管理 + 购衣推荐

### 洗涤状态（D28）

- 衣橱卡片新增「标记待洗 / 标记干净」按钮，直接切换；切换带版本号做乐观并发，若他人已改则提示并以最新状态为准，不覆盖。
- 确认穿着、撤销穿着**都不再改动**洗涤状态；`wear_event_items` 仅保存确认时刻的状态快照。
- 待洗衣物仍不会出现在正常穿搭候选里。
- 新建衣物时的初始 `wash_status` 照旧可用。

### 购衣推荐 Shopping Advisor（D29）

- 新增「购衣推荐」标签：基于本人衣橱的类别 / 颜色 / 保暖 / 版型分布，调用 DeepSeek 给出 3–6 条建议，分「优先补充 / 值得考虑」。
- 每张卡片：名称、类别（上衣/裤子/鞋子/裙子/连衣裙）、颜色、保暖 1–5、版型、推荐原因、衣橱缺口；可「查看已有该类衣物」与「不喜欢」。
- 类别向前兼容：数据库仍是 top/bottom/dress/shoes；裤子/裙子由既有 `bottom` 行派生，不新增枚举值。
- 衣橱资料不足（少于两类或两件）返回空建议 + 说明；模型输出不合规整份拒绝；模型不可用 503。

### 真实验收

- DeepSeek 购衣建议：HTTP 200，约 26–28 秒，返回 5 条（黑裤/白上衣/A 字裙/鞋/连衣裙），均通过 Core 校验。
- 浏览器：购衣推荐页正确分组、展开已有衣物、忽略建议生效；衣橱洗涤状态双向切换正常。
- Core / DB / API 单测全绿；全量 pytest / npm build / pip check / git diff --check 通过。
