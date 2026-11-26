# 设计：AI Wardrobe 穿搭助手

> 回答"怎么做"。做什么见 docs/brief.md；这里的每一项都指回 brief 里的某个编号（US、AC、AI、NFR、F）。
> 数据库、模型服务、天气来源、用户身份、照片存储五个技术选择已由用户决定，见 docs/adr/。

## 架构一句话

前后端分离：前端 React + TypeScript + Vite 工程（构建成静态文件后由后端托管）；后端 Python（FastAPI）；数据库 PostgreSQL（见 ADR-0001）；模型服务 本地/离线模型（见 ADR-0002）。

## 分层与模块

| 层 | 目录 | 放什么 | 不放什么 | 依赖谁 |
|---|---|---|---|---|
| core 核心库 | backend/src/app/core/ | `garments.py`——衣物录入校验：最低字段（照片、类别、当前位置、洗涤状态）缺失时返回具体缺失项、不写入（F-1 第 3 步、AC-1.1、AC-1.3）；可选字段（风格/颜色/季节/价格）可空并标「待补充」（AC-1.2）；只有满足最低字段的衣物能进候选集（AC-1.4）。`locations.py`——地点规则：恢复上次手动选择的当前地点、仅从当前地点推荐（AC-4.1、AC-4.2、F-2 第 1 步）；地点须已关联城市/坐标才能用于天气推荐，否则提示手动关联、不猜测（AC-4.3、AC-2.3）。`candidates.py`——规则引擎（候选集硬约束）：按地点、洗涤状态、最低字段过滤出候选衣物 ID（F-2 第 5 步）；待洗衣物可进候选但须在结果提示洗涤状态；候选不足 3 套时不编造、不强行凑数（AC-2.1）。`activities.py`——结构化活动项的数据结构与校验、内置活动分类模板（AI-1 输出、AC-2.4）；解析结果须确认后才生效。`outfits.py`——穿搭组合与穿着记录：一次推荐最多 3 套、每套只能含候选衣物 ID（AC-2.1）；计划穿搭 ≠ 实际穿搭，只有确认实际穿搭后才更新穿着次数、标记待洗（F-3 第 3-4 步、AC-3.2、AC-3.3）。`profile.py`——风格偏好画像：可空、不阻塞使用；作为 AI-2 输入之一（AI-2、brief 约束） | 不碰网络、数据库、模型、文件路径 | 什么都不依赖 |
| ai 模型调用 | backend/src/app/ai/ | `client.py`——唯一调模型服务的模块（本地进程/端点）：超时、重试（次数待定）、失败抛 `ModelUnavailable`，把每次调用元数据（功能、发送摘要、返回、成功/失败、耗时）返回给调用方；不写日志文件、不直接读写数据库。`parse_activity.py`——实现 AI-1（自然语言/模板/手动 → 结构化活动项）。`compose_outfit.py`——实现 AI-2（候选衣物 ID + 已确认活动 + 偏好 → 最多 3 套 + 理由）。`prompts.py`——放提示词 | 不写业务规则；不直接读写数据库；不写日志文件 | core |
| db 存储 | backend/src/app/db/ | 表定义与读写：user、location、garment、activity、outfit、wear_log、model_call、event_log 八张表；照片本体存文件、表里存路径 | 不写业务规则 | core |
| api 接口 | backend/src/app/api/ | 路由：garments、locations、activities、outfits、wears、events；请求格式校验；调 core / ai / db；`weather.py` 用 httpx 调天气服务并解析成统一结构（薄 I/O，不含业务规则）；把 ai 返回的调用元数据写 model_call、每次操作写一条 event_log；错误转状态码；日志中间件写 logs/app.log | 不写业务规则 | core、ai、db |
| cli 命令行 | backend/src/app/cli.py | `garment check`、`candidate list`、`outfit validate`、`wear confirm`、`location current`、`init-db` 等核心操作的命令行入口，用于 v0.1 不经过模型/网页就能验证 core 规则 | 不写业务规则 | core、db |
| frontend 前端 | frontend/src/ | `api/client.ts` 所有接口调用；`pages/` 衣橱页、推荐页、记录页、地点页；`components/` 复用部件 | 不做规则判断（后端为准） | 只通过 /api 接口和后端说话 |

依赖方向只许向下：frontend → api → (ai, db) → core。core 里 `import` 不出现 fastapi、psycopg/asyncpg、sqlalchemy、requests、httpx、openai，也不出现 app.ai、app.db、app.api。天气请求由 api/weather.py 发（网络 I/O 不在 core），core 只决定「地点须已关联城市/坐标、未关联或服务不可用则报错不编造」。

