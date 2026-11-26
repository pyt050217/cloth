# 设计文档审查（第一轮）

审查对象：project/docs/design.md、project/docs/adr/（第一轮审查时尚未提交）；对照 project/docs/brief.md

| # | 条目 | 结论 | 位置与理由 | 怎么改 |
|---|---|---|---|---|
| 1 | 结构齐全 | 通过 | design.md 七个二级标题（架构一句话、分层与模块、数据模型、接口清单、故事到层的映射、非功能需求落到哪、未决）齐全，全文无 `<…>` 模板占位 | — |
| 2 | 架构一句话 | 通过 | 四样齐全：前端 React + TypeScript + Vite、后端 Python（FastAPI）、数据库 PostgreSQL、模型服务本地/离线模型；未出现 brief「不做」里的 App/GPS 等 | — |
| 3 | 只写怎么做 | 通过 | 页面（衣橱/推荐/记录/地点页）与接口均对应 US-1~US-4、F-1~F-4；未出现 GPS 自动定位、照片识别、生产级认证、示例衣橱、临时地点合并等「不做」项，未新增功能 | — |
| 4 | 六层都有，依赖向下 | 通过 | 分层表 core/ai/db/api/cli/frontend 六行齐全，「放什么/不放什么/依赖谁」三列都填；core 依赖「什么都不依赖」、ai/db 依赖 core、api 依赖 core/ai/db、frontend 只通过 /api 接口说话 | — |
| 5 | 业务规则只在 core | 通过 | 校验（garments.py）、状态流转（activities.py 确认才生效、outfits.py 计划≠实际）、候选集硬约束（candidates.py）均在 core；ai/db/api/cli 表均写「不写业务规则」、frontend 写「不做规则判断」 | — |
| 6 | AI 和 core 分开 | 通过 | AI-1 → ai/parse_activity.py、AI-2 → ai/compose_outfit.py 均落在 ai 模块；仅 ai/client.py 调模型服务；core 依赖「什么都不依赖」且 import 不含 app.ai | — |
| 7 | 数据模型覆盖要保存的东西 | 通过 | 八张表覆盖 user/location/garment/activity/outfit/wear_log/model_call/event_log；「重新打开能看到 / 重启后还在」的数据均有实体；日志 NFR 的模型调用记录有 model_call 实体，操作记录有 event_log 实体；每实体「来自」列都指回 brief 编号 | — |
| 8 | 接口清单覆盖首个版本 | 通过 | US-1~US-4 的每条 AC 均有对应接口；AC-1.3/AC-2.3/AC-3.3/AC-4.3 错误路径都有失败响应（400 或 503 + 错误体）；「对应」列引用的编号在 brief 里都存在 | — |
| 9 | 映射表完整 | 通过 | US-1~US-4 四行，core/ai/db/api/cli/frontend 六列都填；无 AI 的故事（US-1/US-3/US-4）ai 列写「—」且说得通；写明 v0.1 只做 core 和 cli 两列 | — |
| 10 | NFR 落到设计 | 通过 | brief 的 NFR-1~NFR-4 各有一行设计做法（写模块 + 机制，非复述需求）；模型不可用（ai/client.py 抛 ModelUnavailable、api 返回 503 并保留输入）、发送边界（仅 ai/client.py 调模型、内容由 parse/compose 拼装）、日志（api 中间件写 logs/app.log、操作写 event_log、模型调用写 model_call、GET /api/events 按用户查）三条均写明 | — |
| 11 | ADR 合格 | 通过 | 五份 ADR（0001 数据库、0002 模型服务、0003 天气来源、0004 用户身份、0005 照片存储）均四段齐全（问题/选项/决定/后果），选项≥2 且各含好处与代价，决定对着好处代价说明取舍，后果含付出与「什么时候重新考虑」，均关联 brief 编号 | — |
| 12 | 已提交 | 不通过 | 第一轮审查时 design.md 与 project/docs/adr/ 尚未提交：git log 无对应提交记录，project/docs/ 下的文件仍为未跟踪改动 | 提交 design.md 与五份 ADR 后复审第 12 条 |

通过 11/12

## 审查看不出、要你自己回答的三个问题（人工回答）

1. 这些决定里，哪一个最可能在第 13 周前被推翻？推翻了要改哪些文件？

   - 回答：最可能被推翻的是 ADR-0002「本地/离线模型」，因为尚未实际测试模型效果（尤其结构化输出的稳定性）。若被推翻，需修改 ADR-0002、design.md（架构一句话、ai 层、未决），以及后续 ai/client.py 的端点与 key 读取。

2. core 里最复杂的那条规则是什么？不开页面、不调模型，怎样测它？

   - 回答：最复杂的是 candidates.py 的衣物候选集筛选（按地点、洗涤状态、最低字段过滤出候选衣物 ID）。通过 pytest 独立测试，不依赖前端、数据库和 AI，覆盖地点过滤、衣物完整性、待洗状态、候选不足、非法 ID 等场景。

3. 代理生成的骨架里，哪些文件你现在还解释不了？

   - 回答：目前对大部分骨架文件都不熟悉；希望生成骨架后逐个文件解释，包括每个文件的职责、依赖关系、运行方式和测试方法。
