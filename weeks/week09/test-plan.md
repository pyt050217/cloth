# 第 9 周：AI Wardrobe 系统测试计划（最终审查稿）

所有测试用例、样本与测试代码都由 AI 代理按 AGENTS.md 规范编写，由项目负责人审定业务逻辑与独立依据。
- **项目名称：** AI Wardrobe（今日穿搭规划 + WearEvent / 穿着次数 / 实际 CPW）
- **来源版本：**
  - Brief：工作区当前版本（未提交，sha256 `0e8b1719…8936e`）
  - Design：工作区当前版本（未提交，sha256 `75516a3e…3cdff`）
  - PRD：`project/docs/PRD.md`（未提交，sha256 `4197e86c…d372b`，1.0-draft，2026-11-29）
  - v0.1 Issue：#12
  - 代码基线：`git rev-parse HEAD` = `85e3c47df3ebc12ba602c8bb08563ccc39a32cf2`（分支 `week09-tests`）
- **审定人及日期：** 待项目负责人审定（第 4 节）

> 本文同时是测试安排与执行记录。第 3 节的用例已落成测试代码（`project/backend/tests/`），第 5 节为 2026-12-05 的真实复跑结果（`test-output.txt`）；Core/CLI 业务函数仍为接口骨架，测试按设计为 Red。

---

## 0. 基线与来源核对

| 项目 | 值 |
|---|---|
| `git rev-parse HEAD` | `85e3c47df3ebc12ba602c8bb08563ccc39a32cf2` |
| 当前分支 | `week09-tests` |
| 已读文档 | AGENTS.md、brief.md、PRD.md、design.md、adr/0001–0005、test-plan-template.md、test_review.md、ai-reading-template.md、Issue #12 |
| 现有 Core | 仅 `core/__init__.py::ping()`；草案模块均未创建 |
| 现有 CLI | 仅 `--help/--version/--host/--port/--check`；Issue 子命令均未实现（`test-output.txt` §6–§8） |
| 现有测试 | `tests/test_smoke.py` 3 条冒烟 |

### 0.1 本阶段已批准的业务决定（D1–D8，测试期望的合法来源）

| 编号 | 决定 | 影响 |
|---|---|---|
| **D1** | WearEvent 日期归属按**本次穿搭请求所选城市时区**计算 | 覆盖 PRD §6.3（PRD:212）原 `[待用户确认]` |
| **D2** | 每用户每城市本地日期最多 **3 条** confirmed Event；**撤销释放名额** | 每日上限用例 |
| **D3** | 本周建立**全系统**测试安排，实际测试优先 Core / CLI | 第 1 节保留全系统 |
| **D4** | **衣物照片不属于 V1 必填字段**，不实现图像识别 | 最低字段不含 `photo`；不再引用旧 design 的 photo |
| **D5** | **“最多三套 Look”不作为 V1 必遵规则**（PRD 无明确依据） | 删除三套上限用例；Issue 需修订 |
| **D6** | **不保留独立 Activity 实体**；活动作为请求文本 | 取消 `activities.py`；改为请求字段校验 |
| **D7** | **Locations 只负责已有地点的选择与校验**，不做复杂地点管理 | 取消恢复/切换/天气区域；`location current` 不属 V1 |
| **D8** | **WearEvent 业务规则归 Core**；DB 负责持久化、事务、唯一约束、并发 | Core 纯决策函数 + W11 DB 集成测试分界 |

### 0.2 整改摘要（相对阶段一）

| 原条目 | 处理 |
|---|---|
| C-03（photo 是否必填） | **已裁定**：D4，最低字段不含 photo |
| C-08（独立 Activity 实体） | **已裁定**：D6，删除 `activities.py`，改为请求校验用例 |
| C-11（最多三套） | **已裁定**：D5，不作 V1 规则，删除用例 |
| C-23（恢复/切换地点） | **已裁定**：D7，收敛为“选择/校验已有地点” |
| C-05 WearEvent 归属 | **已裁定**：D8，Core 纯规则 + DB 事务分界（见 §2.1、§5.6） |
| CLI 身份 | 本版新增授权边界分析（§2.2、Q-CLI-ID） |
| CPW 精度/舍入/币种/多件 | 精度/舍入/币种/折扣仍待决（Q-CPW-1/2/3/5）；多件聚合已移出 V1（X-3） |

### 0.3 阶段二整改（AGENTS.md 已批准）

| 冲突 | 处理 |
|---|---|
| X-1 业务拒绝用 Validation Result | 新增 §2 统一约定；C-09 断言 `LookValidation(ok=False, invalid_ids={…})`；~~C-22 断言 `outcome == "rejected_status"`~~（**已按 F-4 移出 W10 Core，`rejected_status` 不再被任何用例使用，见 §0.8**）；接口表移除业务异常 |
| X-2 天气附加角色不进 W10 Core | C-11 编号保留、移出 W10，改标 W12 编排层；§5.5 登记 |
| X-3 V1 只算单件 CPW | C-25 收窄为单件；多件聚合登记为 V1 范围外 |
| X-4 `style_preferences` = `string[]` | 类型固定为 `string[]`；空数组语义见 §0.4 订正（**不判缺失**） |
| X-5 时区 = IANA 名称 | 关闭 Q-CORE-08；C-13 明确未知时区属配置错误 |
| X-6 W10 Core CLI / W11 DB | 无需修改，保持原样 |

### 0.4 阶段二审查后的最后修订（仅本文件）

| 项 | 处理 | 依据 |
|---|---|---|
| `style_preferences` 空数组语义 | **订正**：空数组合法、不判缺失；C-08 拆成“字段缺失则拒绝”与“空数组则通过”两个独立断言 | PRD §3.2 未规定该字段非空；PRD 中仅 `city`（`### 7.1 get_weather_forecast` 参数表，PRD.md:311）与 `activity`（`### 7.3 save_outfit_plan` 参数表，PRD.md:348）被明确要求非空 |
| CLI 身份边界 | §2.2.1 改为**三层**职责表（Core 业务上下文 / W10 CLI 夹具上下文 / W11–W13 认证与归属校验）；CLI-03 改为夹具参数、CLI-07 增越权拒绝断言 | PRD §4.2 条件 1、§14、§18、T07；AGENTS.md `user_id` 规则 |

### 0.5 最终审查冻结的授权边界与一致性订正（仅本文件）

**A. 新增冻结项：`ActorContext` 授权边界（只冻结测试与接口边界，不决定生产认证方案）**

| 编号 | 规则 | 落地位置 |
|---|---|---|
| **AUTH-1** | **Core 不负责认证**，只接收调用方提供的业务上下文（`user_id`、`location_id` 等普通入参），做纯规则判定 | §2.2.1 层①；C-03、C-06 |
| **AUTH-2** | **W10 CLI 仅使用隔离的本地 fixture**，不访问共享用户数据库 | §2.2.1 层②；CLI-03 |
| **AUTH-3** | **W11 DB 写操作需要可信 `ActorContext`**；缺失或不合法时拒绝，不做任何写入 | §2.2.1 层③；CLI-07 |
| **AUTH-4** | **`ActorContext` 不得直接由普通 CLI `--user-id` 参数构造**；`wear confirm` 不接受该参数，传入即拒绝（非 0 + stderr 明示），不得静默忽略；只能由可信层（服务端会话 / 本地提交者上下文 / 测试显式注入）产生 | §2.2.1 层③、§2.2.2；CLI-07③ |
| **AUTH-5** | **DB 必须验证 `ActorContext` 对目标 Event 的所有权**（`event.user_id == actor.user_id`）后才写入 | CLI-07；§5.6 |
| **AUTH-6** | **pytest 可以通过显式注入测试 `ActorContext` 来测试授权行为**（不伪造生产认证，也不绕过被验证的归属检查） | CLI-07；§3.3 注 |
| **AUTH-7** | **越权拒绝不得修改 Event、Garment 或统计数据**：拒绝路径必须零写入、零计数变化、零状态变化 | CLI-07；§5.6 |

> 边界声明：以上只冻结“测试与接口边界”。**生产环境的完整认证方案（登录、会话、令牌、口令策略）不在本周决定**，仍留待 W13，见 §5.5 与 Q-CLI-ID。

**B. 一致性订正（本轮核对发现并修正）**

| # | 位置 | 原状况 | 订正 |
|---|---|---|---|
| K-1 | §5.7 表 | 把 C-02 与 C-01/C-08/C-12 并列写成 `ok is False`，但 C-02 是成功用例（`ok=True`） | 拆开：C-02 单列为 `ok is True` + `supplement_flags` |
| K-2 | Q-CLI-05 | 写“W10 或 W11 交付”，与 X-6（W10 Core CLI / W11 DB）矛盾 | 收敛为“`init-db`/`wear confirm` 属 **W11**” |
| K-3 | §2.3 | Q-CORE-01、Q-CLI-01、Q-CLI-04 编号空缺且无说明 | 增加“编号空缺说明”，明示已退役、**不重排编号**以保引用稳定 |
| K-4 | C-06“还未验证” | 写“CLI 身份（Q-CLI-ID）”，但 C-06 是 Core 用例 | 改为“Core 不做认证（§2.2.1 层① / AUTH-1）” |
| K-5 | §5.2 | 只有总数，没有 W10/W11/W12 分布 | 补 §5.2 分布表 |

**C. 全量一致性核对结果（本轮逐项枚举，非抽样）**

| 对象 | 应有 | 实有 | 结论 |
|---|---|---|---|
| D1–D8 | 8 | 8（§0.1） | 一致，未改动 |
| X-1～X-6 | 6 | 6（§0.3） | 一致，未改动 |
| AUTH-1～AUTH-7 | 7 | 7（本文件 §0.5 A） | 新增冻结 |
| Core C-01～C-25 | 25 编号 / 24 在用 | 25（C-01..C-25 连续，无缺号）；在用 24（C-22 按 F-4 移出 W10 Core，编号保留不重排） | 一致 |
| CLI CLI-01～CLI-09 | 9 | 9（连续；CLI-09 于 2026-12-04 新增） | 一致 |
| Core 类别分布（在用） | 24 | 正常 7 + 错误 4 + 边界 11 + 正常+边界 1 + 错误+正常 1 | 与 §5.2 完全吻合（错误原为 5，扣除 C-22） |
| 编号用例总数 | 33 | 23（W10 Core）+ 7（W10 CLI）+ 2（W11）+ 1（W12） | 与 §5.2 分布表吻合（**已扣除 F-4 移出的 C-22，已加入 CLI-09**） |
| 测试函数（展开后） | 35 | Core 24（W10 23 + W12 1）、CLI 11（W10 7 + W11 4） | 见 §5.2 口径表（**已扣除 C-22、已加入 CLI-09**） |
| Q-CORE | 02,03,04(残),05,07,10 共 6 个在用 | 6 | 01 已退役；**06、08、09 已关闭**（09 于 F-6 关闭，剩余细项转 Q-CORE-10） |
| Q-CLI | ID,02,03,05 共 4 个在用 | 4 | 01、04 已退役，已加说明 |
| Q-CPW | 1,2,3,5 共 4 个在用 | 4 | Q-CPW-4 已关闭（X-3） |

> **C-25 唯一例外**：状态为 `待确认`（CPW 精度/舍入/币种/折扣未定），按 §3.2 表头约定**先不写断言**，其测试路径记为“待定”。这不违反“不把未实现标记 PASS”。统一口径见 §5.2：**编号用例 33 条；全部计划函数 35 个；W10 可编写测试函数 30 个（Core 23 + CLI 7）**；C-11 归 W12，C-25 暂无测试路径，**C-22 已按 F-4 移出 W10 Core**；**CLI-09 于 2026-12-04 新增**（CLI 6→7）。

### 0.6 最终审查补充修订（仅本文件）

| 项 | 修订 |
|---|---|
| CLI-07 第三分支语义 | 原写法“`--user-id` 不被当作 `ActorContext`，结果仍按真实提交者判定”会被误读为**参数被静默接受**。现明确：CLI **不支持** `--user-id`，传入即由参数解析层拒绝（非 0 退出码 + stderr 明确提示不受支持 + 不执行任何写入）。所有权不匹配的 DB 拒绝仍由第二分支独立验证。 |
| 测试数量口径 | 统一为：编号用例 **33** → 全部计划函数 **35** → W10 可编写 **30**（Core **23** + CLI **7**）。本文其余位置若出现“W10 Core 25 个函数”一律以 §5.2 口径表为准。（本行为 2026-12-03 按 §0.8 F-4 移出 C-22 后的口径；2026-12-04 新增 CLI-09 后已按 §5.2 更新为 33/35/30） | C-22 后的数值；移出前为 33 / 35 / 30。） |
| C-23 拆分 | 按 PRD §6.5 只保留**数值计算**；“是否可计算”已由 C-24 独立覆盖，“精度与舍入”留 C-25 待确认。C-23 的断言仅限 PRD 可直接推出的等值（300 ÷ 3 = 100），**不规定**小数位、舍入方式、展示格式或**结果币种**。 |
| C-23 币种核查 | PRD **没有**“默认币种为 CNY”一类规定。`currency` 只是 `ClothingPrice` 的字段（PRD.md:547）；§6.5 只规定“不同币种不得直接相除或混合统计”（PRD.md:224）。CNY 唯一出处是 EVT-12 夹具及其验收文案“100 CNY/次”（PRD.md:579）。**夹具使用 CNY ≠ 产品必须使用 CNY**，故删除 C-23 结果侧的 `currency == "CNY"` 断言，币种处理仍列 Q-CPW-3 待确认。 |

### 0.7 第二批冻结的接口决定（项目负责人已确认，2026-12-03）

| 编号 | 决定 | 影响 |
|---|---|---|
| **F-1** | `GarmentValidation.missing` 的类型为 `frozenset[str]` | C-01、C-07；测试用集合相等断言，不依赖顺序 |
| **F-2** | `GarmentValidation.supplement_flags` 的类型为 `frozenset[str]` | C-02 |
| **F-3** | `deleted_at` **不纳入** `supplement_flags`，属于系统生命周期字段 | C-02；与 §2.1.1 既有说明一致，本次升级为冻结项 |

> 冻结范围仅限上述三个返回字段的类型与归属；**不**改变 C-01～C-05 已审查的测试行为，也**未**冻结 `CandidateSets` 的字段名与 `is_candidate_eligible` 之外的接口（仍见 Q-CORE-03）。

### 0.8 第三批冻结：C-22 移除、draft 撤销允许、Q-CORE-09 关闭（项目负责人已确认，2026-12-04）

| 编号 | 决定 | 影响 |
|---|---|---|
| **F-4** | **采纳建议 A：C-22 移出 W10 Core 测试范围。** 不新增 Event 编辑函数，不给 `plan_confirm` 增加编辑参数；C-15 重复确认幂等（`already_confirmed`）保持不变。PRD §6.3 / EVT-08“已确认 Event 不允许直接编辑，必须先撤销并新建 `event_id`”的产品约束**继续有效**，测试责任转移到 W11 Service / W13 API | §3.2 删除 C-22 行；§5.2 编号数与函数数相应下调 |
| **F-5** | **`draft` 状态的 WearEvent 允许撤销**，属正常业务路径，**不得**归入 `rejected_status`（该值不再被使用）；不新增 outcome/字段/异常类型。业务行为已冻结，**`RevokeDecision` 对 draft 撤销的返回契约细节保留为未决**（见 §2.3 Q-CORE-10），不自行推断 | §2.1.6 状态语义；附录 B.3 |
| **F-6** | **Q-CORE-09 关闭**：删除“`draft` 撤销是否允许”与“`rejected_status` 覆盖范围（含 C-22 直接编辑）”两项疑问。剩余独立未决项**降级登记**，不再阻塞任何 W10 用例（见 §2.3 Q-CORE-10） | §2.3 |

> **F-4 的边界（重要）：** 移除 C-22 **不代表删除 EVT-08**，也不代表取消“已确认 Event 不可直接编辑”的产品约束。它只表示：W10 Core 没有、也**不应新增**编辑入口，因此在 Core 层无法构造该用例；约束由“不存在编辑接口”这一设计事实满足。详见 §5.5 的后续测试责任登记。

> **F-5 的边界：** 本节只冻结“draft 可以撤销”这一业务行为，**未**冻结 `plan_revoke` 的签名、`RevokeDecision` 结构或 `outcome` 取值。`plan_revoke` 在 `draft` 输入下返回什么，仍属未决（Q-CORE-10），**不得写成断言**。

---