## 数据模型

| 实体 | 字段 | 说明 | 来自 |
|---|---|---|---|
| user | id, sid, created_at | 简化身份标识（学号/用户名，无密码）；衣橱数据按它隔离 | 范围「不做生产级认证」；NFR-3/NFR-4 身份信息；ADR-0004 |
| location | id, user_id, name, city, latitude, longitude, is_current, created_at | 衣橱地点；city/latitude/longitude 手动关联天气区域（可空）；is_current 记住上次选择 | F-4；AC-4.1、AC-4.2、AC-4.3 |
| garment | id, user_id, location_id, photo_path, category, wash_status, style, color, season, price, supplement_flags, wear_count, created_at | 衣服；最低字段 photo/category/location/wash_status；可选字段可空并标「待补充」；wear_count 确认实际穿搭后累加 | F-1；AC-1.1~AC-1.4；F-3/AC-3.2；ADR-0005 |
| activity | id, user_id, raw_text, items(JSON), status(draft/confirmed), created_at | 活动解析结果（结构化活动项）；须确认后（confirmed）才用于推荐 | F-2 第 2-3 步；AC-2.4；AI-1 |
| outfit | id, user_id, location_id, activity_id, garment_ids(JSON), reason, adopted, created_at | 计划穿搭（一套）；一次推荐最多 3 套，每套只含候选衣物 ID | F-2 第 6-7 步；AC-2.1；AI-2 |
| wear_log | id, user_id, outfit_id, garment_ids(JSON), confirmed, worn_at | 实际穿搭；只有 confirmed 才写穿着次数与待洗 | F-3；AC-3.1、AC-3.2、AC-3.3 |
| model_call | id, user_id, feature(AI-1/AI-2), sent_summary, response, ok, error, elapsed_ms, created_at | 模型调用记录；只存摘要，不存未确认原文/身份信息/完整提示词 | NFR-4；ADR-0002 |
| event_log | id, request_id, user_id, action, ok, error, elapsed_ms, created_at | 操作记录 | NFR-4 |

## 接口清单

| 接口 | 方法与路径 | 请求 | 响应（成功 / 失败） | 对应 |
|---|---|---|---|---|
| 进入系统/恢复当前地点 | GET /api/session | — | 200 {user, current_location} / 404 {"error": "还没有衣橱地点"} | AC-4.1 |
| 衣橱列表 | GET /api/garments?location_id= | — | 200 [{garment}] | F-1 第 4 步；US-1 |
| 添加衣服 | POST /api/garments | multipart：photo、category、location_id、wash_status、[style, color, season, price] | 201 {garment} / 400 {"error": "缺少…", "missing": ["category", …]} | AC-1.1、AC-1.3；F-1 第 2-4 步 |
| 补全可选字段 | PUT /api/garments/{id} | {style?, color?, season?, price?} | 200 {garment} / 404 | AC-1.2 |
| 地点列表 | GET /api/locations | — | 200 [{location}] | F-4 |
| 新增地点 | POST /api/locations | {name, city?, latitude?, longitude?} | 201 {location} / 400 | F-4 |
| 切换当前地点 | PUT /api/locations/{id}/current | — | 200 {location} / 404 | AC-4.2 |
| 关联天气区域 | PUT /api/locations/{id}/weather | {city} 或 {latitude, longitude} | 200 {location} / 400 | AC-4.3 |
| 获取天气 | GET /api/locations/{id}/weather | — | 200 {weather} / 400 {"error": "该地点未关联城市/坐标"} / 503 {"error": "天气服务不可用"} | AC-2.2、AC-2.3、AC-4.3 |
| 解析活动 | POST /api/activities/parse | {"text": …} | 200 {items: […], needs_confirm: true} / 503 {"error": "活动解析暂时不可用，请手动录入或重试"} | AC-2.4；AI-1；NFR-2 |
| 确认活动 | PUT /api/activities/{id} | {items: […], confirm: true} | 200 {activity(status: confirmed)} / 400 | AI-1；AC-2.4 |
| 生成穿搭推荐 | POST /api/outfits | {activity_id, location_id} | 200 {outfits: [≤3], weather, insufficient_note} / 400 / 503 {"error": "推荐暂时不可用，可重试"} | AC-2.1、AC-2.2、AC-1.4；F-2 第 5-6 步；AI-2；NFR-2 |
| 采纳穿搭 | PUT /api/outfits/{id} | {adopted: true} | 200 {outfit} / 404 | F-2 第 7 步 |
| 查看计划衣物清单 | GET /api/outfits/{id} | — | 200 {garments: […]} / 404 | AC-3.1 |
| 确认实际穿搭 | POST /api/outfits/{id}/wears | {garment_ids: […], confirm: true} | 201 {wear_log} / 400 {"error": "请先确认实际穿搭"} | AC-3.2、AC-3.3 |
| 操作记录 | GET /api/events | — | 200 [{created_at, action, ok, elapsed_ms, error}] | NFR-4 |

