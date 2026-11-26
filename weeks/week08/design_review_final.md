# 设计文档审查（最终）

审查对象：project/docs/design.md、project/docs/adr/（最近一次提交：efa6227 docs(project): add AI-generated design and ADRs）；对照 project/docs/brief.md

| # | 条目 | 结论 | 位置与理由 | 怎么改 |
|---|---|---|---|---|
| 1 | 结构齐全 | 通过 | design.md 七个二级标题（架构一句话、分层与模块、数据模型、接口清单、故事到层的映射、非功能需求落到哪、未决）齐全，全文无 `<…>` 模板占位（接口响应里的 `{…}`/`[…]` 是数据形状写法，非占位符） | — |
| 2 | 架构一句话 | 通过 | 四样齐全：前端 React + TypeScript + Vite、后端 Python（FastAPI）、数据库 PostgreSQL（ADR-0001）、模型服务本地/离线模型（ADR-0002）；未出现 brief「不做」里的 App/GPS 等 | — |
| 3 | 只写怎么做 | 通过 | 页面（衣橱/推荐/记录/地点页）与接口均对应 US-1~US-4、F-1~F-4；未出现 GPS 自动定位、照片识别、生产级认证、示例衣橱、临时地点合并等「不做」项，未新增功能；天气/模型/身份/照片的选型是 brief 明确授权或「未决问题」交由 ADR 定的技术选择 | — |
| 4 | 六层都有，依赖向下 | 通过 | 分层表 core/ai/db/api/cli/frontend 六行齐全，「放什么/不放什么/依赖谁」三列都填；core 依赖「什么都不依赖」、ai/db 依赖 core、api 依赖 core/ai/db、cli 依赖 core/db、frontend 只通过 /api 接口说话；依赖方向只向下 | — |
| 5 | 业务规则只在 core | 通过 | 校验（garments.py 最低字段）、状态流转（activities.py 确认才生效、outfits.py 计划≠实际/确认才更新）、候选集硬约束（candidates.py）均落 core 列；ai/db/api/cli 表均写「不写业务规则」、frontend 写「不做规则判断（后端为准）」；api 只做「收请求、校验格式、调用、返回」 | — |
| 6 | AI 和 core 分开 | 通过 | AI-1 → ai/parse_activity.py、AI-2 → ai/compose_outfit.py 均落在 ai 模块；仅 ai/client.py 调模型服务（prompts.py 放提示词）；core 依赖「什么都不依赖」且明文「import 不出现 app.ai」 | — |
| 7 | 数据模型覆盖要保存的东西 | 通过 | 八张表覆盖 user/location/garment/activity/outfit/wear_log/model_call/event_log；「重新打开能看到 / 重启后还在」的数据均有实体；日志 NFR（brief 为 NFR-4）的模型调用记录有 model_call 实体、操作记录有 event_log 实体；每实体「来自」列都指回 brief 编号 | — |
| 8 | 接口清单覆盖首个版本 | 通过 | US-1~US-4 的每条 AC 均有对应接口；AC-1.3（400 missing）、AC-2.3（400/503）、AC-3.3（400 请先确认）、AC-4.3（400/503）四个 [错误路径] 都有失败响应（状态码 + 错误体）；「对应」列引用的编号（US/F/AC/AI/NFR）在 brief 里都存在 | — |
| 9 | 映射表完整 | 通过 | US-1~US-4 四行，core/ai/db/api/cli/frontend 六列都填；无 AI 的故事（US-1/US-3/US-4）ai 列写「—」且说得通；写明 v0.1 只做 core 和 cli 两列（加 init-db）、ai 第 12 周接、api 和 frontend 第 13 周 | — |
| 10 | NFR 落到设计 | 通过 | brief 的 NFR-1~NFR-4 各有一行设计做法（写模块 + 机制，非复述需求）；模型不可用（ai/client.py 抛 ModelUnavailable、api 返回 503 并保留输入/可重试/手动录入，core、db 不依赖 ai）、发送边界（仅 ai/client.py 调模型、内容由 parse/compose 拼装、不传位置/身份/未确认原文/候选集外衣物）、日志（api 中间件写 logs/app.log 按天滚动、操作写 event_log、模型调用写 model_call、GET /api/events 按用户查）三条均写明 | — |
| 11 | ADR 合格 | 通过 | 五份 ADR（0001 PostgreSQL、0002 本地/离线模型、0003 Open-Meteo、0004 简化学号/用户名、0005 照片存文件系统）均四段齐全（问题/选项/决定/后果），选项≥2 且各含好处与代价，决定对着好处代价说明取舍，后果含「付出」与「什么时候重新考虑」，均关联 brief 编号 | — |
| 12 | 已提交 | 通过 | `git log -- project/docs/design.md project/docs/adr/` 显示 efa6227 已提交 design.md 与五份 ADR；`git status --porcelain -- project/docs/` 为空（无未提交改动）。第一轮未通过的第 12 条已被 efa6227 解决 | — |

通过 12/12

## 其他建议（不计入 12 条）

- **清单模板的 NFR 编号与本 brief 不一致（非设计缺陷）**：审查清单第 7、10 条引用「NFR-5（日志）」，但本项目 brief 只有 NFR-1~NFR-4，其中日志是 **NFR-4**。design.md 按 brief 的 NFR-4 实现（model_call / event_log / logs/app.log / GET /api/events），实质覆盖了清单所指的「模型调用记录与日志」，故判通过。这是清单模板与 brief 的编号差异，不是 design 的问题，无需改设计；若课程要求严格按清单字面，可只把清单里的「NFR-5」读作本项目 brief 的「NFR-4」。
- **「目的地天气」的数据来源待确认**：brief F-2 第 4 步与 AC-2.2 要求「当前地点与**目的地**的天气及全天趋势」，而接口清单只有按衣橱地点的 `GET /api/locations/{id}/weather`；目的地是用户在活动里输入/选择的，其天气如何取得（借道活动解析出的目的地 + Geocoding，还是另加目的地天气接口）未在接口清单里单独写明。design.md「未决」已把「天气 → 厚度」的边界列为待确认，但「目的地天气」这条数据来源本身建议第 10 周定 core 前与需求方确认。此项不阻塞本次审查结论，也不扩大范围。