## 1. 整个系统怎样验证（保留全系统安排）

分层：`core`（纯规则）→ `CLI`（调 core，输出/退出码）→ `db`（PostgreSQL：事务/唯一/并发）→ `AI/模型` → `API` → `页面` → `部署`。W9 出计划；**Core/CLI 测试代码与执行在 W10**；DB 起 W11，AI W12，API/前端 W13，部署 W14+。

### 1.1 Must（PRD §2.1）

| 需求 | 用户可观察行为 | 样例与通过标准 | 层 | 周次 | 状态 |
|---|---|---|---|---|---|
| M-01 输入穿搭请求 | 缺日期/城市/活动/偏好/地点时列出缺失项，不进入生成 | 5 项各缺一 → `missing` 精确集合；全填 → 通过 | **core** `validate_request` + API | **W10**；API W13 | 待实现（C-08） |
| M-02 查询天气 | 按城市+日期取天气并记来源；失败可手填 | 正常 W1；失败 `unavailable` 保输入；手填 `user_provided` | API + AI | W12–W13 | 待实现 |
| M-03 查询真实可穿衣物 | 只返回当前用户/已确认/当前地点/`available`；`needs_wash` 单列 | 夹具精确集合；待洗单列 | **core** | **W10** | 待实现（C-01～C-07） |
| M-04 生成完整 Look | 按 §5 结构；不足 `incomplete`，不虚构/不待购 | 方案 A/B；缺鞋/缺外套 → `incomplete` | **core**（结构）；AI W12（天气附加角色） | **W10**；W12 | 待实现（C-09、C-10；C-11 移至 W12） |
| M-05 修改与重新生成 | 替换只从候选集选，替换后重校验 | 候选集外 ID → 整份拒绝 | core + AI | W10/W12 | 待实现 |
| M-06 确认后保存计划 | 无审批不保存；保存的是计划非 Event | 无 `approval_id` → 拒绝；有 → 只写 OutfitPlan | API + db | W13 | 待实现（DB/API） |
| M-07 失败恢复 | 失败保留输入/草稿，不谎报成功 | 分项失败注入 | API + 页面 | W13 | 待实现 |
| M-08 WearEvent | 草稿/确认/撤销；每日 ≤3；幂等；撤销释放名额；状态恢复 | 第 4 条拒绝；撤销释放；重复确认只计一次 | **core**（规则）+ **db**（事务/并发） | **W10** core；W11 db | 待实现（C-13～C-21；C-22 按 F-4 移出，见 §0.8） |
| M-09 穿着次数 | 按 confirmed Event 计；同 Event 内同衣物只计一次 | 同 Event 重复 → +1；同日两 Event → +2 | **core** | **W10** | 待实现（C-21） |
| M-10 实际 CPW | 已核对价 ÷ 有效 Event 次数；未知/0 次不算 | 300/3=100；未知或 0 次 → 暂不可计算 | **core** | **W10** | 待实现（C-23、C-24）；口径待决（Q-CPW） |

### 1.2 Should（PRD §2.2）

| 需求 | 行为 | 样例/通过标准 | 层 | 周次 | 状态 |
|---|---|---|---|---|---|
| S-01 天气来源与更新时间 | 展示来源/日期/更新时间；手动标“用户提供” | 字段可见且来源正确 | API + 页面 | W13 | 待实现 |
| S-02 搭配理由 | 理由引用本次天气/活动/偏好/候选属性 | 每个事实可回指输入；出现输入外事实 → 失败 | AI 质量 | W12 | 待实现 |
| S-03 手动补充天气 | 服务不可用时填温度/状况/降水并标来源 | 快照 `source=user_provided` | API + 页面 | W13 | 待实现 |
| S-04 查看已保存计划 | 按日期查计划，不显示为实际穿着 | 详情无次数/Event 字样 | API + 页面 | W13 | 待实现 |

### 1.3 Won't（PRD §2.3）—— 反向守卫

不得进入 V1 代码或测试：图像识别、身材/虚拟试穿、商品购买评估、电商搜索/比价、待购清单补入、长期记忆自动学习、社群/电商、GPS、自动下单/自动记录、语音/相册、**复杂地点管理**。`outfits` 不得因缺品类生成“推荐购买”条目（M-04、§5.3）。

> **D5 特别说明：** “一次推荐最多三套”仅出现在 Issue #12 与旧 design，**PRD 无此规则**，故不写入 V1 测试；Issue 正文需修订（见剩余冲突 R-02）。

### 1.4 AI 功能验证安排（本周只定方法，不调模型）

| AI 能力 | 要证明 | 方法 | 周次 |
|---|---|---|---|
| 完整 Look 生成（AI-2） | 只引用本次候选 ID；结构合法；理由可追溯 | 固定夹具 + 结构化校验 + ID 集合比对 | W12 |
| 越界率 = 0%（PRD §10） | 越界 ID 被整体拒绝 | 输出 ID 与候选集比对 | W12 |
| 模型不可用降级（NFR-3/6） | 保输入/候选，提示重试，不产虚构 | 超时/错误注入 | W12 |
| 发送边界（PRD §14） | 只发必要字段 | 检查请求载荷 | W12 |

> AI 质量记录字段可参考 `teacher-analysis/ai-quality-cases.json` 的**结构**，但其数据属教师另一系统，**不得照搬**；W12 需自建衣橱/天气夹具与人工判定规则。

### 1.5 非功能需求

| NFR | 要证明 | 方法 | 层 | 周次 |
|---|---|---|---|---|
| PRD §14 隐私安全 | 身份来自后端、按用户隔离、日志无密钥 | 越权请求 403/空；日志白名单 | API/部署 | W13–W14 |
| PRD §8.3 超时重试 | 天气 8s、LLM 25s、保存 5s，可恢复错误重试 1 次 | 超时注入 | AI/API | W12–W13 |
| PRD §10 P95 ≤15s | 端到端 P95 | 固定网络/测试集，nearest-rank | 部署 | W14–W15 |
| NFR-2 持久化 | 重启后已确认数据在，草稿不误写 | 重启重查 | db/部署 | W11/W14 |
| NFR-3/6 模型不可用/失败隔离 | 无模型仍可看/改/手选 | 停模型跑主流程 | API/AI | W12–W13 |
| NFR-7 CPW 可追溯 | CPW 回指已核对价+有效 Event | 审计字段回查 | db/API | W11/W13 |
| AGENTS 分层 | `core/` 不 import web/db/网络/模型 | 静态检查 | **W10** | 待实现 |

### 1.6 T01–T20 / EVT-01–EVT-14 总映射

| 用例组 | 层 | 周次 | W10 可测 |
|---|---|---|---|
| T01、T02、T04、T05、T08、T12、T19 的纯规则部分 | core | W10 | 是 |
| T03（待洗单列）、T06/T07（越权/伪造身份） | core 规则 + API 身份 | W10 规则；W13 API | 规则可测 |
| T09/T10、T11、T13–T18、T20 | API/AI/db | W12–W13 | 否 |
| EVT-02、03、05、06、07、08、09、10、11、12、13 纯规则 | core | W10 | 是（**EVT-08 例外：W10 Core 无编辑入口，按 F-4 转 W11 Service / W13 API，见 §5.5**） |
| EVT-01（draft 不计数不改状态）、EVT-04（并发）、EVT-14（事务回滚） | db | W11 | 否（DB 集成） |

> **EVT-01 / EVT-07 名实对应（本轮核对补记）：**
> - **EVT-07**（同衣物同日两条 Event 分别计数）由 **C-21** 的 `[E1,E2]` 分支覆盖（C-21 行原写 `EVT-06/07` 简写，故全文检索不到 `EVT-07` 字样）。已覆盖，不新增编号。
> - **EVT-01**（创建 draft 后次数不变、衣物状态不变）**本周无 Core 用例**：`create_wear_event_draft` 属 PRD §18 的 DB 写入契约，W10 Core 不提供该函数（§5.4 无此项）。因此本行已把它从“core / W10”移到 **db / W11**，见 §5.5；**不得**把它记成“C-14 已覆盖”。
> - **EVT-08**（已确认 Event 不允许直接编辑，必须先撤销旧 Event 再新建 `event_id`）——按 **F-4**（§0.8）移出 W10 Core：Core 侧不存在编辑入口，无函数可调用、无输入可构造。**产品约束不因此失效**，测试责任转 **W11 Service 测试 / W13 API 测试**，见 §5.5。**不得**记为“已通过”或“需求删除”。EVT-08 与 C-15 不重叠：C-15 只测同一 `event_id` 重复确认的幂等（`already_confirmed`），不涉及“修改内容后再次提交”。

---

## 2. 本周确认的函数契约与待决问题

> 现行 `design.md` 是需求追溯稿，**已删除旧版 Core 模块清单/数据模型/接口清单**；Issue #12 只给模块名。本阶段已冻结的接口决定见 **§0.7（F-1～F-3）** 与 **§0.8（F-4～F-6）**，夹具字段与地点来源冻结见 **§C.5（F-CLI-07 / F-CLI-FIELD / F-CLI-DELETE / F-CLI-08）**；§2.1 各表「状态」列仍标「待确认」的行不写成断言。（2026-12-05 订正：原文引用「§0.9」，本文件并无该节，属失效交叉引用；订正只改引用指向，不改任何冻结决定、用例数或接口契约。）Core 硬约束：纯函数、无网络/DB/时钟/文件；`user_id` 由上游可信上下文显式传入（D8）。

> **Validation Result 统一约定（AGENTS.md Week09）：** Core 的业务校验一律返回显式结果对象（如 `Validation(ok, missing/reason, …)`），**不以异常、也不以裸 `True/False` 表达业务拒绝**。异常只用于程序错误、非法调用或基础设施故障。凡下文出现“拒绝/失败”的业务语义，均指 Result 的 `ok=False` 或 `outcome` 取值，不是 `raise`。

### 2.1 Core 接口建议（C-05 / D8：Core 决策，DB 持久化）

核心原则：Core **只做纯状态转换决策**，输入是“已由 DB 读出的快照”，输出是“应当写入的变化”；**不执行事务、不加锁、不连库**。事务与并发由 DB 层负责（§5.6）。

#### 2.1.1 `core/garments.py`（PRD §4.4、§6.1 `WardrobeItem`；D4）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `validate_garment(item)` | 衣物字典 | `GarmentValidation(ok, missing, supplement_flags)` | 无 | 无 | PRD §6.1 `WardrobeItem`；D4（不含 photo） | 待确认 Q-CORE-02 |
| `is_candidate_eligible(item, *, user_id, location_id)` | 衣物 + 当前用户/地点 | `bool` | 无 | 无 | PRD §4.2 | 待确认 Q-CORE-02 |

- `missing` 的用户输入必填集：`name, category, wardrobe_location_id, status, confirmed`（系统生成的 `item_id/created_at/updated_at` 不纳入；`photo` 依 D4 不纳入）。
- `supplement_flags`：`color, style_tags, warmth_level`（`deleted_at` 为系统字段，不纳入）。
- 待确认：异常/返回结构命名、是否把 “confirmed 必须 true” 作为录入必填还是候选条件（Q-CORE-02）。

#### 2.1.2 `core/candidates.py`（PRD §4.1、§4.2）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `split_candidates(items, *, user_id, location_id)` | 衣物列表 + 用户/地点 | `CandidateSets(normal, needs_wash)` | 无 | 无 | PRD §4.1/§4.2 | 待确认 Q-CORE-03 |

- `normal` 仅 `available` 且满足 §4.2 五条件 + 最低字段；`needs_wash` 单列；`needs_wash` 仅用户显式勾选后才并入允许集合（PRD §4.1）。

#### 2.1.3 `core/requests.py`（M-01、PRD §3.2；D6）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `validate_request(request)` | 请求字典 | `RequestValidation(ok, missing)` | 无（业务拒绝用 Result） | 无 | PRD §3.2；D6 | 已定 X-4；Q-CORE-04 基本关闭（剩余细项见 §2.3） |

- 必填：`date, city, activity, style_preferences, wardrobe_location_id`；`activity` 为**文本**，空串/空白视为缺失（D6）。不做独立实体、不做确认状态。
- `style_preferences` **固定为 `string[]`**（X-4；AGENTS.md Week09）。
- **空数组 `[]` 是合法输入，表示“本次无特殊风格偏好”，不判为缺失**（§0.4 订正）。PRD §3.2 只把该字段列为“必填”，并未规定非空；PRD 中仅有 `city`（`### 7.1 get_weather_forecast` 参数表“非空城市名称”，PRD.md:311）与 `activity`（`### 7.3 save_outfit_plan` 参数表“非空”，PRD.md:348）被明确要求非空，`style_preferences` 没有同类约束。因此“字段缺失/为 `null`”才判缺失，“字段存在但为空数组”判通过。
- 由此 `RequestValidation` 需能区分**“字段缺失”**与**“字段存在但为空数组”**：前者进 `missing`，后者不进。是否把空数组原样透传给编排层属 Q-CORE-04 的剩余细项。

#### 2.1.4 `core/outfits.py`（PRD §4.3、§5）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `validate_item_ids(item_ids, *, candidate_ids)` | Look ID + 候选集 | `LookValidation(ok, invalid_ids)` | 无（业务拒绝用 Result） | 无 | PRD §4.3 | 已定（X-1）；字段名待 Q-CORE-05 |
| `build_completeness(look)` | 角色→ID | `Completeness(status, missing_roles, notes)` | 无 | 无 | PRD §5.1/§5.3 | 已定：**仅缺角色/结构**，天气附加角色不进 Core（X-2、Q-CORE-06 已关闭） |

- 函数名 `build_completeness`（原草案 `check_completeness`）与 §2.1.6 的 `plan_*` 命名一致，均为“返回判定 Result”。
- **不提供** `limit_outfits`（D5：三套不是 V1 规则）。
- **天气附加角色（≤15℃ 外套、≥40% 防雨）不在本函数参数中**（X-2）：由 W12 编排层在拿到完整 Look 后另行校验；W10 Core 只判定 §5.1 结构完整性与 §5.3 “不得虚构/不得待购”。

#### 2.1.5 `core/locations.py`（D7、PRD §2.3、§4.2.3）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `validate_location_selection(location_id, *, user_locations)` | 地点 ID + 该用户已有地点列表 | `LocationCheck(ok, reason)` | 无 | 无 | PRD §2.3“仅允许选择已有的衣橱地点标识”；§4.2.3 | 待确认 Q-CORE-07 |

- **只做**：所选地点存在、属于当前用户。**不做**：恢复上次地点、切换、创建/删除地点、天气区域关联（D7、PRD §2.3 Won't）。

#### 2.1.6 `core/wear_events.py`（M-08，PRD §6.1–§6.4；D1/D2/D8）

定义数据结构（纯 dataclass/字典，无 ORM）：

- `WearEvent`: `event_id, user_id, local_date, timezone, activity_text, status, idempotency_key, items[]`
- `WearEventItem`: `item_id, wash_status_before, state_version_before, state_version_after`
- `GarmentState`: `item_id, status, state_version`

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `effective_local_date(occurred_at_utc, city_timezone)` | UTC 时间 + **IANA 名称**（如 `Asia/Tokyo`） | `date` | `UnknownTimezone`（**属基础设施/配置错误，可用异常**） | 无 | D1；AGENTS.md Week09；PRD §16.4 | 已定 X-5 / Q-CORE-08 关闭 |
| `count_confirmed_on(events, local_date)` | 当日 Event 列表 | `int` | 无 | 无 | PRD §6.2；D2 | **内部辅助（不单独测试）** |
| `plan_confirm(event, *, same_date_events, garment_states)` | Event + 同日 Event + 衣物快照 | `ConfirmDecision(outcome, event_status_after, item_snapshots, garment_updates, count_delta, reason)` | 无 | 返回“应写入”的新状态，不落库 | PRD §6.2/§6.3/§6.4；D2/D8 | 待确认 Q-CORE-10（仅字段名/枚举取值） |
| `plan_revoke(event, *, garment_states)` | Event + 衣物快照 | `RevokeDecision(outcome, event_status_after, garment_updates, count_delta, restore_warnings)` | 无 | 同上 | PRD §6.3/§6.4；D2/D8 | 待确认 Q-CORE-10（仅字段名/枚举取值；`draft` 撤销的返回契约细节） |
| `count_wear_events(events, *, item_id)` | confirmed Event 列表 | `int`（Event 内去重、跨 Event 累加） | 无 | 无 | PRD §6.2；EVT-06/07 | 待实现 |