## 故事到层的映射

| 故事 | core | ai | db | api | cli（v0.1） | frontend |
|---|---|---|---|---|---|---|
| US-1 建立衣橱并录入衣服 | garments.py（最低字段校验、待补充、候选资格） | — | garment | POST/GET/PUT /api/garments | `garment check`（AC-1.1、AC-1.3、AC-1.4）；`init-db` | 衣橱页 |
| US-2 获得当日穿搭推荐 | candidates.py（规则引擎）、activities.py（确认才生效）、outfits.py（≤3、只候选 ID）、locations.py（天气区域） | AI-1 parse_activity；AI-2 compose_outfit | activity、outfit、location | parse、确认活动、获取天气、生成推荐 | `candidate list`、`outfit validate`（AC-2.1、F-2 第 5 步） | 推荐页 |
| US-3 记录实际穿搭 | outfits.py（计划 ≠ 实际、确认才更新） | — | wear_log、garment（穿着次数/待洗） | 查看计划清单、确认实际穿搭 | `wear confirm`（AC-3.2、AC-3.3） | 记录页 |
| US-4 管理并切换衣橱地点 | locations.py（恢复/切换、天气区域关联） | — | location | GET/POST/PUT /api/locations、关联天气区域 | `location current`（AC-4.1、AC-4.2、AC-4.3） | 地点页 |

v0.1（第 10 周）只做 core 和 cli 两列（第 9 周先把它们的验收标准写成测试），加 `init-db`。ai 第 12 周接，api 和 frontend 第 13 周。

## 非功能需求落到哪

| 编号 | 设计上怎么满足 |
|---|---|
| NFR-1 容器部署 | 两个容器：后端（托管 frontend 构建出的 dist/）+ 数据库；第 14 周之后用 compose 一起起；浏览器走完 F-2 与 F-3 |
| NFR-2 模型不可用 | ai/client.py 超时或出错抛 `ModelUnavailable`；api 捕获后：活动解析、生成推荐返回 503 和提示，保留用户输入、可重试/手动录入；录入（F-1）、地点管理（F-4）、查看衣橱不经过 ai，仍可用；core、db 不依赖 ai |
| NFR-3 发送边界 | 只有 ai/client.py 能调模型；发送内容由 ai/parse_activity.py、ai/compose_outfit.py 拼装，仅含已确认活动项、候选衣物 ID 与必要属性（类别/季节/颜色）、用户已填风格偏好；不传衣物位置、学号/用户名、未确认原文、候选集之外衣物；天气只展示给用户、不发给模型 |
| NFR-4 日志 | 运行日志：api 中间件给每个请求发编号，用标准库 logging 写一行 JSON 到 logs/app.log（按天滚动，开发时同时打到终端）：时间、级别、请求号、用户、路径、状态码、耗时、失败原因。操作记录写 event_log；模型调用写 model_call（ai/client.py 返回元数据、api 写入）；GET /api/events 按用户查这两张表；日志与表只存 sent_summary，不存未确认活动原文、身份信息、完整提示词 |

## 未决

- 本地模型的具体引擎、超时阈值与重试次数上限（NFR-2/NFR-4 中的数字，第 12 周接 ai 时定）。
- 衣物照片尺寸上限与保留期限（数字，第 10 周做 core/db 时定）。
- 「结合天气给出建议」与 NFR-3「不向模型发送天气」的边界：本设计把天气只展示给用户、不发给模型，由活动类型 + 衣物季节属性承担「穿多厚」判断；是否还需要一条温度 → 厚度的规则需与需求方确认。
- 衣物「位置」是否要层级（地点/房间/衣柜/层）：MVP 先扁平为单一「当前位置」=衣橱地点，层级细节之后再做。
- 内置活动模板/分类的具体集合（第 10 周定）。
