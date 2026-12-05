# AI Wardrobe 技术设计（与 PRD 1.0-draft 对齐）

- 日期：2026-11-29（2026-12-05 补入 W10 Core 接口与授权边界摘要）
- 状态：需求追溯整改稿；具体实现细节需结合现有代码与 ADR 再核验
- 唯一需求来源：[`PRD.md`](PRD.md)。本文件只说明实现结构，不重新定义产品规则。
- 2026-12-05 同步说明：仅按 `weeks/week09/test-plan.md` 已冻结的决定补入 Core 接口概要、时区归属、`ActorContext` 授权边界与 Core/DB 职责分界；未改变产品需求、业务规则或测试断言，也未修改 PRD。

## 1. 设计原则

1. 后端认证上下文是用户身份唯一可信来源。
2. 规则引擎生成候选集，LLM 只能在候选 ID 范围内组合。
3. `needs_wash` 与 `available` 分开返回；待洗衣物必须有本次用户主动选择记录。
4. 计划保存与实际穿着 Event 是两个独立写入流程。
5. Event 确认/撤销、衣物状态联动、计数更新必须事务一致。
6. 所有写入接口幂等；前端状态不能代替后端权限和事务校验。

## 2. 逻辑组件

| 组件 | 职责 | PRD 追溯 |
|---|---|---|
| Auth Context | 从会话解析 user_id；拒绝客户端伪造身份 | US-1、T06–T07 |
| Wardrobe Service | 衣物 CRUD、地点归属、状态和确认状态管理 | US-1、T03–T08 |
| Candidate Rule Engine | 生成 available 正常候选与 needs_wash 特殊备选 | US-2、T03–T08 |
| Weather Adapter | Open-Meteo 查询、缓存、手动天气快照 | US-2、NFR |
| Outfit Orchestrator | 请求校验、工具编排、结构化 Look 生成 | US-2、T01–T11 |
| Approval Service | 生成一次性审批凭证并验证 | US-03、T13–T16 |
| Outfit Plan Service | 幂等保存计划，不创建 Event | US-2、T12–T20 |
| Wear Event Service | Event 草稿、确认、撤销、每日上限、幂等 | US-4、T17–T20、EVT-01–EVT-14 |
| Wear Stats Service | 从有效 Event 计算次数与 CPW | US-4、EVT-12–EVT-14 |
| Audit/Logging | 记录操作主体、对象、时间、结果和 request_id | NFR 数据与日志要求 |

### 2.1 Core 模块与接口概要（W10 契约，摘要）

`core/` 只承载**纯业务规则与决策**：接收调用方传入的输入与“已由 DB 读出的快照”，返回显式结果对象；不访问数据库、不开启事务、不发网络请求、不读时钟或文件，也不定义生产认证方案。业务拒绝一律用 Result 表达（`ok=False` 或 `outcome` 取值），不用异常；异常只用于程序错误、非法调用或基础设施故障（如未知 IANA 时区）。

函数签名以 `weeks/week09/test-plan.md` §2.1 为准，本节只列职责概要：

| 模块 | 函数 | 职责 |
|---|---|---|
| `core/garments.py` | `validate_garment(item)`、`is_candidate_eligible(item, *, user_id, location_id)` | 衣物最低必填字段校验与可补充字段标记；按 PRD §4.2 五条件判定单件候选资格 |
| `core/candidates.py` | `split_candidates(items, *, user_id, location_id)` | 生成 `normal` 正常候选与 `needs_wash` 特殊备选，二者分离 |
| `core/requests.py` | `validate_request(request)` | 校验穿搭请求必填字段（`date/city/activity/style_preferences/wardrobe_location_id`）；`style_preferences` 为 `string[]` |
| `core/outfits.py` | `validate_item_ids(item_ids, *, candidate_ids)`、`build_completeness(look)` | 候选 ID 集合校验（越界整份拒绝）；按 PRD §5.1 判定结构完整性 |
| `core/locations.py` | `validate_location_selection(location_id, *, user_locations)` | 仅校验所选地点存在且属于当前用户 |
| `core/wear_events.py` | `effective_local_date(occurred_at_utc, city_timezone)`（另有内部辅助 `count_confirmed_on`）、`plan_confirm`、`plan_revoke`、`count_wear_events` | 本地日期换算、确认/撤销决策、每日上限、条件状态恢复、去重计数；只返回“应写入的变化”，不落库 |
| `core/wear_stats.py` | `actual_cpw(price, wear_count)` | 单件衣物实际 CPW 的纯计算与“暂不可计算”判定 |