**关键决策语义（来自 PRD，明确部分）：**
> `outcome` 是 `ConfirmDecision`/`RevokeDecision` 的 Result 字段取值（枚举字符串），**业务拒绝一律是 `outcome`，不是异常**（AGENTS.md Week09）。测试断言 `decision.outcome == "…"`，不得写 `pytest.raises`。
- `plan_confirm`：`draft` 且 `count_confirmed_on(same_date_events) < 3` → `confirmed`；每件衣物去重后置 `needs_wash`，记录 `wash_status_before` 与 `state_version_before/after`，计数 +1（EVT-02/06）。

> **`count_confirmed_on` 的定位（2026-12-04 本批核查）：** 它是 `plan_confirm` 判定每日上限的**内部辅助函数**，**不单独分配测试编号、不单独断言**。理由：①PRD §6.2 只规定“每位用户每个本地日期最多 3 条有效 Event”这一**业务结果**，未要求暴露独立的计数接口；②§5.7 的拒绝方式表中无任何用例以它为断言对象；③其行为已由 **C-16**（`same-day-three-confirmed` 拒绝第 4 条、`mixed-draft`、`mixed-revoked` 证明只按 `confirmed` 计数）与 **C-17**（撤销后释放名额、第 4 条可确认）通过 `decision.outcome` **间接完整覆盖**。**接口定义保留**（§2.1.6 不删除该行），仅将其状态由“待实现”改为“内部辅助（不单独测试）”，不新增测试编号、不改动任何测试。
- 已 `confirmed` 且同 `event_id` 再确认 → `already_confirmed`，`count_delta` 为空（EVT-02 幂等）。
- `count = 3` 时确认第 4 条 → `rejected_daily_limit`（EVT-03；D2）。
- `revoked` 事件不得重新确认；须新建 `event_id`（PRD §6.3；EVT-08）。
- `plan_revoke`：`confirmed` → `revoked`；仅当衣物当前 `state_version == state_version_after` 且状态仍为系统设的 `needs_wash` 时恢复 `wash_status_before`；否则保留并写入 `restore_warnings`（EVT-09/10）；计数 -1、名额释放（EVT-05；D2）。
- `plan_revoke`：**`draft` 状态允许撤销**（F-5，§0.8）——属正常业务路径，**不是** `rejected_status`，也不得新增任何拒绝取值。`draft` 撤销的返回结构（`outcome` 取值、`count_delta` 是否为空、是否产生 `garment_updates`）**未冻结**，见 Q-CORE-10，**本轮不写断言、W10 无对应用例**。
- 已 `revoked` 再撤销 → `already_revoked`，无扣减（EVT-11 幂等）。
- 已确认 Event 不允许直接编辑，只能撤销后新建（EVT-08）。**该约束在 W10 Core 层无可执行入口**（Core 无编辑函数，F-4），按 §5.5 转 W11 Service / W13 API 验证；此处仅记录产品约束，不产生 W10 用例。

**明确不测（本层）：** 并发两条同时确认（EVT-04）、事务回滚（EVT-14）、`(event_id,item_id)` 唯一约束、锁 → 属 DB 集成（W11，§5.6）。**不得用 mock 数据库把上述伪装成 Core 单测。**

#### 2.1.7 `core/wear_stats.py`（M-10、PRD §6.5）

| 函数 | 输入 | 返回 | 异常 | 状态变化 | 依据 | 状态 |
|---|---|---|---|---|---|---|
| `actual_cpw(price, wear_count)` | `Price(amount, currency, verified)` 或 `None`；有效 Event 次数 | `CpwResult(value, currency, reason)`（`currency` 是否属结果契约**待确认**） | 无（返回“暂不可计算”） | 无 | PRD §6.5；EVT-12/13 | 公式与“暂不可计算”已定（C-23/C-24）；结果币种、精度/舍入/折扣待确认（Q-CPW-1/2/3/5） |

- 已定：未核对价 / 次数=0 → `value=None` 且 `reason` 非空，不除零（PRD §6.5；EVT-13）。
- 已定：已核对价 ÷ 有效次数 的**数值**按公式计算（PRD §6.5；EVT-12）。
- **V1 范围（X-3）：** 只计算**单件衣物**实际 CPW，输入 `price` 与**单件** `wear_count`；**不做整套/多件聚合**（AGENTS.md Week09）。
- **未定（不写成断言）：** 金额精度、展示舍入、退款/折扣口径（PRD.md:227 明示 `[待用户确认]`，见 §2.3 Q-CPW-1/2/5）。**币种：PRD 未规定默认币种**，也未规定结果必须携带/回显币种，见 Q-CPW-3。多件聚合已移出 V1，见 §5.5。

#### 2.1.8 本阶段不属于 Core 的授权层（§0.5 AUTH-3～AUTH-7）

Core 上述 7 个模块**均不接收 `ActorContext`**，也不做认证或所有权判定。`ActorContext` 只出现在 **W11 DB 写路径**（`db/`）与 **W13 API 会话层**，原因：

| 关注点 | 为什么不能在 Core | 归属 |
|---|---|---|
| 身份可信性 | Core 是纯函数，无法区分“可信会话”与“任意入参” | 服务端会话 / 本地提交者上下文 |
| 目标 Event 所有权 | 需要读数据库中的 `event.user_id`，Core 不连库 | DB 写操作事务内校验（AUTH-5） |
| 拒绝零副作用 | 需要“拒绝后不提交事务”，Core 无事务概念 | DB 事务边界（AUTH-7） |

> 因此 W10 Core 的 `user_id` 参数**不是安全边界**，只是业务上下文；测试中不得把它写成“越权防护”。

### 2.2 CLI 接口建议与授权边界

**现状：** 仅 `--help/--version/--host/--port/--check`；6 个子命令均 `unrecognized arguments`（退出码 2）。

#### 2.2.1 身份来源与授权边界（重点；§0.5 AUTH-1～AUTH-7）

AGENTS.md 与 PRD §14 要求：用户身份由**后端认证会话**决定，客户端/模型传入的 `user_id` 一律不可信（PRD §4.2 条件 1、T07）。CLI 没有 HTTP 会话，因此必须把三个阶段分开说清楚，不得混用：

| 层次 | 身份从哪来 | 能不能作为授权依据 | 测试要证明什么 |
|---|---|---|---|
| **① Core 函数（AUTH-1）** | **不解析身份、不做认证**。`user_id` / `location_id` 只是调用方传入的普通业务上下文，Core 当作“已由可信层确定的事实”做纯过滤 | **不能**。纯函数，任何人直接调用都能传任意 `user_id` | 只证明“**给定** user_id 与 item.user_id 不一致时该衣物被排除”（C-06）。**不得**声称这是越权防护 |
| **② W10 CLI 测试（AUTH-2）** | 只用**隔离的本地 fixture**（`tmp_path` 下的 JSON），夹具里自带 `U-A`/`U-B` 与两地点 | **不能**。CLI **不支持** `--user-id`；`--fixture-user` 只是“选哪份夹具”的说明，不是身份 | 证明 CLI **正确把夹具身份透传给 Core 并按结果输出**（CLI-03）；证明 CLI 只读夹具、**不连共享用户数据库**；证明未知参数 `--user-id` 被拒绝而非忽略 |
| **③ W11 DB 接入 / W13 API（AUTH-3～AUTH-7）** | 必须拿到**可信 `ActorContext`**：W13 由登录会话构造；W11 CLI 由本地提交者上下文构造；pytest 由测试**显式注入** | **能**（这才是授权边界） | 伪造/缺失 `ActorContext` → 拒绝；`ActorContext` 与目标 Event 归属不符 → 拒绝（AUTH-5）；且**拒绝时零写入**（AUTH-7）。PRD T06/T07 是 **API 侧**同名场景（W13），W11 CLI 用例按同一原则设计，不直接复用 T06/T07 编号 |

**`ActorContext` 最小契约（本阶段冻结，字段名待 Q-CLI-ID 细项）**

- 至少包含 `user_id`（当前操作者）与 `source`（可信来源标签：`session` / `local_submitter` / `test_injected`）。
- **构造限制（AUTH-4）：** `ActorContext` **不得**由普通 CLI `--user-id` 参数直接构造。`wear confirm` 等写命令**不接受** `--user-id`；一旦传入即由参数解析层拒绝（非 0 退出码 + stderr 明示不受支持），**不执行任何业务动作**，**不得静默忽略**。W10 只读命令若需指定夹具用户，只允许 `--fixture-user`。
- **所有权校验（AUTH-5）：** DB 写操作在事务内比较 `event.user_id == actor.user_id`；不等即拒绝，不进入 UPDATE。
- **拒绝零副作用（AUTH-7）：** 越权拒绝路径必须满足 `Event.status` 不变、`Garment.status/state_version` 不变、穿着次数与 CPW 不变；测试须在拒绝后**重查数据库**确认，而不是只看退出码。
- **pytest 注入（AUTH-6）：** 授权测试通过显式构造的测试 `ActorContext`（`source="test_injected"`）驱动，**允许**这样做；但**不得**用“注入超级上下文”绕过被验证的归属检查，也不得用 mock 掉 DB 归属查询来假装越权被拒。

**其余约束：**

- CLI 无 HTTP 会话，故 **CLI 本身永不构成认证**；CLI **不提供** `--user-id` 这类身份参数，`--fixture-user` 只用于选择夹具、**不是身份**。
- 建议 v0.1 CLI 定位为**单用户本地工具**：从本地配置/环境变量（如 `AI_WARDROBE_USER_ID`）读取当前用户，文档明确“本地信任边界、非认证”。
- **W10 CLI 用例（CLI-01～CLI-06、CLI-09）一律只读本地夹具文件，不得连接任何共享数据库。** 若要指定夹具用户，只允许 `--fixture-user`。
- 测试**不得**断言“`--user-id` 能防止越权”；跨用户隔离的保证只在 W11 DB 归属校验与 W13 API（服务端会话）验证。
- 待确认（**生产环境完整认证方案不在本阶段决定**）：本地单用户身份的载体、`ActorContext` 的确切字段与构造入口、是否支持多用户切换（Q-CLI-ID）。

#### 2.2.2 命令建议

| 命令 | 参数 | stdout | stderr | 退出码 | 文件行为 | V1 归属 | 状态 |
|---|---|---|---|---|---|---|---|
| `garment check` | `<path>`（JSON 衣物） | 成功/校验摘要 | 缺失字段清单，无 Traceback | 0/非 0 | 只读 | **W10 Core CLI** | 待确认 Q-CLI-02 |
| `candidate list` | `--location <id> --fixture <file> --fixture-user <id>`（W10 只读夹具；W11 改读 DB）。**2026-12-04 补充（CLI-09 / F-CLI-08）：省略 `--location` 时，地点取自夹具中该 `--fixture-user` 的 `current_location_id`；不跨地点合并候选；不增加 `--location` 参数。该规则为 2026-12-04 新增补充决定，**不得**追溯解释为 F-CLI-07 原本已规定。未传 `--location` 且夹具用户无 `current_location_id` 的行为未冻结** | 候选 ID 列表；待洗单列 | 地点无效原因 | 0/非 0 | 只读 | **W10 Core CLI** | 待确认 Q-CLI-03；身份见 §2.2.1 层② |
| `outfit validate` | `<path>`（Look）+ `--fixture <file> --fixture-user <id>`（Q-CLI-06 冻结，见下） | complete/incomplete + 缺失角色 | 越界 ID 原因 | 0/非 0 | 只读 | **W10 Core CLI** | 接口已定（Q-CLI-06）；文案仍待 Q-CLI-02 |
| `wear confirm` | `--event <id>`（**不接受 `--user-id`**） | 确认结果 | 上限/幂等/归属拒绝提示 | 0/非 0 | 写 DB | **W11 DB 集成** | 待确认 Q-CLI-05；需 `ActorContext`（§2.2.1 层③、AUTH-3～AUTH-5） |
| `init-db` | 无（读 `DATABASE_URL`） | 建表摘要 | DB 错误 | 0/非 0 | 建表 | **W11 DB 集成** | 待确认 Q-CLI-05 |
| `location current` | — | — | — | — | — | **不属 V1（D7）** | Issue 需修订 |

- 输出格式（人读 vs JSON）、成功/失败措辞、退出码语义（建议 0=成功、1=业务失败、2=用法错误）均待确认（Q-CLI-02），不擅自冻结。

#### 2.2.3 `outfit validate` 的候选来源（Q-CLI-06 已冻结 2026-12-04；Q-CLI-07 于 2026-12-04 按 F-CLI-07 冻结）

**负责人决定（方案 A）：`outfit validate` 的候选集由本地测试夹具提供。**

```
python -m app outfit validate <look.json> --fixture <fixture.json> --fixture-user <user_id>
```

| 参数 | 用途 | 是否必填（W10） | 缺失时行为 |
|---|---|---|---|
| `<path>` | Look 文件（角色 → `item_id` 对象） | **必填** | argparse 报用法错误，非 0 退出，不执行校验 |
| `--fixture <path>` | **本地测试夹具**，提供候选集所需的衣物与地点数据 | **必填** | 同上（用法错误）；**不得**回退到默认路径、全量文件或任何数据库 |
| `--fixture-user <user_id>` | **仅用于选择夹具中的用户上下文**，决定“哪位用户的衣物参与候选计算”；该用户的 `current_location_id` 决定当前衣橱地点（F-CLI-07） | **必填** | 同上 |

**用途边界（重要）：**

- `--fixture` 与 `--fixture-user` **只在 W10 的本地只读 CLI 中存在**，属测试夹具机制。它们**不是**身份认证、不是授权边界（AUTH-1/AUTH-2；§2.2.1 层②）。
- `--fixture-user` **不构成**对生产身份的模拟：真实用户身份只能来自服务端认证上下文（PRD §4.2 条件 1、§14；AGENTS.md `user_id` 规则）。W10 测试**不得**据此断言“越权已被防护”。
- 两个参数**不读数据库、不读网络**；夹具 JSON 是唯一数据来源（AGENTS.md 分层：`core/` 纯函数，CLI 只做 I/O 与调用）。

**候选集生成规则：**

1. 候选集**必须**由 Core 规则引擎生成（`core.candidates.split_candidates`，内部复用 `core.garments.is_candidate_eligible`），**不得**在 CLI 中另写一套过滤逻辑（AGENTS.md「业务规则只放在 `core/`」）。
2. 候选集必须**独立于 Look 文件**生成：先按夹具与用户算出候选 ID 集合，**再**与 Look 中的 ID 比对。**禁止**从 Look 反推候选集——那会使校验恒真、失去意义。
3. Look 中每个**已有衣物 ID** 必须属于步骤 2 得到的候选集合；任一越界即整份 Look 无效（PRD §4.3）。
4. 结构完整性（PRD §5.1）由 `core.outfits.build_completeness` 判定；越界由 `core.outfits.validate_item_ids` 判定。两者与 C-09/C-10 共用同一 Core 契约。
5. 待洗（`needs_wash`）衣物默认不在正常候选内（PRD §4.1）；本命令**不提供**“用户主动勾选待洗”的入口，因此对待洗衣物 ID 一律按越界处理。若未来需要支持，须另行授权。

**夹具结构（F-CLI-07 / F-CLI-FIELD / F-CLI-DELETE 已冻结，见 §C.5）：** 与 `candidate list` 的 `--fixture` **同一结构**，确保两个命令共用同一份夹具文件。

```json
{
  "users":     [{"user_id": "U-A", "current_location_id": "wardrobe-main"}],
  "locations": [{"location_id": "wardrobe-main", "name": "主衣橱", "user_id": "U-A"}],
  "items":     [{"item_id": "A-TOP-01", "user_id": "U-A",
                 "wardrobe_location_id": "wardrobe-main", "name": "A-TOP-01",
                 "category": "top", "confirmed": true, "status": "available",
                 "deleted_at": null}]
}
```

| 层 | 字段 | 规则 | 冻结依据 |
|---|---|---|---|
| `users[]` | `user_id` | 与 `--fixture-user` 匹配，确定“当前测试用户” | F-CLI-07 |
| `users[]` | `current_location_id` | **该用户的当前衣橱地点**；CLI 据此确定候选地点，**不加** `--location` | **F-CLI-07** |
| `locations[]` | `location_id` | **衣橱地点实体自身的主键**（不属衣物） | F-CLI-FIELD（区分语义） |
| `locations[]` | `name`、`user_id` | 地点名与归属用户 | — |
| `items[]` | `wardrobe_location_id` | **衣物所属地点外键**，统一用此名，**不用** `location_id` | **F-CLI-FIELD** |
| `items[]` | `deleted_at` | 可空；`null` = 未删除，非空 = 已删除，**不得进入候选集** | **F-CLI-DELETE** |

