# AI Wardrobe 技术设计（与 PRD 1.0-draft 对齐）

- 日期：2026-11-29
- 状态：需求追溯整改稿；具体实现细节需结合现有代码与 ADR 再核验
- 唯一需求来源：[`PRD.md`](PRD.md)。本文件只说明实现结构，不重新定义产品规则。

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

## 4. 建议接口边界

| API/工具 | 读写 | 幂等/审批 | 关键校验 |
|---|---|---|---|
| `get_weather_forecast` | 外部只读 | 不适用 | 城市、日期、超时 |
| `list_available_clothes` | DB 只读 | 不适用 | 会话 user_id、地点归属、状态、confirmed |
| `save_outfit_plan` | DB 写 | approval_id + idempotency_key | 所有权、Look 完整、候选集 |
| `create_or_confirm_wear_event` | DB 写 | event_id + confirm key | 所有权、每日上限、衣物去重、状态版本 |
| `revoke_wear_event` | DB 写 | event_id + revoke key | 所有权、当前状态、事务回算 |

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