`CandidateSets`、`GarmentValidation`、`LookValidation`、`Completeness`、`ConfirmDecision`、`RevokeDecision`、`CpwResult` 等返回对象的字段命名以 test-plan §2.1 与已冻结决定（F-1～F-3）为准；尚未冻结的字段名与枚举字面量（Q-CORE-03/05/10 等）不在本文件另行推断。

**范围约束：** 不设独立 Activity 实体（活动为请求文本）；不提供一次推荐“最多三套”的上限函数；地点模块只做选择与校验，不做恢复、切换或复杂地点管理；V1 只算单件 CPW，不做整套聚合。

## 3. 数据流

### 3.1 今日 Look 生成

1. 前端提交日期、城市、活动、本次偏好和地点 ID。
2. API 从认证上下文取得 user_id，校验地点属于该用户。
3. Weather Adapter 查询天气；天气摘要字段（日期、最低/最高温、天气状况、降水概率、来源和更新时间）可发送给模型，不发送 GPS/精确地址。
4. Candidate Rule Engine 查询当前用户、当前地点、已确认、未删除衣物，拆分 `available` 正常候选与 `needs_wash` 特殊备选。
5. 只有用户显式勾选的待洗 ID 才加入模型本次允许候选集合；模型不能自行扩大集合。
6. LLM 返回结构化 Look；后端校验 ID、类别、完整 Look 和天气附加角色。
7. 前端显示 Look 与待洗标记；用户修改后重新校验。

### 3.2 计划保存

1. 用户查看保存摘要并点击确认。
2. Approval Service 签发与请求、Look 摘要绑定的 approval_id。
3. Outfit Plan Service 校验用户、审批、候选 ID、完整性和 idempotency_key。
4. 事务创建 OutfitPlan；不得创建 WearEvent、不得增加次数、不得改变衣物洗涤状态。

### 3.3 实际穿着 Event

1. 用户从计划或空白表单创建 Event 草稿；计划内容仅作为可编辑预填，不代表实际穿着。
2. 用户检查日期、活动和实际穿着衣物，明确点击确认。
3. Wear Event Service 在事务中锁定用户+本地日期计数，校验当前有效 Event 数少于 3。
4. 对 EventItem 去重；记录衣物确认前状态和 state_version。
5. 创建/确认 Event，将衣物置为 needs_wash，更新统计投影和审计日志。
6. 重复确认按 event_id + confirm 操作键返回原结果。

### 3.4 Event 撤销

1. 用户请求撤销所属 Event。
2. 服务端校验权限，按 event_id + revoke 操作键幂等。
3. 事务将 Event 置为 revoked，次数/CPW 重算。
4. 对每件衣物仅在当前 state_version 与 Event 写入后的版本一致、状态仍为系统设置的 needs_wash 时恢复确认前状态；否则保留用户后来修改的状态并产生提示。
5. 释放当日有效 Event 名额。

### 3.5 时区与日期归属（D1、D2）

- Event 的本地日期按**本次所选（穿搭请求）城市对应的时区**确定，不得用服务器系统时区代替业务城市时区。
- 时区一律使用 **IANA 时区标识**（如 `Asia/Tokyo`）；未知时区名属配置/基础设施错误，可用异常表达。
- 每日有效 Event 上限（每用户每个本地日期最多 3 条 confirmed）与每日统计均以对应的**本地日期**为分组依据。
- 撤销一条有效 Event 后，相应每日有效 Event 名额得到释放。

> PRD §6.3 的“跨时区旅行日期归属 `[待用户确认]`”与 §16.4 的时区说明仍保留原文；本节只记录本周已冻结的 D1 落地，不改写 PRD。

## 4. 建议接口边界

| API/工具 | 读写 | 幂等/审批 | 关键校验 |
|---|---|---|---|
| `get_weather_forecast` | 外部只读 | 不适用 | 城市、日期、超时 |
| `list_available_clothes` | DB 只读 | 不适用 | 会话 user_id、地点归属、状态、confirmed |
| `save_outfit_plan` | DB 写 | approval_id + idempotency_key | 所有权、Look 完整、候选集 |
| `create_or_confirm_wear_event` | DB 写 | event_id + confirm key | 所有权、每日上限、衣物去重、状态版本 |
| `revoke_wear_event` | DB 写 | event_id + revoke key | 所有权、当前状态、事务回算 |

### 4.1 授权边界：`ActorContext`（AUTH-1～AUTH-7，W10 接口边界）

`ActorContext` 是**认证上下文**：至少含 `user_id`（当前操作者）与 `source`（可信来源标签，如 `session` / `local_submitter` / `test_injected`）。它只由可信层构造，向下只读传递。