**字段语义区分（关键）：** `locations[].location_id` 是**地点实体的主键**，`items[].wardrobe_location_id` 是**衣物上的地点外键**，两者**不是同一字段**，不得互相替代或改名。F-CLI-FIELD 只统一了衣物侧命名。

> **`deleted_at` 格式说明：** PRD §6.1 仅规定该列为 `datetime/null`，**未规定字符串格式**。测试夹具采用 `"YYYY-MM-DD"`（如 `"2026-11-30"`）**仅是夹具表示方式**，不是 PRD 已冻结的业务规则，不得据此断言产品行为。

**候选集生成规则（补强）：**

1. 候选集**必须**由 Core 规则引擎生成（`core.candidates.split_candidates`），**不得**在 CLI 中另写一套过滤逻辑（AGENTS.md「业务规则只放在 `core/`」）。
2. **候选集只能包含该用户 `current_location_id` 所指向地点内的合法衣物**；不得跨地点合并（F-CLI-07）。
3. 候选集必须**独立于 Look 文件**生成：先按夹具、用户与当前地点算出候选 ID 集合，**再**与 Look 中的 ID 比对。**禁止**从 Look 反推候选集——那会使校验恒真、失去意义。
4. Look 中每个**已有衣物 ID** 必须属于步骤 3 得到的候选集合；任一越界即整份 Look 无效（PRD §4.3）。
5. 结构完整性（PRD §5.1）由 `core.outfits.build_completeness` 判定；越界由 `core.outfits.validate_item_ids` 判定。两者与 C-09/C-10 共用同一 Core 契约。
6. 待洗（`needs_wash`）衣物默认不在正常候选内（PRD §4.1）；本命令**不提供**“用户主动勾选待洗”的入口，因此对待洗衣物 ID 一律按越界处理。若未来需要支持，须另行授权。
7. `deleted_at` 非空的衣物一律排除（PRD §4.2 条件 5 + F-CLI-DELETE）。

**待确认：** 无。Q-CLI-07 已按 F-CLI-07 冻结（§C.5）；原“夹具缺 `deleted_at`”一项已按 F-CLI-DELETE 关闭。

### 2.3 待决问题清单（仍未确认，不写成断言）

| 编号 | 问题 | 影响用例 | 决定人 |
|---|---|---|---|
| Q-CORE-02 | `garments` 返回结构、异常命名；`confirmed` 属录入必填还是候选条件 | C-01～C-03 | 负责人 |
| Q-CORE-03 | `CandidateSets` 字段名；是否返回排除原因 | C-05～C-07 | 负责人 |
| ~~Q-CORE-04~~ | **已基本关闭（X-4 + §0.4）**：`style_preferences` = `string[]`；空数组合法、不判缺失。仅剩：`RequestValidation` 是否把空数组原样透传、`missing` 的字段名措辞 | C-08 | 已定（剩余细项待确认） |
| Q-CORE-05 | `LookValidation` 字段名（`invalid_ids` 等） | C-09 | 负责人 |
| ~~Q-CORE-06~~ | **已关闭（X-2）**：天气附加角色不进 W10 Core，改由 W12 编排层校验 | C-11（已移出） | 已定 |
| Q-CORE-07 | `LocationCheck` 结构；“地点属于用户”由入参列表保证还是函数校验 | C-12 | 负责人 |
| ~~Q-CORE-08~~ | **已关闭（X-5）**：时区固定 IANA 名称；未知时区按配置错误处理 | C-13 | 已定 |
| ~~Q-CORE-09~~ | **已关闭（F-6，2026-12-03）**：原含两项疑问——“`rejected_status` 覆盖范围（`draft` 撤销？）”与“`ConfirmDecision`/`RevokeDecision` 字段名/枚举字符串”。前者由 **F-5** 裁定（`draft` 撤销允许，不属 `rejected_status`），后者与 C-22 直接编辑相关部分由 **F-4** 移出（C-22 不再进 W10 Core，`rejected_status` 全文不再被任何用例使用）。**原编号不重排、不复用**，剩余独立细项转 Q-CORE-10 | C-14～C-21（C-22 已移出） | 已定 |
| Q-CORE-10 | **由 Q-CORE-09 降级而来，不阻塞任何 W10 用例**：①`ConfirmDecision`/`RevokeDecision` 的**字段名**与 `outcome` 枚举字符串的**具体字面量**尚未冻结（现测试按 §2.1.6 表中写法取值）；②`plan_revoke` 在 **`draft` 输入**下的返回契约细节（`outcome` 取值、`count_delta` 语义、是否产生 `garment_updates`/`restore_warnings`）——**业务行为已由 F-5 冻结（允许撤销），仅返回结构未定**；③`rejected_status` **不再被使用**，不得自行分配给 `revoked`、`draft` 或其他状态 | C-14～C-21（不影响其现有断言）；`draft` 撤销无 W10 用例 | 负责人 |
| **Q-CPW-1** | **金额精度**（Decimal 位数） | C-23、C-25 | 负责人 |
| **Q-CPW-2** | **展示舍入规则**（四舍五入/银行家舍入/截断） | C-23 | 负责人 |
| **Q-CPW-3** | **币种处理**：结果是否携带/回显币种、是否规定默认币种、跨币种合并统计口径（PRD.md:224 仅规定禁止直接相除/混合；PRD.md:547 仅把 `currency` 列为价格字段；**PRD 未规定默认币种**） | C-23、C-25 | 负责人 |
| ~~Q-CPW-4~~ | **已关闭（X-3）**：V1 只算单件，多件聚合移出 V1 | — | 已定 |
| **Q-CPW-5** | 退款/折扣口径（PRD.md:227 仍标 `[待用户确认]`） | C-25 | 负责人 |
| Q-CLI-ID | 授权边界已按 AUTH-1～AUTH-7（§0.5）冻结。仍待定（**不含生产认证方案**）：**① 本地单用户身份载体**（环境变量/本地配置文件）；**② `ActorContext` 精确字段与构造入口**（如何从本地提交者上下文产生，禁止直接由 `--user-id` 提升）；③ 是否支持多用户切换 | CLI-03、CLI-07 | 负责人 |
| Q-CLI-02 | stdout 格式、退出码语义 | CLI-01/02/05/06 | 负责人 |
| Q-CLI-03 | `garment check`/`outfit validate` 输入文件格式（JSON?）、错误措辞 | CLI-01/02/05/06 | 负责人 |
| ~~Q-CLI-06~~ | **已冻结（2026-12-04，负责人方案 A）**：`outfit validate` 的候选集由本地夹具提供，命令为 `outfit validate <path> --fixture <file> --fixture-user <id>`。原问题“候选集从何处取得”关闭。**编号不重排、不复用**；实现细节见 §2.2.3 与附录 C.4 | CLI-05/06 | 已定 |
| ~~Q-CLI-07~~ | **已冻结（2026-12-04，负责人方案 A / F-CLI-07）**：原问题“冻结命令无 `--location`，夹具多地点时按哪个取候选”。决定：**夹具中每个用户带 `current_location_id`**，`--fixture-user` 选定用户后据此确定当前地点；**不增加** `--location`；**不跨地点合并**。原问题描述保留于下方历史行 | CLI-05/06 | 已定 |
| ~~Q-CLI-07（历史原文）~~ | ~~**由 Q-CLI-06 冻结后暴露的新问题**：冻结命令无 `--location`，而 PRD §4.2 条件 3 要求候选限定在“用户本次选择的一个地点”。夹具含多地点时按哪个地点取候选？可选：①夹具内推导默认地点；②跨全部地点（**与 PRD 冲突**）；③补 `--location`（**与 Q-CLI-06 冲突**）。三者均需负责人裁决~~ **→ 已按 F-CLI-07 选①（夹具内 `current_location_id`），见 §C.5** | CLI-05/06 | 已定 |
| Q-CLI-05 | `init-db`/`wear confirm` 依赖真实 PostgreSQL，**均属 W11 DB 集成**（X-6）；具体表结构待 R-04 解决 | CLI-07/08 | 负责人 |

> **编号空缺说明：** `Q-CORE-01`、`Q-CLI-01`、`Q-CLI-04` 在阶段一之后已不再使用（对应问题已被后续决定吸收或在 §2.1/§2.2 直接定稿）。为不破坏既有引用与历史 diff，**编号不重排、不复用**；空缺即表示“已退役”。当前有效编号：Q-CORE-02～05、07、10、Q-CPW-1～5、Q-CLI-ID、Q-CLI-02/03/05。（Q-CORE-06、08 已关闭；**Q-CORE-09 于 F-6 关闭，编号不复用**，剩余细项以 **Q-CORE-10** 登记。**Q-CLI-06 于 2026-12-04 关闭（§C.4）；Q-CLI-07 于 2026-12-04 关闭（§C.5）**，编号均不复用。）

**Q-CPW 阻塞分析（本轮核对，不新增编号）**

| 编号 | 问题 | 用例 | 是否阻塞 W10 Red |
|---|---|---|---|
| Q-CPW-1 | 金额精度（Decimal 位数） | C-23、C-25 | **不阻塞 C-23**（`Decimal("100")` 数值相等）；阻塞 C-25 |
| Q-CPW-2 | 展示舍入规则 | C-23 | **不阻塞**（C-23 不做字符串/展示断言，只比数值） |
| Q-CPW-3 | 币种处理：结果是否带币种、有无默认币种、跨币种合并统计 | C-23、C-25 | **不阻塞 C-23 的数值断言**（C-23 不校验 `currency`）；阻塞 C-25；跨币种**在单件路径上无可测输入** |
| Q-CPW-5 | 退款/折扣口径 | C-25 | 阻塞 C-25 |

> **跨币种为何不写断言：** PRD.md:224 的“不同币种不得直接相除或混合统计”针对**合并统计**；单件 CPW 只有一个价格与一个次数，不存在跨币种相除的可能。因此该条在 W10 Core **没有可构造的输入**，属 V1 之外（X-3）与展示层。**另：PRD 未规定默认币种**（PRD.md:547 只把 `currency` 列为 `ClothingPrice` 字段），CNY 仅见于 EVT-12 夹具（PRD.md:579），故 C-23 **不断言结果币种**。测试**不得**为此虚构输入或新增编号。

---

## 3. 本周 core / CLI 用例与样本

### 3.1 固定样本夹具（纯内存，无真实用户）

沿用 PRD §11 语义子集（用户 U-A，地点 `wardrobe-main`）：

| item_id | user | location | category | status | confirmed | deleted |
|---|---|---|---|---|---|---|
| A-TOP-01 | U-A | wardrobe-main | top | available | true | null |
| A-BOT-01 | U-A | wardrobe-main | bottom | available | true | null |
| A-SHOE-01 | U-A | wardrobe-main | shoes | available | true | null |
| A-OUT-01 | U-A | wardrobe-main | outerwear | available | true | null |
| A-WASH-01 | U-A | wardrobe-main | outerwear | needs_wash | true | null |
| A-DRESS-01 | U-A | wardrobe-main | dress | available | true | null |
| A-OTHER-LOC-01 | U-A | travel-box | top | available | true | null |
| B-TOP-01 | U-B | wardrobe-main | top | available | true | null |
| A-UNKNOWN-01 | U-A | wardrobe-main | shoes | unknown | true | null |
| A-DEL-01 | U-A | wardrobe-main | top | available | true | 2026-11-30 |
| A-UNCONF-01 | U-A | wardrobe-main | bottom | available | false | null |

天气 W1（PRD §11）：最低 8℃、最高 13℃、小雨、降水 60%。

### 3.2 Core 用例（W10；≥5 条有意义用例）

> 状态：`待实现` = 规则明确，W10 写测试；`待确认` = 依赖 §2.3/§3.4 未决项，**先不写断言**。所有 C 用例只调用 `app.core`，不 mock Core 本身。