| 规则 | 含义 | 归属层 |
|---|---|---|
| AUTH-1 | Core **不负责认证**，只接收调用方传入的 `user_id`/`location_id` 等普通业务上下文做纯规则判定；Core 的 `user_id` 参数**不是安全边界** | Core |
| AUTH-2 | W10 只读 CLI 只用隔离的本地夹具，不访问共享用户数据库 | CLI（夹具） |
| AUTH-3 | DB 写操作需要**可信 `ActorContext`**；缺失或不合法即拒绝，且不做任何写入 | DB / Service |
| AUTH-4 | `ActorContext` **不得**由普通 CLI `--user-id` 直接构造；写命令 `wear confirm` 不接受 `--user-id`，传入即由参数解析层拒绝（非 0 + stderr 明示、不静默忽略），只能由可信层（服务端会话 / 本地提交者上下文 / 测试显式注入）产生 | CLI / Service |
| AUTH-5 | DB 必须验证 `ActorContext` 对目标 Event 的**所有权**（`event.user_id == actor.user_id`）后才写入 | DB |
| AUTH-6 | pytest 可通过**显式注入**测试 `ActorContext` 验证授权行为，但不得据此伪造生产认证，也不得绕过被验证的归属检查 | 测试 |
| AUTH-7 | 越权拒绝**零副作用**：`Event.status`、`Garment.status/state_version`、穿着次数与 CPW 均不变；测试须在拒绝后**重查数据库**确认 | DB |

- 身份必须来自可信认证上下文（认证层 / 服务端会话）；客户端、模型或命令行传入的 `user_id` 一律不可信。
- **归属校验失败必须拒绝操作，且不产生部分写入**（拒绝路径整体不提交事务）。
- CLI 的 `--user-id` 不作为真实身份认证凭据；其余生产认证方案（登录、会话、令牌、口令策略）不在本阶段决定，留待 W13。

### 4.2 Core 与 DB 的职责边界（D8）

| 关注点 | Core（纯规则） | Service / DB |
|---|---|---|
| 输入 | 接收输入与快照 | 负责数据读取，组装快照交给 Core |
| 判定 | 执行纯业务判断，返回显式结果对象 | 依据 Core 返回的决策执行写入 |
| 身份/归属 | 无身份概念，只接收 `user_id` 入参 | 校验 `ActorContext` 身份与目标对象归属 |
| 事务/并发 | **不**访问数据库、**不**启动事务、**不**直接写入持久化数据 | 负责事务、锁与并发控制；拒绝路径不提交 |
| 持久化 | — | 负责持久化与唯一约束 |

> 原则：Core 决定“该不该、结果是什么”，DB 保证“原子、唯一、并发安全”。Core 不 import Web 框架、数据库、网络服务或模型。

## 5. 天气与模型边界

天气服务首选 Open-Meteo，缓存默认 30 分钟。天气查询超时 8 秒。天气不可用时保留输入，用户可手动提供天气，来源标记为 user_provided。

运行时模型名称尚待实际 API 验证并由 ADR 冻结；项目资料中提及的 DeepSeek V4 Pro 是开发模型背景，不能直接推定为运行时 API 模型。LLM 超时 25 秒。当前不做任何衣物/穿搭图像识别，因此模型验证仅覆盖文本理解、Function Calling、结构化输出、候选 ID 遵循和延迟。

## 6. 数据与隐私

发送模型的内容仅限当前任务所需的用户输入、请求偏好、天气摘要和合法候选衣物必要字段。不得发送密钥、认证令牌、其他用户数据或无关个人资料。日志记录 request_id、工具名、耗时、错误码、候选数、审批和幂等结果；不得记录 API Key 或完整凭据。

## 7. 一致性约束

- Event 的 `event_id` 唯一；EventItem 对 `(event_id,item_id)` 建唯一约束。
- 每日 3 条限制必须通过数据库事务/锁或等效并发控制实现。
- 确认/撤销、衣物状态联动和统计变更必须原子提交，或采用 transactional outbox。
- CPW 不作为独立累加真相；从已核对价格与有效 Event 数计算。
- 计划保存绝不触发实际穿着流程。

## 8. 与 ADR 的关系

现有 ADR 应逐项复核：数据库需支持事务、唯一约束和并发控制；模型服务 ADR 应验证目标 API 模型和 Function Calling；天气 ADR 需记录 Open-Meteo 的非商业原型边界；用户身份 ADR 必须坚持服务端会话身份；照片存储 ADR 在当前 MVP 不启用图片上传时应标记为未来能力，不得据此引入图像识别。