| 用例 ID | 需求/契约来源 | 前置 | 输入与操作 | 精确期望 | 独立依据 | 测试路径::名称 | 类别 | W10 Core / W11 DB | 状态 | 还未验证 |
|---|---|---|---|---|---|---|---|---|---|---|
| **C-01** | M-03；PRD §6.1 `WardrobeItem`；D4 | 空 | `validate_garment({"name":"白衬衫","status":"available","confirmed":true})`（缺 category、wardrobe_location_id） | `ok=False`；`missing == {category, wardrobe_location_id}`；不抛异常；**photo 不出现** | PRD §6.1 必填列逐项（§3.4-①）；D4 | `tests/test_core_garments.py::test_missing_required_fields` | 错误 | Core W10 | 待实现 | `confirmed` 是否录入必填 |
| **C-02** | M-03；PRD §6.1 `WardrobeItem`/§4.4 | 完整必需字段 | 补 category、wardrobe_location_id，缺 color/style_tags/warmth_level | `ok=True`；`supplement_flags == {color, style_tags, warmth_level}` | PRD §6.1 可空列 + §4.4 | `test_optional_fields_marked` | 正常 | Core W10 | 待实现 | `deleted_at` 是否算 |
| **C-03** | M-03；PRD §4.2 | 样本 3.1 | 逐件 `is_candidate_eligible(user_id="U-A", location_id="wardrobe-main")` | `True` 仅 A-TOP-01/A-BOT-01/A-SHOE-01/A-OUT-01/A-DRESS-01 | PRD §4.2 五条件 | `test_eligibility_each_condition` | 边界 | Core W10 | 待实现 | 最低字段门槛是否并入 |
| **C-04** | M-03；PRD §4.2；M-03 | 样本 3.1 | `split_candidates(all, user_id="U-A", location_id="wardrobe-main").normal` | 不含 `A-OTHER-LOC-01` | PRD §4.2 条件 3 | `test_location_filter` | 边界 | Core W10 | 待实现 | 多地点同 ID |
| **C-05** | M-03；PRD §4.1；T03 | 样本 3.1 | `split_candidates(...)` | `normal` 不含 A-WASH-01；`needs_wash` 恰含 A-WASH-01；二者不相交 | PRD §4.1 待洗单列 | `test_needs_wash_separated` | 正常 | Core W10 | 待实现 | 返回结构 Q-CORE-03 |
| **C-06** | M-03；PRD §4.2.1；T06/T07 | 样本 3.1 | `split_candidates(all, user_id="U-A", location_id="wardrobe-main")` | 不含 `B-TOP-01` | PRD §4.2 条件 1 | `test_user_isolation` | 边界 | Core W10 | 待实现 | **Core 不做认证**（§0.5 AUTH-1）；真实越权拦截在 W11/W13 |
| **C-07** | M-03；PRD §6.1 `WardrobeItem` | available/confirmed/同地点但缺 `name` 的件 | `split_candidates(...)` | 该件被排除出 `normal` | PRD §6.1 必填 + Issue candidates 项 | `test_min_fields_gate` | 错误 | Core W10 | 待实现 | 缺多个字段的合并 |
| **C-08** | M-01；PRD §3.2；D6 | 空 | 依次**移除** date/city/activity/style_preferences/wardrobe_location_id；`activity=""`；另设 `style_preferences=[]` | 移除字段时返回 `RequestValidation(ok=False)` 且 `missing` 精确含该字段；`activity=""` 视为缺失；**`style_preferences=[]` 判 `ok=True` 且不含该字段**（PRD 无非空要求）；**不抛异常** | PRD §3.2（仅 city/activity 另有“非空”约束）；D6；X-4；§0.4 订正 | `tests/test_core_requests.py::test_missing_required_request_fields` + `::test_empty_preferences_allowed` | 错误 + 正常 | Core W10 | 待实现 | 偏好数组内空白串处理 |
| **C-09** | M-04/M-05；PRD §4.3；T06/T18 | 候选 `{A-TOP-01,A-BOT-01,A-SHOE-01}` | `validate_item_ids(["A-TOP-01","A-BOT-01","B-TOP-01"], candidate_ids=…)` | 返回 `LookValidation`：`ok is False`；`invalid_ids == {"B-TOP-01"}`；**整份拒绝，不返回部分有效结果**；**不抛异常** | PRD §4.3 | `tests/test_core_outfits.py::test_out_of_set_rejects_whole_look` | 错误 | Core W10 | 待实现 | 重复/失效 ID 合并到 `invalid_ids` |
| **C-10** | M-04；PRD §5.1/§5.3；T08 | 样本 3.1 | `build_completeness` 4 组 | top/bottom/shoes=complete；top/bottom=incomplete,{shoes}；dress/shoes=complete；top/bottom/shoes/accessory=complete | PRD §5.1 结构枚举（§3.4-③） | `test_complete_and_incomplete` | 正常+边界 | Core W10 | 待实现 | 天气附加角色（见 C-11） |
| **C-11** | M-04；PRD §5.2 | 天气 W1（min≤15） | W12 编排层：完整 Look + W1 → 附加角色校验 | `incomplete`/`missing_roles` 含 `outerwear` | PRD §5.2 外套规则 | `tests/test_ai_weather_roles.py::test_cold_weather_requires_outerwear` | 边界 | **移出 W10 Core → W12 编排层**（X-2） | 不属 W10；留待 W12 | 防雨 ≥40%、null 字段 |
| **C-12** | M-03；PRD §2.3/§4.2.3；D7 | 用户地点 `{wardrobe-main, travel-box}` | `validate_location_selection("travel-box", user_locations=…)`；未知 ID；他人地点 | 前者 ok；未知/他人 → 不 ok 且 reason 非空 | PRD §2.3 选已有地点；§4.2.3；D7 | `tests/test_core_locations.py::test_location_selection` | 边界 | Core W10 | 待实现 | 是否多用户 |
| **C-13** | M-08；PRD §6.1/§16.4；D1 | — | `effective_local_date(datetime(2026,12,3,23,30,tzinfo=UTC), "Asia/Tokyo")` | 返回 `2026-12-04`；未知 IANA 名 → 配置错误异常（非业务拒绝） | D1 城市时区；AGENTS.md Week09；PRD §16.4 | `tests/test_core_wear_events.py::test_local_date_by_city_timezone` | 正常 | Core W10 | 待实现 | 夏令时边界 |
| **C-14** | M-08；PRD §6.2/§6.4；EVT-02/06 | 当日 0 条 confirmed；A-TOP-01 `available`, v5 | `plan_confirm(E1, same_date_events=[], garment_states=…)`，E1 衣物 `[A-TOP-01,A-TOP-01]` | `outcome="confirmed"`；A-TOP-01 置 `needs_wash`；记录 before=available/v5、after=v6；该衣物 count_delta=1（去重） | PRD §6.2/§6.4；EVT-02/06 | `test_confirm_sets_needs_wash_and_dedup` | 正常 | Core W10 | 待实现 | 事务原子（W11） |
| **C-15** | M-08；PRD §6.3；EVT-02 | E1 已 confirmed | 再次 `plan_confirm(E1, …)` | `outcome="already_confirmed"`；`count_delta` 空 | PRD §6.3 幂等 | `test_repeat_confirm_idempotent` | 边界 | Core W10 | 待实现 | 并发重复（W11） |
| **C-16** | M-08；PRD §6.2；EVT-03；D2 | 同日已 3 条 confirmed | `plan_confirm(E4, same_date_events=3条, …)` | `outcome="rejected_daily_limit"`；无状态变化 | PRD §6.2；D2 | `test_daily_cap_rejects_fourth` | 边界 | Core W10 | 待实现 | 并发（W11） |
| **C-17** | M-08；PRD §6.2；EVT-05；D2 | 同日 3 条，撤销 1 条后 | 撤销 → 再 `plan_confirm(E4, same_date_events=2条)` | 撤销后 `confirmed=2`；E4 可 `confirmed`（名额释放） | PRD §6.2；D2 | `test_revoke_releases_slot` | 正常 | Core W10 | 待实现 | 并发（W11） |
| **C-18** | M-08；PRD §6.4；EVT-09 | A-TOP-01 现 v6、`needs_wash`；事件记录 after=v6 | `plan_revoke(E1, garment_states=…)` | 恢复 `available`；`restore_warnings` 空 | PRD §6.4 条件恢复 | `test_revoke_restores_when_version_unchanged` | 正常 | Core W10 | 待实现 | 多件混合 |
| **C-19** | M-08；PRD §6.4；EVT-10 | A-TOP-01 现 v7（用户改过） | `plan_revoke(E1, …)` | 保留用户状态；`restore_warnings` 含该件 | PRD §6.4 不覆盖用户修改 | `test_revoke_keeps_user_modified_state` | 边界 | Core W10 | 待实现 | 状态非 needs_wash 分支 |
| **C-20** | M-08；PRD §6.3；EVT-11 | E1 已 revoked | 再次 `plan_revoke(E1)` | `outcome="already_revoked"`；`count_delta` 空 | PRD §6.3 幂等 | `test_repeat_revoke_idempotent` | 边界 | Core W10 | 待实现 | 并发（W11） |
| **C-21** | M-09；PRD §6.2；EVT-06/07 | E1 `[A-TOP-01,A-TOP-01]`、E2 `[A-TOP-01]` | `count_wear_events([E1], item_id="A-TOP-01")`；`[E1,E2]` | 前者 1；后者 2 | PRD §6.2 去重与同日至多事件分别计数 | `test_count_dedup_within_and_across` | 边界 | Core W10 | 待实现 | 跨日 |
| ~~**C-22**~~ | ~~M-08；PRD §6.3；EVT-08~~ | ~~E1 confirmed~~ | ~~`plan_confirm`/编辑入口尝试改已确认事件~~ | ~~返回 `ConfirmDecision`：`outcome == "rejected_status"`；`garment_updates` 为空；**不抛异常**~~ | ~~PRD §6.3~~ | ~~`test_confirmed_event_not_directly_editable`~~ | ~~错误~~ | **已移出 W10 Core（F-4，§0.8）** | **不编写** | EVT-08 产品约束仍有效；测试责任转 W11 Service / W13 API（§5.5） |
| **C-23** | M-10；PRD §6.5；EVT-12 | 已核对价 300、3 次（EVT-12 夹具原文币种为 CNY，**仅作输入，不作产品默认币种**） | `actual_cpw(Price(300,"CNY",True), 3)` | **仅** `value == Decimal("100")`（按数值相等判断，不比对字符串/小数位、**不校验 `currency`**） | PRD §6.5 公式（PRD.md:221）+ EVT-12 手算（PRD.md:579） | `tests/test_core_wear_stats.py::test_cpw_normal` | 正常 | Core W10 | 待实现 | 仅覆盖**数值计算**；小数位/舍入/展示格式属 Q-CPW-1/2，**结果币种**属 Q-CPW-3，均**不得断言** |
| **C-24** | M-10；PRD §6.5；EVT-13 | ①价未知（`None`）；②价存在但**未核对**；③次数=0 | `actual_cpw(None,3)`；`actual_cpw(Price(300,"CNY",False),3)`；`actual_cpw(Price(300,"CNY",True),0)` | 三种输入均 `value is None` 且 `reason` 非空；均不抛异常（**尤其 ③ 不得 `ZeroDivisionError`**） | PRD §6.5；EVT-13（§3.4-②） | `tests/test_core_wear_stats.py::test_cpw_unavailable` | 错误 | Core W10 | 待实现 | **“是否可计算”的业务判断**；`reason` 措辞（Q-CORE 未列，按实现定） |
| **C-25** | M-10；PRD §6.5；NFR-7 | **单件**衣物：需舍入价 / 不同币种标注 / 退款折扣价 | 待定输入 | **待确认**：不写断言 | PRD §6.5（精度/舍入/币种/折扣口径待确认） | 待定 | 边界 | Core W10（延后） | **待确认 Q-CPW-1/2/3/5** | 多件聚合**不属 V1**（见 §5.5） |

> **CPW 三件事的分工（依据 PRD §6.5，本轮核对确认）：** PRD.md:221 给出公式，PRD.md:223 给出“价格未核对或次数为 0 → 暂不可计算”，PRD.md:227 明确“金额精度、退款/折扣口径和展示舍入为 `[待用户确认]`”。据此拆成三处，**不新增编号**：
>
> | 子问题 | 用例 | 能否进 W10 Red | 依据 |
> |---|---|---|---|
> | ① 是否可计算（业务判断） | **C-24** | **能** | PRD.md:223 直接规定 |
> | ② 数值计算（300 ÷ 3 = 100） | **C-23** | **能** | PRD.md:221 公式 + EVT-12（PRD.md:579） |
> | ③ 精度、舍入、**结果币种**、退款折扣 | **C-25** | **不能** | PRD.md:227 明示待用户确认；币种见 Q-CPW-3 |
>
> **C-23 的边界：** 断言**只写** `value == Decimal("100")`。`Decimal("100") == Decimal("100.00")` 在数值比较下相等，因此该断言**不会**顺带决定小数位或舍入方式——精度仍留给 Q-CPW-1/2。**不得**改为字符串比较或 `repr` 比较，那等于擅自规定展示格式。
>
> **C-23 不校验币种（本轮核查结论）：** PRD 没有任何“默认币种为 CNY”的规定。`currency` 仅是 `ClothingPrice` 的字段（PRD.md:547）；§6.5 只写“不同币种不得直接相除或混合统计”（PRD.md:224），要求的是**不得混算**，不是“输出 CNY”。EVT-12 的“CNY”是**夹具输入与其验收文案**（PRD.md:579），**夹具使用 CNY ≠ 产品必须使用 CNY**。因此**删除**原来的 `currency == "CNY"` 断言；若实现恰好回显 CNY，那是实现选择，不是本次可断言的产品规则。结果是否携带/回显币种、是否存在默认币种，仍列 **Q-CPW-3 待确认**。
>
> **C-24 与本轮新增：** 除“价未知（`None`）”与“次数 0”，补充“**价格存在但未核对**（`Price(300,"CNY",False)`）”，因为 PRD.md:223 写的是“价格**未核对**或次数为 0”，未核对价同样不得参与计算。此处 CNY 只是沿用 EVT-12 夹具的输入形态，**不构成默认币种结论**。
>
> **跨币种（Q-CPW-3）：** PRD §6.5 禁止“不同币种直接相除或混合统计”（PRD.md:224）。单件 CPW 的输入只有**一个**价格和一个次数，不存在跨币种相除的路径，因此该禁令在本层**无可执行断言**；它属于多件/聚合统计（V1 之外，X-3）与展示层。PRD **未规定默认币种**，也未规定结果必须回显币种，故 C-23 不断言 `currency`；C-25 只登记币种处理为未决点。

> **C-25 范围说明（X-3）：** 本用例只覆盖**单件衣物 CPW**。整套/多件聚合、多件价格合成已移出 V1 测试范围，规划保留在 §5.5。

> 说明：旧 C-11（三套上限）按 D5 删除；旧 C-23（恢复地点）按 D7 改写为 C-12；旧 C-08（Activity 实体）按 D6 改写为请求校验。
> **C-22 按 F-4（§0.8，2026-12-03）移出 W10 Core 测试范围**：表中该行保留删除线以维持编号与历史引用稳定，**不重排编号、不复用 C-22**。其产品约束（EVT-08）仍有效，测试责任转 W11 Service / W13 API（§5.5）。**C-15 不受影响**，仍为 `already_confirmed` 幂等。
> **`draft` 撤销（F-5，§0.8）**：业务上允许，但 **W10 无对应用例**——返回结构未冻结（Q-CORE-10），不写断言。

### 3.3 CLI 用例（W10：≥1 正常 + ≥1 错误；W11：DB 集成）

| 用例 ID | 需求/契约来源 | 前置 | 输入与操作 | 精确期望 | 独立依据 | 测试路径::名称 | 类别 | 层/周次 | 状态 | 还未验证 |
|---|---|---|---|---|---|---|---|---|---|---|
| **CLI-01** | Issue `garment check`；PRD §6.1 `WardrobeItem`；Q-CLI-03 | `tmp_path` 写合法衣物 JSON | `python -m app garment check good.json` | 退出码 0；stdout 含成功标识；stderr 空 | PRD §6.1 必填集 | `tests/test_cli.py::test_garment_check_ok` | 正常 | **Core CLI W10** | 待实现 | 文案（Q-CLI-02） |
| **CLI-02** | Issue `garment check`；PRD §6.1 `WardrobeItem` | `tmp_path` 写缺 `category` 的 JSON | `python -m app garment check bad.json` | 非 0；stderr 指出缺 `category`；无 Traceback；stdout 空 | PRD §6.1；C-01 同规则 | `test_garment_check_missing_field` | 错误 | **Core CLI W10** | 待实现 | 退出码语义 |
| **CLI-03** | Issue `candidate list`；PRD §4.2；Q-CLI-ID | 本地夹具文件（`tmp_path`），含 U-A/U-B 与两地点；**不连共享 DB** | `python -m app candidate list --location wardrobe-main --fixture <file> --fixture-user U-A` | 仅主衣橱 available；不含跨地点（A-OTHER-LOC-01）/跨用户（B-TOP-01）；待洗单列含 A-WASH-01 | PRD §4.2；C-04/05/06；§2.2.1 层② | `test_candidate_list_filters` | 正常 | **Core CLI W10** | 待实现 | 参数名（Q-CLI-03） |
| **CLI-04** | Issue `candidate list`；PRD §2.3 | 不存在的地点 | `python -m app candidate list --location nope` | 非 0；stderr 明确地点无效；无 Traceback | PRD §2.3 选已有地点；C-12 | `test_candidate_list_bad_location` | 错误 | **Core CLI W10** | 待实现 | 退出码语义 |
| **CLI-05** | Issue `outfit validate`；PRD §4.3；**Q-CLI-06 / Q-CLI-07（§2.2.3）** | `tmp_path` 写独立夹具：`users` 含 U-A 且 `current_location_id=wardrobe-main`；`items` 含 U-A 主衣橱三件合法衣物 + U-B 的 `B-TOP-01` 作越界对照；Look 含候选集外 ID | `python -m app outfit validate look.json --fixture <file> --fixture-user U-A`（**无 `--location`**） | 非 0；stderr 指明越界 ID `B-TOP-01`；无 Traceback；不得出现 `unrecognized arguments` | PRD §4.3；C-09；§2.2.3 候选独立生成规则 | `test_outfit_validate_rejects_out_of_set` | 错误 | **Core CLI W10** | 待实现 | 输出结构 |
| **CLI-06** | Issue `outfit validate`；PRD §5.1；**Q-CLI-06 / Q-CLI-07（§2.2.3）** | **同一**夹具构造机制（`_candidate_fixture()`）；Look 全部取自 U-A 当前地点 `wardrobe-main` 的合法候选 | `python -m app outfit validate good.json --fixture <file> --fixture-user U-A`（**无 `--location`**） | 退出码 0；输出含 complete | PRD §5.1；C-10；§2.2.3 候选独立生成规则 | `test_outfit_validate_complete` | 正常 | **Core CLI W10** | 待实现 | incomplete 文案 |
| **CLI-09** | Issue `candidate list`；**F-CLI-08（§C.5，2026-12-04 补充）**；PRD §4.2 条件 3 | 夹具中 U-A 的 `current_location_id=travel-box`；两个地点各放**不重叠**的衣物（`MAIN-*` 在 `wardrobe-main`、`TRAVEL-*` 在 `travel-box`），其余条件（available/confirmed/未删除/同用户）完全一致 | `python -m app candidate list --fixture <file> --fixture-user U-A`（**不传 `--location`**） | 退出码 0；stdout 含 `TRAVEL-TOP-01`/`TRAVEL-BOT-01`/`TRAVEL-SHOE-01`；**不含** `MAIN-TOP-01`/`MAIN-BOT-01`/`MAIN-SHOE-01`；不得出现 `unrecognized arguments` | **F-CLI-08**（`candidate list` 省略 `--location` 时由 `current_location_id` 决定候选地点、不跨地点合并）+ PRD §4.2 条件 3 | `tests/test_cli.py::test_candidate_list_uses_current_location` | 正常 | **Core CLI W10** | 待实现 | 输出格式（Q-CLI-02） |
| **CLI-07** | Issue `wear confirm`；PRD §6/§18；D8；§0.5 AUTH-3～AUTH-7；§0.6 | 已起 PostgreSQL；E1 属 `ActorContext.user_id`；另备 E2 属他人 | ① `wear confirm --event E1`；② `wear confirm --event E2`（E2 属他人）；③ `wear confirm --user-id U-B --event E1`（**CLI 不支持该参数**） | ① 退出码 0，E1 变 confirmed；② 非 0，stderr 报归属拒绝；**E2 的 status、相关 Garment 的 status/state_version、穿着次数与 CPW 全部不变**（重查 DB 断言，AUTH-5/AUTH-7）；③ **非 0**（参数解析失败，同 argparse `unrecognized arguments` 语义 2）；stderr 明确提示 `--user-id` **不受支持**；**不执行 wear confirm**；**E1 的 status、相关 Garment 的 status/state_version、穿着次数与 CPW 全部不变**（重查 DB 断言）。**不得静默忽略未知参数** | PRD §18 服务端检查用户归属；D8；AUTH-4（`--user-id` 不得成为身份来源）、AUTH-5（所有权）、AUTH-7（零副作用）；argparse 对未知参数的既有行为（`test-output.txt` 第 6–8 项） | `tests/test_db_wear_confirm.py::test_confirm_cli` / `::test_confirm_cli_rejects_foreign_event` / `::test_confirm_cli_rejects_user_id_param` | 正常 + 越权拒绝 | **DB 集成 W11** | 待实现（依赖 DB） | `ActorContext` 构造入口（Q-CLI-ID） |
| **CLI-08** | Issue `init-db`；PRD §7；Q-CLI-05 | 已起 PostgreSQL | `python -m app init-db` | 建表成功；重跑幂等 | PRD §7 + Event 表；ADR-0001 | `test_init_db_cli` | 正常 | **DB 集成 W11** | 待实现（依赖 DB） | 表清单（R-04） |

> **CLI-07 的授权测试口径（AUTH-6）：** 第二分支（归属不匹配）由 pytest **显式注入**测试 `ActorContext`（`source="test_injected"`）驱动；注入只用于“指定当前操作者是谁”，**不得**用于绕过 `event.user_id == actor.user_id` 这条被验证的检查本身。
>
> **第三分支不是授权测试**，而是**参数契约测试**：它验证 `--user-id` 根本不被接受（AUTH-4）。因此该分支**不需要** `ActorContext` 注入，也**不得**降级为“接受参数但忽略”——接受即等同于把命令行当身份来源，与 AUTH-4 冲突。

> **CLI-05 / CLI-06 的候选来源与身份口径（Q-CLI-06 / Q-CLI-07，§2.2.3）：** 两条用例**必须**用 `--fixture` + `--fixture-user` 提供候选数据，且**共用同一夹具构造机制**，保证“拒绝越界”与“接受合法”是在同一候选集来源下对称验证。候选集须由 `core.candidates.split_candidates` 独立生成，**不得**由 Look 反推。当前地点由夹具中该用户的 `current_location_id` 决定，**不使用** `--location` 参数，**不得**跨地点合并候选。`--fixture-user U-A` **只是选择夹具中的用户上下文**，不代表生产认证或授权，测试**不得**据此声称越权防护（真实授权在 W11/W13）。
>
> `location current` 按 D7 **不纳入 V1**，不写用例；Issue 需修订（R-02）。

### 3.4 至少两条详细独立依据（期望不由被测函数生成）

**① C-01 —— 衣物最低字段（独立依据：PRD §6.1 `WardrobeItem` 字段表）**
逐列读 PRD.md:233–249：必填“是”为 `item_id, user_id, wardrobe_location_id, name, category, status, confirmed, created_at, updated_at`；必填“否”为 `color, style_tags, warmth_level, deleted_at`。用户可从表单提供的子集中，扣除系统生成项（`item_id/created_at/updated_at`），得 `name, category, wardrobe_location_id, status, confirmed`。`photo` 不在表中，且 D4 明确非必填。C-01 缺 `category/wardrobe_location_id`，故期望 `missing={category, wardrobe_location_id}`。**由表格逐项对照得出，未调用 `validate_garment`。**

**② C-23 —— CPW 正常值（独立依据：PRD §6.5 公式 + EVT-12 夹具）**
PRD.md:221 定义 `实际 CPW = 已核对价格 / 有效 confirmed Event 次数`；PRD.md:579 EVT-12 夹具“300 CNY / 3 次 → 100 CNY/次”。手算 `300 ÷ 3 = 100`。EVT-13（PRD.md:580）给出反例：价未知或次数 0 → “暂不可计算”，据此得 C-24 期望（不除零）。**期望来自公式手算与 PRD 夹具，不是运行 `actual_cpw` 的输出。** 夹具的 CNY 只用于构造输入，**不写入期望**——PRD 未规定默认币种（PRD.md:547 仅把 `currency` 列为价格字段），故 C-23 只断言 `value == Decimal("100")`，币种留 Q-CPW-3。

**③ C-10 —— 完整/不完整 Look（独立依据：PRD §5.1 结构枚举）**
PRD.md:150–155：方案 A=上装+下装+鞋；方案 B=连衣裙+鞋；配饰可选。人工穷举：`{top,bottom,shoes}` 完整；`{top,bottom}` 缺鞋；`{dress,shoes}` 完整；`{top,bottom,shoes,accessory}` 完整。**未用 `build_completeness` 生成期望。** 天气附加角色（§5.2）不在本用例内，已移出 W10（X-2）。

**④ C-09 —— 越界 ID 整份拒绝（独立依据：PRD §4.3 + AGENTS.md Week09 Result 约定）**
PRD.md §4.3 规定 Look 中每个衣物 ID 必须属于本次候选集，越界即整份无效；AGENTS.md Week09 规定业务拒绝用 Validation Result 表达。故期望为 `LookValidation(ok=False, invalid_ids={"B-TOP-01"})`，且**不抛异常**、不返回部分结果。此期望由两条规则直接推出，未调用 `validate_item_ids`。

**⑤ C-08 —— 空 `style_preferences` 合法（独立依据：PRD 非空约束的逐字段比对）**
PRD §3.2 的输入表只把 `style_preferences` 标为“必填 = 是”，说明栏写“本次请求偏好；仅用于本次请求，不自动形成长期记忆”，**没有任何非空要求**；§6.2 的 `OutfitRequest` 表同样只写“必填 = 是”。作为对照，PRD 在别处**明确**写了非空约束：`get_weather_forecast` 的 `city` 为“非空城市名称”（PRD.md:311）、`save_outfit_plan` 的 `activity` 为“非空”（PRD.md:348）。同一份 PRD 对两个字段显式写“非空”、对 `style_preferences` 不写，据此判定：**“字段缺失/为 null”是缺失，“字段存在但为 `[]`”是合法的“无特殊偏好”**。期望由逐字段比对得出，未调用 `validate_request`。

### 3.5 本周明确不覆盖 / 尚未验证

- 不写测试代码、不执行新业务测试。
- **不把 DB 事务伪装成 Core 单测**：EVT-04 并发、EVT-14 回滚、唯一约束、锁 → W11 DB 集成。
- 不做 AI/模型、API/页面/权限/部署测试 → W12–W15。
- 不用 mock 替代被测 Core/CLI；CLI 输入文件用 `tmp_path` 隔离。
- CPW 精度/舍入/币种/折扣口径未定前不写断言（C-23 仅写数值断言，不校验币种）；多件聚合不属 V1（X-3）。

---

## 4. 人的审定记录

> 本节区分两类内容：**客观可核实项**由代理按实际只读命令/实际 diff 填写，并注明证据来源；**需负责人决定、认可或签字的主观审定项**一律保留「待本人审定」，代理不代填、不冒充签字。以下代理填写的内容不改变任何业务规则、测试期望或冻结决定。

**原记录（保留）**

- 代理草稿提交号：**待记录**（本批测试与文档在工作区整理，提交后回填）
- 采纳 / 不采纳的审查意见及理由：**待本人审定**
- 代理按意见修改了什么，相关 diff：**待本人审定**（首轮已记录 P-1～P-4，见 `test_review_1.md`）
- 首轮 / 终轮审查文件及被审提交号：首轮 `weeks/week09/test_review_1.md`（被审代码=HEAD `85e3c47`，工作区文档未提交，已在报告内注明）；终轮 `weeks/week09/test_review_final.md`
- 测试基线提交号：**待本人审定**（本次实际复跑样本见 §5.1 与 `test-output.txt`；基线须由本人认可后填写）
- 本次新增或修订的 brief / design 条目：**待本人审定**（D1–D8/F-*/AUTH-* 目前只在本文档，是否同步 design.md 见首轮 P-1）

### 4.1 审查意见处理记录（2026-12-05）

来源：`weeks/week09/test_review_1.md`（首轮）与 `weeks/week09/test_review_final.md`（终轮）。**采纳与否属负责人审定**；本节只记录有实际证据的处理结果与对应位置，不代负责人表态。

| 意见 | 内容 | 客观处理状态 | 对应文件与章节 | 是否已采纳 |
|---|---|---|---|---|
| P-1 | design.md 未记录 Core 模块职责/接口签名 | 2026-12-05 已按 test-plan 冻结决定补入**精简摘要**（不含测试断言与未决项） | `project/docs/design.md`：§2.1、§3.5、§4.1、§4.2（本轮 diff） | 由本人确认 |
| P-2 | §4「人的审定记录」为空 | 客观项已按证据填写（本小节与 4.2–4.4）；主观审定项保留「待本人审定」 | 本文 §4 及其 4.1–4.4 | 由本人确认 |
| P-3 | §2 引用不存在的 `§0.9` | 已订正为指向 §0.7 / §0.8 / §C.5，并加订正说明 | 本文 §2 末段（:224）；`grep '§0.9'` 现仅命中订正说明本身 | 由本人确认 |
| P-4 | 缺测试基线提交号与复跑记录 | 复跑记录已补入 §5.1（2026-12-05）；基线提交号已按**只读 Git 核实**填入 4.2 | 本文 §5.1、§5.2、§4.2 | 由本人确认 |

**未采纳的意见：** 无记录。首轮与终轮两份报告除 P-1～P-4 外未提出其他待处理意见；终轮结论为「9 通过 / 3 待确认 / 0 不通过」，其中 3 项待确认均属本人审定事项。**若负责人决定不采纳 P-1（即不把 Core 摘要写入 design.md），须由本人决定回退并在此登记**，代理不预设该结论，也不据此改动任何测试。

### 4.2 测试基线提交号（2026-12-05 只读 Git 核实）

| 用途 | 提交号 | 核实方式与结果 |
|---|---|---|
| 测试基线 | `7b660ef` — `test(week09): add W10 core and CLI tests with frozen contracts` | `git ls-tree -r 7b660ef -- project/backend/tests` 列出全部 9 个测试文件（7 个 Core 文件 + `test_cli.py` + `test_smoke.py`）；`git diff --stat 7b660ef HEAD -- project/backend/tests` **为空**，即该提交之后测试文件未再变化 |
| 配套代码基线 | `58c20e1` — `feat(backend): scaffold W10 core modules and read-only CLI` | `git show 58c20e1 --stat` 显示新增 `src/app/cli.py` 与 `src/app/core/` 下 7 个模块骨架（业务函数均为 `NotImplementedError`），即 Core 骨架与 CLI 接口 |
| 父子关系与分支 | `7b660ef` 的父提交为 `154da5d`；`58c20e1` 的父提交为 `7b660ef` | 线性顺序为 `154da5d → 7b660ef（测试）→ 58c20e1（骨架）`；`git branch --contains 7b660ef` 与 `git branch --contains 58c20e1` 均返回 `week09-tests` |

> 以上为**客观核实结果**。是否正式采用这两个提交作为基线，仍由负责人审定（见 4.4）；上表不因本记录而改变任何测试或冻结决定。

### 4.3 本次 brief / design 修改记录（2026-12-05）

依据：本轮 `project/docs/design.md` 的实际 diff。

| Design 章节 | 同步的冻结决定 | 修改原因 | 是否改变产品需求 | 是否改变测试断言 |
|---|---|---|---|---|
| 文件头「日期 / 状态」注记 | 无（仅说明性） | 记录本次同步的范围与边界 | 否 | 否 |
| §2.1 Core 模块与接口概要（新增） | D5、D6、D7、X-3、X-4、F-1～F-3、D8 | 补回 Core 职责与签名摘要，回应 P-1 / R-05 | 否 | 否 |
| §3.5 时区与日期归属（新增） | D1、D2 | 把本地日期归属与每日上限口径写进架构文本 | 否 | 否 |
| §4.1 授权边界 `ActorContext`（新增） | AUTH-1～AUTH-7 | 补授权边界、归属校验与拒绝零副作用 | 否 | 否 |
| §4.2 Core 与 DB 职责边界（新增） | D8 | 明确纯规则层与持久化层的分界 | 否 | 否 |

- **本轮未修改**：`project/docs/PRD.md`、任何业务代码（`project/backend/src/**`）、任何测试代码（`project/backend/tests/**`）、`README.md`。
- **有意未写入 Design 的内容**：F-1～F-3 的具体断言细节、F-CLI-07/08 的夹具规则、C-16 参数化实例、C-22 移出历史、C-25 待确认项、Q-CORE / Q-CPW / Q-CLI 未决问题、变异测试与 pytest 运行日志——它们属测试计划或审查记录，不属正式架构契约。
- **PRD 仍未全部确认**：PRD §6.3（PRD.md:212）「跨时区旅行日期归属 `[待用户确认]`」与 §6.5（PRD.md:227）的金额精度/退款折扣/展示舍入待确认标记**原样保留**，本轮未修改 PRD，也未宣称产品需求已全部确认。

### 4.4 人工审定状态

| 事项 | 状态 | 说明 |
|---|---|---|
| 采纳 / 不采纳审查意见（4.1） | **待负责人本人确认** | 代理只记录客观处理结果，不代负责人作出采纳结论 |
| 测试基线提交号认可（4.2） | **待负责人本人认可** | 提交号已按只读 Git 核实；是否正式采用需本人签字 |
| Design 同步决定（4.3 / P-1） | **待负责人本人确认** | 本轮已按 test-plan 冻结决定同步精简摘要；如不认可，需本人决定回退 |
| 审定日期 | **待负责人本人填写** | — |
| 负责人签字 | **待负责人本人填写** | 代理不冒充负责人签字 |
| 首轮 / 终轮「三个问题」的答复 | 技术答复已整理并写入两份审查记录（标注「技术答复，待负责人确认」） | 内容仅据现有测试、PRD 与 test-plan，不改变任何决定 |

---

## 5. 运行与第 10 周交接

### 5.1 测试命令与现有基线（2026-12-05 实际复跑，原始输出见 `test-output.txt`）

在 `project/backend/`、用项目 `.venv`（`/usr/bin/python3.12`）实际执行：

| 命令 | 结果 | 退出码 |
|---|---|---|
| `python -m pytest --collect-only -q` | **50 collected** | 0 |
| `python -m pytest -q` | **47 failed, 3 passed, 1 warning**（40 `NotImplementedError` + 7 `AssertionError`） | 1 |
| `python -m pytest tests/test_smoke.py -q` | **3 passed** | 0 |
| `python -m app --help` | 正常（含 garment/candidate/outfit 子命令） | 0 |
| `python -m app --version` | `python -m app 0.1.0` | 0 |
| `npm run build`（frontend） | vite 构建成功（16 modules，✓ built） | 0 |

> 与预期基线一致：**50 collected = 3 冒烟通过 + 40 Core `NotImplementedError`（结构性 Red）+ 7 CLI `AssertionError`（业务断言 Red）**。
> CLI 红已排除 `unrecognized arguments`：stderr 为“错误: 子命令 … 尚未实现”，失败点是 `returncode==0` 断言（见 `test-output.txt` §6）。
> 说明：本次复跑时 `--check`（核心冒烟检查）未单列重跑；其覆盖由 `test_smoke.py::test_core_ping_is_pure_and_ok` 保证。

### 5.2 测试数量与 AC 映射

- **新增测试代码：** 50 条测试实例（W10 Core 40 + W10 CLI 7 + 冒烟 3）；**已执行通过：** 冒烟 3 + 入口/构建；**已执行失败：** 47（40 NotImplementedError + 7 AssertionError，均为未实现所致）；**未执行：** W11/W12 及后续层（CLI-07/08、DB/AI/API/页面）。
- **Core 用例 25 条编号**（C-01～C-25，编号不删不重排）；其中 **C-22 已于 2026-12-03 按 F-4（§0.8）移出 W10 Core 测试范围**，故**在用 24 条**：正常 7 / 错误 4（原 5，C-22 计入者移除）/ 边界 11 / 正常+边界 1（C-10）/ 错误+正常 1（C-08，含空偏好合法路径）。
  - **W10 Core 23 条编号**（C-01～C-10、C-12～C-21、C-23～C-25），其中 `待实现` 22、`待确认` 1（C-25，CPW 口径）；**可编写函数 23 个**（C-08 拆 2；C-25 无路径）。
  - **移出 W10 → W12** 1 条（C-11 天气附加角色，X-2），保留在后续规划。
  - **移出 W10 Core → W11 Service / W13 API** 1 条（C-22 EVT-08 直接编辑禁止，F-4）；**不是需求删除**，见 §5.5。
- **CLI 用例 9 条**（CLI-01～CLI-09）：W10 Core CLI 7 条（正常 4：CLI-01/03/06/**09**；错误 3：CLI-02/04/05），W11 DB 集成 2 条（CLI-07 展开为 **3 个函数**：正常确认 / 归属拒绝 / `--user-id` 参数拒绝；CLI-08 1 个）。**CLI-09 于 2026-12-04 新增**：修补 `current_location_id → 候选地点` 的覆盖漏洞（编号追加在 08 之后，不占用、不重排既有编号）。
- 映射：C-01/02/07→M-03；C-03～C-06→M-03（T04/05/06/07）；C-08→M-01；C-09→M-04/M-05；C-10→M-04（T08）；C-11→M-04（W12）；C-12→M-03（§2.3）；**C-13～C-21→M-08（EVT-02/03/05/06/09/10/11）**；~~C-22→M-08（EVT-08）~~（**F-4 移出；EVT-08 转 W11/W13**）；C-21→M-09（EVT-06/07）；C-23/24/25→M-10（EVT-12/13）；CLI-01～06→Issue CLI + M-03/M-04；**CLI-09→M-03（F-CLI-07 + PRD §4.2 条件 3）**；CLI-07/08→M-08/§7（DB）。

**W10 / W11 / W12 分布（合计 33 条编号用例）**

| 阶段 | 内容 | 条数 | 编号 |
|---|---|---:|---|
| **W10 Core** | Core 纯规则 | 23 | C-01～C-10、C-12～C-21、C-23～C-25（C-25 `待确认`） |
| **W10 Core CLI** | CLI 只读夹具 | 7 | CLI-01～CLI-06、**CLI-09** |
| **W11 DB 集成** | PostgreSQL 事务/并发/归属 | 2 | CLI-07、CLI-08 |
| **W12 编排/天气** | 天气附加角色 | 1 | C-11 |
| 合计 | | **33** | |

> 另有覆盖 EVT-04（并发）、EVT-14（回滚）、**EVT-01（draft 不计次数）**、**EVT-08（禁止直接编辑已确认 Event）**、`(event_id,item_id)` 唯一约束等 DB/Service 断言，按 §5.5 归入 W11 DB 集成与 W13 API 测试，**不计入上表编号用例**（它们不是新增编号，而是 CLI-07/§5.6/§5.5 的下层验证项）。

**测试数量统一口径（本文件唯一权威，其他位置一律以此为准）**

| 口径 | 数量 | 构成 |
|---|---:|---|
| ① 编号测试用例 | **33** | C 24（在用，C-22 已移出）+ CLI 9 |
| ② 全部计划测试函数 | **35** | ① 中可展开者：C-08 拆 2、CLI-07 拆 3；C-25 无路径、C-11 在 W12 但仍计 1 个函数 |
| ③ **W10 可编写测试函数** | **30** | ④ + ⑤ |
| ④ W10 Core 函数 | **23** | C-01～C-10、C-12～C-21、C-23～C-24，其中 C-08 拆 2 → 22 条产生 23 函数 |
| ⑤ W10 CLI 函数 | **7** | CLI-01～CLI-06、CLI-09，每条 1 函数 |
| ⑥ W11 函数（不属 W10） | **4** | CLI-07（3 个）+ CLI-08（1 个） |
| ⑦ W12 函数（不属 W10） | **1** | C-11 |
| ⑧ C-25 | **0** | 待确认，暂无测试路径 |

校验：③ 30 + ⑥ 4 + ⑦ 1 = ② 35。✔

> **易错点：W10 Core 是 23 个函数，不是 24 个。** 24 是 **在用 Core 编号用例数**（含 W12 的 C-11，不含已移出的 C-22）；落到 W10 的 Core 函数只有 23 个。C-25 虽是在用 Core 编号，但**无测试路径**，不产生函数；C-22 已按 F-4 移出，既不产生编号用例也不产生函数。本节与其他章节若出现“W10 Core 25 个函数”的表述，一律为笔误，以本表为准。

> **变更溯源（F-4）：** 移出 C-22 前为 编号用例 **33** / 计划函数 **35** / W10 可编写 **30**（Core **24** + CLI **6**）；移出后为 **32** / **34** / **29**（Core **23** + CLI **6**）。C-22 原本贡献 1 条编号用例、1 个测试函数，且**从未产生测试实例**（未编写测试代码），故**测试实例统计不受影响**。

> **变更溯源（CLI-09，2026-12-04）：** 新增 CLI-09 后为 编号用例 **33** / 计划函数 **35** / W10 可编写 **30**（Core **23** + CLI **7**）。数值与 F-4 之前相同纯属巧合：F-4 减去 Core 1 条，CLI-09 加上 CLI 1 条。**两者性质不同**，不得互相抵消引用。

### 5.3 失败原因记录

每条红记录：用例名、失败位置（文件:行）、实际输出/异常、为何是“未实现”而非测试/环境错误。区分未实现 / 业务断言失败 / 环境缺失。禁用 `skip`/`xfail` 隐藏失败、禁用 `raises(Exception)` 兜底。CLI 红须排除“子命令未实现导致的 `unrecognized arguments` 或导入失败”才计业务红——**唯一例外是 CLI-07③**，它本身就是参数契约用例，其期望结果就是 argparse 拒绝未知参数，因此该分支的“参数解析失败”正是**通过条件**而非环境噪声；判断方法是看 stderr 是否点名 `--user-id` 且退出码为 2。

授权类红线（CLI-07 第二分支「归属拒绝」与第三分支「参数拒绝」）额外要求：失败记录必须写明“拒绝后重查 DB 的实际值”，证明 Event、Garment、统计三者均未变化（AUTH-7）；只写“退出码非 0”不算该用例失败证据。

**CLI-05/CLI-06（Q-CLI-06 冻结后）：** 两条都必须以 `--fixture <file> --fixture-user <id>` 调用；因此“缺少 `--fixture` 导致 argparse 报用法错误”属**用法噪声**，不得计入业务红。判定依据是 stderr 是否点名越界 ID（CLI-05）／stdout 是否含 `complete`（CLI-06），并显式排除 `unrecognized arguments`（§C.3 第 6 条）。

### 5.4 W10 待实现的 Core 函数与 CLI 命令（完成标准=对应测试转绿）

| 模块 | 函数 | 用例 |
|---|---|---|
| `core/garments.py` | `validate_garment`、`is_candidate_eligible` | C-01～C-03、C-07 |
| `core/candidates.py` | `split_candidates` | C-04～C-06 |
| `core/requests.py` | `validate_request` | C-08 |
| `core/outfits.py` | `validate_item_ids`、`build_completeness` | C-09、C-10（C-11 移至 W12） |
| `core/locations.py` | `validate_location_selection` | C-12 |
| `core/wear_events.py` | `effective_local_date`、`plan_confirm`、`plan_revoke`、`count_wear_events`（`count_confirmed_on` 为 `plan_confirm` 的内部辅助，不单列） | C-13～C-21（C-22 已按 F-4 移出） |
| `core/wear_stats.py` | `actual_cpw`（单件） | C-23（数值）、C-24（可计算性）→ 2 个函数；C-25 待口径无路径 |
| CLI | `garment check`、`candidate list`、`outfit validate`（后两者需 `--fixture` + `--fixture-user`，§2.2.3） | CLI-01～CLI-06、CLI-09 |

### 5.5 后续待测（DB/AI/API/页面/权限/部署）

| 层 | 待测 | 周次 |
|---|---|---|
| DB（PostgreSQL） | 事务/锁/唯一/并发上限（EVT-04）、回滚（EVT-14）、**EVT-01（`create_wear_event_draft` 不计数、不改状态）**、**EVT-08（已确认 Event 不允许直接编辑：Service 层拒绝修改已 confirmed Event 的日期/活动/衣物清单，只接受撤销后以新 `event_id` 重建）**、`(event_id,item_id)` 唯一、持久化、`init-db`、幂等键、**授权（AUTH-3～AUTH-7：`ActorContext` 归属校验与零副作用）** | W11 |
| AI/模型 | 候选 ID 遵循、结构、理由、超时、发送边界、降级；**天气附加角色（原 C-11，X-2）** | W12 |
| API | 身份隔离（T06/T07）、审批（T13–T18）、天气降级（T09/10/19）、状态码、幂等；**T14（取消保存）、T15（确认保存）、T16（重复保存）、T17（保存超时）**；**EVT-08 的对外表现：不存在“编辑已确认 Event”的端点，对已 confirmed Event 的修改请求被拒绝且零写入** | W13 |
| 页面 | 今日穿搭 8 状态、衣橱页、计划详情页（PRD §3.4）、计划≠实际（S-04） | W13 |
| 权限 | 跨用户越权、会话身份、日志脱敏；**生产认证方案（登录/会话/令牌）**；`ActorContext` 由 `session` 构造的完整实现（AUTH-4 的生产侧） | W13–W14 |
| 部署/性能 | 容器化、手机/桌面、P95 ≤15s（PRD §10） | W14–W15 |
| **V1 范围外（仅登记，不安排测试）** | **整套/多件聚合 CPW（X-3 移出 V1）**、多件价格合成 | 无（如未来版本需要，另行授权） |

### 5.6 C-05 / D8：Core 与 DB 的职责分界（供 Design/ADR 补充）

| 关注点 | Core（纯规则，可独立单测） | DB（W11 集成测试） |
|---|---|---|
| 每日上限 | `count_confirmed_on` + `plan_confirm` 判定 `count<3` | 锁定 `(user_id, local_date)`（行锁/唯一桶）并在事务内复核 |
| 确认 | 返回 event 状态、item 快照、count_delta | BEGIN → 锁 → 复核 → 写 event/item/garment → COMMIT |
| 撤销 | 返回 revoked、条件恢复、count_delta、warnings | BEGIN → 锁 event → 复核版本 → 写 → COMMIT |
| 幂等 | 同 `event_id` 返回 `already_confirmed`/`already_revoked` | `event_id + 操作` 唯一键；重复请求命中唯一约束 |
| 去重 | Event 内按 item 去重 | `UNIQUE(event_id, item_id)` |
| 状态恢复 | `state_version` 比较与恢复决策 | 条件 UPDATE（`WHERE state_version=after`）原子执行 |
| 并发 | **不测**（无并发概念） | EVT-04：2 条并发只 1 条成功；EVT-14：失败全回滚 |
| CPW | 纯计算 | 事务提交后由 stats 投影重算；不独立累加 |
| **授权（AUTH-3～AUTH-7）** | **不测**（无身份概念，只接收 `user_id` 入参） | 事务内校验 `event.user_id == actor.user_id`；拒绝路径零写入（AUTH-7）；`ActorContext` 由可信层构造（AUTH-4） |

> 原则：Core 决定“该不该、结果是什么”，DB 保证“原子、唯一、并发安全”。Core 不 import DB/ORM（AGENTS 分层）。

### 5.7 Validation Result 约定落到各用例（X-1）

| 用例 | 拒绝方式（须断言） | 禁止写法 |
|---|---|---|
| C-01、C-08、C-12 | `ok is False` + `missing`/`reason` 精确值 | `pytest.raises` |
| C-02 | `ok is True` + `supplement_flags` 精确集合（**成功用例，不在此表拒绝口径内**） | 断言 `ok is False` |
| C-09 | `LookValidation.ok is False` + `invalid_ids` | 自定义异常 |
| C-16、C-19 | `decision.outcome == "…"` | 异常 / 裸 `False` |
| C-15、C-20、C-24 | `outcome` 幂等值 / `value is None` + `reason` 非空 | 异常（C-24 尤其不得 `ZeroDivisionError`） |
| C-13 | 未知 IANA 名属**配置错误**，允许异常 | — |
| ~~C-22~~ | **已按 F-4 移出 W10 Core**（§0.8）；`rejected_status` **不再被任何用例使用**，不得改配给其他状态 | 自行为 C-22 新增编辑入口或 outcome |
| CLI-07②（归属不匹配） | 非 0 退出码 + **重查 DB 证明零写入**（AUTH-5/AUTH-7） | 只断言退出码 / 断言异常文本 |
| CLI-07③（`--user-id` 不受支持） | 非 0 退出码 + stderr 明示参数不受支持 + **重查 DB 证明零写入** | **静默忽略该参数** / 只断言退出码 |
| CLI-05（越界 ID） | 非 0 退出码 + stderr 点名越界 `item_id` + 排除 `unrecognized arguments`（§2.2.3） | 用 `unrecognized arguments` 的退出码冒充业务拒绝 |
| CLI-06（完整 Look） | 退出码 0 + stdout 含 `complete`（§2.2.3） | 从 Look 反推候选集使校验恒真 |

> **draft 撤销（F-5）：** `draft` 撤销属**正常业务路径**，不是拒绝；不得出现在任何“拒绝方式”行中，也不得为其新增 outcome。其返回结构未冻结（Q-CORE-10），W10 **无对应用例、不写断言**。

> 判定口径：异常只覆盖“程序错误/非法调用/基础设施故障”，如 `UnknownTimezone`。凡 PRD 已预期的业务拒绝（越界 ID、超限、状态不符、价格不可用），一律用 Result。

---

## 附录 A：剩余冲突清单（冲突涉及的文件未在本阶段修改，仅登记建议）

| # | 文件·条目 | 冲突 | 影响 | 建议（待批准） |
|---|---|---|---|---|
| R-01 | ~~AGENTS.md 工作区 vs `git show HEAD:AGENTS.md:29-41`~~ | **已解决**：Week 08 六项规则已恢复，Week 09 测试规范已加入 | — | 无需处理 |
| R-02 | Issue #12 的 AC 编号与命令 | 按旧 design/US 编号引用：garments→AC-1.x（照片识别=Won't）、outfits→AC-3.x（商品评估=V2）、locations→AC-4.x（实际穿着）；且含 `limit_outfits`（D5 否）、`location current`（D7 否）、`activities.py`（D6 否） | 按 Issue 写测试会测到 Won't/V2/已否功能 | 由负责人重映射 AC 并删改 Issue 条目 |
| R-03 | Brief vs PRD | Brief 仍把“推荐购买/待购单品”写入 V1（brief:119,126,187,277；AC-2.1/2.3）、NFR-1 要求 F-2 商品评估（brief:411）；PRD §2.3 Won't、M-04、§5.3 禁止 | 按 Brief 写测试会断言购买建议 | Brief 需对齐 PRD（AC-2.3 归 V2） |
| R-04 | ADR-0001“八张表” ↔ PRD §7 模型 | 表名/表数不一致（旧 ADR 的 user/location/garment/activity/outfit/wear_log/model_call/event_log） | `init-db` 无唯一 schema | 按 PRD §7 + Event 三表现重建；不复制旧八表 |
| R-05 | 现行 design.md 删除了 Core 模块清单/数据模型/接口清单 | Core 函数签名无冻结文档（Q-CORE-* 根因） | W10 契约无出处 | Design 补回模块职责、接口、数据模型、状态转换、DB 边界（本附录 B 建议） |
| R-06 | 模型选择四方不一致 | ADR-0002=本地/离线；PRD §8.2=待验证/曾提 DeepSeek；design §5=待验证；proposal:45=`gpt-6-luna`/`gpt-6.2-sol` | W12 AI 无冻结目标；proposal 名称 PRD 明令不得使用 | W12 前 ADR 冻结；核查 proposal 模型名 |
| R-07 | PRD 章节编号（**2026-12-04 已核实具体形态**） | `## 7. 最小数据模型` 内部写作 `### 6.1 WardrobeItem`…`### 6.4 OutfitPlan`（PRD.md:233/251/264/280）；`## 8. 三个工具的最终定义` 内部写作 `### 7.1 get_weather_forecast`…`### 7.3 save_outfit_plan`（PRD.md:303/320/337）；`## 9.` 内部写作 `### 8.1`–`### 8.3`。**另**：`## 6. WearEvent…` 下另有 `### 6.1 Event 定义与状态`（PRD.md:185），故「§6.1」在 PRD 内**指向两个不同标题**，单写节号有歧义 | 追溯易混；只写「§7.1」会误指天气工具而非衣物字段表 | PRD 编号修正（**本轮不改 PRD**）。**临时引用约定（已落实到本文件）**：凡指衣物字段表，一律写作 `§6.1 WardrobeItem` 并尽量带 PRD.md 行号；凡指天气/保存工具，写作 `### 7.1 get_weather_forecast` / `### 7.3 save_outfit_plan` 并带行号。**不得**再做无标题限定的全局替换 |
| R-08 | PRD:212 | 跨时区归属仍写 `[待用户确认]`，D1 已定 | 文本与决定不一致 | PRD 回写 D1 |
| R-09 | proposal:49 “32 条” ↔ PRD §11+§19 “34 条” | 计数不一致 | 文档一致性 | 修正 proposal |

## 附录 B：Design / ADR 补充方案（只建议，未修改文件）

**B.1 Core 模块职责（建议写入 Design）**
- `garments.py`：最低字段校验、可选字段待补充、候选资格（PRD §6.1 `WardrobeItem`/§4.2/§4.4；D4）。
- `candidates.py`：按用户/地点/状态/确认/未删除生成正常候选与 `needs_wash` 特殊备选（PRD §4.1/§4.2）。
- `requests.py`：日期/城市/活动文本/偏好/地点必填校验（PRD §3.2；D6）。
- `outfits.py`：候选 ID 校验、完整 Look 与天气附加角色（PRD §4.3/§5）。
- `locations.py`：仅“选已有地点 + 归属校验”（PRD §2.3；D7）。
- `wear_events.py`：`effective_local_date`、每日上限、确认/撤销决策、状态恢复、去重计数（PRD §6；D1/D2/D8）。
- `wear_stats.py`：CPW 纯计算（PRD §6.5）。
- **删除**：`activities.py`（D6）、三套上限（D5）。

**B.2 数据模型（建议，按 PRD §7 + Event，不复用旧八表）**
`wardrobe_item`、`outfit_request`、`weather_snapshot`、`outfit_plan`、`wear_event`、`wear_event_item`、`clothing_price`、`wardrobe_location`、`user`（认证上下文最小承载）。`WearEventItem` 含 `wash_status_before/state_version_before/state_version_after`；`(event_id,item_id)` 唯一。

**B.3 状态转换**
`draft → confirmed`（用户确认）；`confirmed → revoked`（撤销）；`draft → revoked`（撤销，**F-5 已裁定允许**）；`revoked` 终态，需新建 `event_id` 重新开始；`draft/confirmed` 不可直接编辑为另一已确认事件（EVT-08，W11 Service / W13 API 验证）。

**B.4 DB 事务边界**
- 确认：`BEGIN; SELECT ... FOR UPDATE (user_id, local_date); 复核 count<3; INSERT/UPDATE event; INSERT items (唯一); UPDATE garments 版本+1; COMMIT`。
- 撤销：`BEGIN; 锁 event; UPDATE status=revoked; 条件 UPDATE garments WHERE state_version=after; 重算 stats; COMMIT`。
- 幂等：`(event_id, operation)` 或 `idempotency_key` 唯一键；重复命中返回原结果。
- 并发：EVT-04 依赖锁/唯一桶；失败整体回滚（EVT-14）。

**B.5 CLI 接口**
见 §2.2；`garment check`/`candidate list`/`outfit validate` 属 W10；`wear confirm`/`init-db` 属 W11 DB 集成；`location current` 不属 V1（D7）。

**B.6 CPW 待决（不得自行决定）**
精度（Q-CPW-1）、舍入（Q-CPW-2）、币种处理（Q-CPW-3，含“PRD 未规定默认币种”）、退款/折扣（Q-CPW-5）。未定前测试不写断言（C-23 只断言数值，不校验币种）。多件聚合已按 X-3 移出 V1，不列入待决。

**B.7 `ActorContext`（建议写入 Design §1/§4，本阶段只建议）**
- 现有 Design §1 第 1 条“后端认证上下文是用户身份唯一可信来源”已覆盖原则，但缺**具体承载对象**；建议在 Design §4 接口边界处补 `ActorContext`：由认证层构造、向下只读传递、DB 写操作在事务内用它做所有权校验。
- 建议明确：`ActorContext` **不是** Core 的入参；Core 只收 `user_id: str` 这类业务字段（§2.1.8）。
- 建议明确：CLI 的 `--user-id` **不得**直接映射为 `ActorContext`（AUTH-4）；W11 本地单用户工具的载体仍是 Q-CLI-ID 待决项。
- **不涉及**生产认证方案（登录/会话/令牌/口令策略），该部分留待 W13（§5.5）。

---

## 附录 C：2026-12-03 第四批负责人冻结决定（R-1～R-3、Q-CLI-03 输入格式）

> 本节为**追加记录**，不改写前文任何内容；前文与本节冲突时以本节为准。

### C.1 测试整改（R-1～R-3）

| 编号 | 决定 | 落地 |
|---|---|---|
| **R-1** | 删除 `test_core_requests.py` 对 `RequestValidation.missing` 的 `frozenset` 类型断言。F-1 的类型冻结**仅**覆盖 `GarmentValidation.missing`，不得扩展到 `RequestValidation`。只保留集合语义断言（缺失集合相等 / 空集）。 | C-08 两个函数 |
| **R-2** | 从 `test_daily_cap_rejects_fourth` 删除 `other-day-three-confirmed` 参数实例。`same_date_events` 由调用方按同日预筛提供，**不要求** `plan_confirm` 再次按 `local_date` 分桶。保留 `same-day-three-confirmed`、`mixed-draft`、`mixed-revoked`。 | C-16 |
| **R-3** | 修正 `test_core_wear_events.py` 文件头：Q-CORE-09 已按 F-6 关闭、剩余细项转 Q-CORE-10；C-22 已按 F-4 移出 W10，转 W11 Service / W13 API。仅文档订正，不改测试行为。 | 文件头 docstring |

> R-2 的影响：C-16 测试实例由 4 降为 3；全量实例总数相应减 1。

### C.2 Q-CLI-03 输入格式冻结

| 对象 | 冻结结构 |
|---|---|
| `candidate list --fixture <file>` 夹具 | ⚠️ **已被 §C.5（F-CLI-FIELD / F-CLI-DELETE / F-CLI-07 夹具结构 / **F-CLI-08 地点来源**）取代，下述结构仅供历史参考。** 现行结构见 §2.2.3：顶层 `{"users": [...], "locations": [...], "items": [...]}`，衣物地点键为 `wardrobe_location_id`、新增可空 `deleted_at`、用户带 `current_location_id`。**注意：F-CLI-07 的地点来源规则只覆盖 `outfit validate`；`candidate list` 的地点来源由 2026-12-04 新增的 F-CLI-08 规定。** 原记录：顶层 `{"locations": [...], "items": [...]}`。衣物对象字段：`item_id`、`user_id`、`location_id`、`name`、`category`、`confirmed`、`status`（夹具用 `location_id`，与 PRD §6.1 的 `wardrobe_location_id` 不同，属夹具专用命名）。夹具须含：U-A 主衣橱衣物、U-A 他地点 `A-OTHER-LOC-01`、U-B 的 `B-TOP-01`、U-A 待洗 `A-WASH-01`。 |
| `outfit validate <path>` 的 Look 文件 | 角色到 `item_id` 的对象，如 `{"top":"A-TOP-01","bottom":"A-BOT-01","shoes":"A-SHOE-01"}`（与 C-10 一致）。CLI-05 用越界 ID `B-TOP-01`；CLI-06 用完整合法 Look。 |
| `garment check <path>` 的衣物文件 | 沿用 PRD §6.1 `WardrobeItem` 模型字段（含 `wardrobe_location_id`），与 C-01 的 Core 输入一致。 |
| 调用形式 | ~~`outfit validate` **只接受 `<path>` 一个位置参数**（§2.2.2 原文），不新增 `--fixture` 等参数。~~ **已被 §C.4 / Q-CLI-06 取代**：`outfit validate` 追加 `--fixture` + `--fixture-user`，见 §2.2.3。原记录保留以维持历史。 |

> 本批冻结**不**涉及 stdout 展示格式、成功/失败文案与退出码具体数值（仍属 Q-CLI-02）。

### C.3 本批新增/仍然存在的未决项

| 编号 | 问题 | 影响 | 状态 |
|---|---|---|---|
| ~~Q-CLI-06~~ | ~~`outfit validate` 在只有 Look 文件、没有候选来源参数时，候选集从何处取得（本地全量？同目录夹具？默认路径？）~~ **已于 2026-12-04 冻结（§C.4），原记录保留** | CLI-05/06 | **已定** |
| — | `candidate list` 的 `--fixture-user` 与夹具 `locations` 的 `user_id` 归属关系是否要求 CLI 校验 | CLI-03 | 未定，测试不为此加断言 |

### C.4 第五批冻结：Q-CLI-06 关闭（项目负责人已确认，2026-12-04）

> 本节为**追加记录**，不删除 §C.2/§C.3 的历史内容；与之冲突处以本节为准。

| 编号 | 决定 | 影响 |
|---|---|---|
| **Q-CLI-06** | **采纳方案 A：`outfit validate` 的候选集由本地测试夹具提供。** 命令形式 `python -m app outfit validate <path> --fixture <file> --fixture-user <id>`。冻结细节（参数必填性、缺失行为、夹具结构、候选集必须由 Core 引擎独立生成）见 **§2.2.3**。 | CLI-05/06；§2.2.2、§3.3、§5.3、§5.4、§5.7 已同步 |

**边界声明：**

- `--fixture` / `--fixture-user` 只在 W10 本地只读 CLI 中存在，**不构成**身份认证或授权（AUTH-1/AUTH-2）。生产身份仍只能来自服务端认证上下文（PRD §4.2 条件 1、§14）。
- 候选集**必须**由 `core.candidates.split_candidates` 生成，**不得**从 Look 文件反推——否则校验恒真。此条同时约束测试与实现。
- 本冻结**未**决定地点维度如何选取，因冻结命令本身没有 `--location`，而 PRD §4.2 条件 3 要求限定单一地点；该缺口登记为 **Q-CLI-07**（§2.3），**不自行选定**。
- 本冻结**未**决定 stdout 格式、文案与退出码具体数值（仍属 Q-CLI-02）。

**测试代码与冻结契约的偏差（本轮只记录，未修改测试）：** `tests/test_cli.py` 的 `test_outfit_validate_rejects_out_of_set` 与 `test_outfit_validate_complete` 仍以 `outfit validate <path>` 调用，**缺少 `--fixture` 与 `--fixture-user`**，且未传入夹具文件；其 docstring 仍写“不添加 `--fixture`”。需下一步授权后按 §2.2.3 修改。详见交付报告第 3 节。

### C.5 第六批冻结：Q-CLI-07 / 衣物地点字段 / 删除状态（项目负责人已确认，2026-12-04）

> 本节为**追加记录**，不覆盖 §C.2/§C.4 的任何历史内容。与此前记录冲突处以本节为准。

| 编号 | 冻结决定 | 具体含义 | 落地位置 |
|---|---|---|---|
| **F-CLI-07**（原 Q-CLI-07） | **当前衣橱地点来源：方案 A** | ①fixture 中保存每个用户的 `current_location_id`；②`--fixture-user` 用于选择测试用户；③CLI 根据所选用户的 `current_location_id` 确定当前衣橱地点；④**不增加** `--location` CLI 参数；⑤**不允许跨地点合并候选衣物** | §2.2.3 夹具结构与生成规则 2/3；§3.3 CLI-05/06；`tests/test_cli.py` 的 `_candidate_fixture()` |
| **F-CLI-FIELD** | **衣物地点字段：方案 A** | 衣物所属地点统一使用 PRD §6.1 定义的 `wardrobe_location_id`；**不再使用** `location_id` 表示衣物所属地点。**注意语义区分**：`locations[].location_id` 是**衣橱地点实体的自身 ID**，`items[].wardrobe_location_id` 是**衣物上的地点外键**，二者不同，不得误改 | §2.2.3 字段表与“字段语义区分”；§C.2 原“夹具专用命名”说明被本节取代 |
| **F-CLI-DELETE** | **删除状态：方案 A** | fixture 增加可空字段 `deleted_at`；`null` = 未删除；非空 = 已删除；**已删除衣物不得进入候选集**（PRD §4.2 条件 5）；序列化格式须与现有 JSON fixture 解析方式兼容 | §2.2.3 字段表与生成规则 7；CLI-03 新增断言；CLI-05/06 同夹具 |
| **F-CLI-08**（2026-12-04 补充决定） | **`candidate list` 的地点来源** | ①`candidate list` 省略 `--location` 时，使用 fixture 用户的 `current_location_id` 确定**当前候选地点**；②**不跨地点合并**候选；③**不增加** `--location` 参数（该参数本已存在，此处只是补齐其省略时的行为）；④**该规则属于 2026-12-04 新增补充决定，不得追溯解释为 F-CLI-07 原本已经规定的内容**——F-CLI-07 冻结时的落地区间只有 `outfit validate`（§2.2.3、CLI-05/06），其范围与边界声明保持原样、不因本条扩大 | §2.2.2 `candidate list` 行；§3.3 CLI-09；`tests/test_cli.py::test_candidate_list_uses_current_location` |

**F-CLI-07 与 F-CLI-08 的适用范围划分（2026-12-04，两编号互不重叠）：**

| 编号 | 覆盖命令 | 冻结内容 | 不覆盖 |
|---|---|---|---|
| **F-CLI-07** | 仅 `outfit validate` | 夹具结构、`current_location_id` 决定当前衣橱地点、不跨地点合并 | **不覆盖** `candidate list` 省略 `--location` 的行为（§C.5 边界声明原样保留："`candidate list` 既有的 `--location` 不受本节影响"） |
| **F-CLI-08** | 仅 `candidate list` | 省略 `--location` 时取 `current_location_id`、不跨地点合并 | **不覆盖** `outfit validate`；也不改变 F-CLI-07 的任何边界声明 |

> 两编号的**共同前提**（不构成重叠）：都使用 §2.2.3 定义的同一份夹具结构与 F-CLI-FIELD / F-CLI-DELETE 的字段规则。夹具结构共用不等于冻结决定共用——**地点来源的行为规则分别由 F-CLI-07（`outfit validate`）与 F-CLI-08（`candidate list`）各自冻结**。

**历史决策与新决定的关系：**

| 原记录 | 新状态 |
|---|---|
| §C.2 称“夹具用 `location_id`，与 PRD §6.1 的 `wardrobe_location_id` 不同，属夹具专用命名” | **已被 F-CLI-FIELD 取代**：衣物侧统一为 `wardrobe_location_id`。原记录保留以维持历史，不得再据此编写新测试。 |
| §C.3 末行“`candidate list` 的 `--fixture-user` 与夹具 `locations` 的 `user_id` 归属关系是否要求 CLI 校验 → 未定” | **仍未定，保持原状态**（本轮未作决定，不自行关闭）。 |
| §C.4 “本冻结未决定地点维度如何选取……登记为 Q-CLI-07” | **已由 F-CLI-07 关闭**。Q-CLI-06 的候选来源决定（方案 A 夹具）不变。 |
| §C.4 末段“测试代码与冻结契约的偏差（缺少 `--fixture`）” | **已消除**：本轮已按 §2.2.3 修改 `tests/test_cli.py`。原记录保留为历史。 |

**边界声明：**

- `--fixture` / `--fixture-user` 仍**只**是夹具机制，不构成身份认证或授权（AUTH-1/AUTH-2）；`current_location_id` 也**只**是夹具中的测试上下文，不是生产“当前地点”的持久化设计（生产地点来源仍属 W11/W13 与 Q-CLI-ID）。
- **未新增** `--location` 参数；`candidate list` 既有的 `--location` 不受本节影响（它属该命令自身的既有接口）。
  > **范围说明（2026-12-04）：** 以上两句是 **F-CLI-07 的原始边界声明，保持原样、未被扩大**。其后新增的 **F-CLI-08** 虽同属本节，但只补齐 `candidate list` 在**省略** `--location` 时的地点来源，**不改变** `--location` 作为该命令既有参数的定位，也不把 F-CLI-07 的规则延伸到 `candidate list`。
- 候选集仍**必须**由 `core.candidates.split_candidates` 生成，不得从 Look 反推；CLI 不得自行实现过滤逻辑。
- **`deleted_at` 的字符串格式（`"YYYY-MM-DD"`）仅为测试夹具表示方式**，PRD §6.1 只规定为 `datetime/null`，未规定格式，**不得**表述为 PRD 已冻结规则。
- stdout 格式、文案与退出码具体数值仍未冻结（Q-CLI-02）。
