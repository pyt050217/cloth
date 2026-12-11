# AI Wardrobe 两天 MVP — 决策与有意偏离记录

**版本：1.4（批准稿；修正模型接入代理，并确认 Look 合法结构为 OR 路线；T5.1-R 增补地点初始化与并发规则）**
**状态：已由项目负责人批准；本文件是本期唯一决策记录。原 PRD v2、brief、design.md、ADR 一律不修改。**
**适用范围：`mvp/two-day` 分支的两天 MVP（US-1 + US-2 + US-4）**

> 记录规则：每条决策写「决定」「依据」「与既有文档的关系」。
> 与 PRD v2 / brief / design.md / ADR 不一致之处单列在 §4「有意偏离」，不得省略。
> 本文档本身不含实现细节，实现约束见 `mvp-two-day-plan.md`。

---

## 1. 需求基线与文档关系

| 文档 | 本期地位 | 处理 |
|---|---|---|
| `AI_Wardrobe_PRD_v2_draft.md` | **需求基线（业务规则与验收口径）** | 只读，不修改 |
| `project/docs/brief.md` | 产品叙事与用户故事来源 | 只读，不修改 |
| `project/docs/design.md` | 历史设计，**本期不作为实现依据** | 只读，不修改 |
| `project/docs/adr/*` | 历史技术决策，**与本期冲突处以本文件为准** | 只读，不修改 |
| 根目录 `AI_Wardrobe_proposal*.md` | 课程选题材料，不参与本期实现 | 只读，不修改 |
| **本文件** | **本期唯一决策与偏离记录** | 新建 |

冲突处理口径：业务规则看 PRD v2；产品意图看 brief；本文件记录本期对二者的裁剪与偏离。
再出现冲突，一律提交项目负责人选择，不由代理自行裁定。

---

## 2. 已批准的产品决定（D1–D14）

| # | 事项 | 决定 |
|---|---|---|
| D1 | 演示主线 | US-1 + US-2 + US-4；US-3 与 US-5 不做 |
| D2 | 模型服务 | 课程提供的 OpenAI 兼容代理（DeepSeek 模型），**不使用 `https://api.deepseek.com`**；地址、密钥、模型名分别只从 `DEEPSEEK_BASE_URL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL` 读取 |
| D3 | 数据库 | PostgreSQL；新增依赖仅 `psycopg[binary]` |
| D4 | 天气 | Open-Meteo（免密钥）；结构化摘要发送给模型，不含城市名、用户标识 |
| D5 | 需求基线 | PRD v2 为准（见 §1） |
| D6 | 待洗衣物 | 不进正常候选集；单列备选集；用户主动选用后界面持续标「待洗」 |
| D7 | Look 套数 | 每次请求目标 3 套，用户选 1 套；候选不足时按实际返回并给 `insufficient_note`，不重复凑数 |
| D8 | 活动信息 | 只用固定场景标签（如上课 / 通勤 / 聚会 / 运动 / 正式），不做自然语言解析 |
| D9 | 照片 | **本期完全不做**（见 R1） |
| D10 | 用户身份 | 用户名 + 密码；完整注册/登录/登出；多账号数据隔离 |
| D11 | 验收形态 | 本地运行（uvicorn + vite dev）；不容器化；NFR-1 记为未完成 |
| D12 | 依赖管理 | 新增依赖仅 `psycopg`；密码哈希、会话签名、HTTP 调用全部用标准库 |
| D13 | 模型失败 | 返回 503，保留用户输入与候选衣物，提供手动拼选路径；不做规则降级、不预置快照 |
| D14 | 前端 | 四页面单页切换（登录、衣橱、推荐、穿着记录）；不新增前端依赖 |
| D15 | Look 合法结构 | **OR 路线**：分体路线「上衣+下装+鞋」或连衣裙路线「连衣裙+鞋」各自独立成立；连衣裙是替代路线、不是必需品类。两路都不完整时分别列出各路线缺项，不合并为四个必需品类（详见 §7.1） |
| D16 | 地点初始化与当前地点 | 用户**首次创建有效地点时自动设为当前地点**；之后创建的地点不改变已有 current。地点**允许重名**，不加唯一约束。主动切换仍只用 `PUT /api/locations/{id}/current`。不同用户的 current 相互独立。已有地点但无 current 的历史异常状态**不擅自自动修复**，保持既有行为并在报告中记录（详见 §6.6） |

---

## 3. 阶段一评审修订（R1–R10，必须执行）

| # | 修订 | 具体约束 |
|---|---|---|
| **R1** | 移除照片上传 | 删除衣物照片、穿着照片全部字段与接口；**不引入 `python-multipart`**；`garment` 表无 `photo_path` |
| **R2** | 越界 ID 整份拒绝 | 模型返回的任何 Look 只要含 1 个不在候选集内的 ID，**整份结果拒绝**；返回 502，不展示任何一套；**禁止过滤非法 ID 后把剩余部分当作正常 Look 展示** |
| **R3** | 不拥有的衣物建议移出 MVP | 模型输出只能包含候选 ID；缺品类由规则引擎在调用前算出并写入 `insufficient_note`；不存在「推荐购买 / 未拥有单品」区块。**模型不输出 `insufficient_note`**（T2.5.2-R 明确）：模型只返回 `looks`（每套含 `garment_ids` 与 `reason`），缺项说明完全由服务端规则引擎产生；即使模型擅自返回该字段也一律忽略 || **R4** | 撤销必须检查其他有效记录，并按状态版本恢复 | 撤销时逐件检查是否仍有**其他有效（confirmed）事件**包含该衣物；有则**不得提前恢复**，且不改动当前状态；无则在 `wash_state_version` 等于链基准 `chain_version_baseline` 时恢复到本次 `needs_wash` 链的**起始状态** `wash_status_before`，版本已变则保留用户后续修改。**连撤两条必须回到原始状态，不允许停在待洗。** 详见 §6.3 |
| **R5** | 超时与「取消」真实语义 | `urllib` 的 timeout 是**单次 socket 操作**上限，不是端到端硬上限；最多 2 次尝试；前端「取消」只放弃客户端读取，**已发送的上游请求不会被取消**；禁止在 UI 或报告中宣称「已取消模型调用」 |
| **R6** | 认证安全 | PBKDF2-HMAC-SHA256 / 600000 次 / 16 字节随机盐；登录用 `hmac.compare_digest`；会话令牌 32 字节随机、**库里只存 SHA-256 哈希**；Cookie 属性 `HttpOnly; SameSite=Lax; Path=/`，`Secure` 由 `COOKIE_SECURE=1` 开启；会话 7 天绝对过期；补齐多用户隔离测试 |
| **R7** | 两套计数规则必须分开 | 规则甲：**每日最多 3 条有效 WearEvent**（按用户、按北京时间日期计事件数）。规则乙：**单件衣物按自然日去重计 1 次**（穿着次数 = 含该衣物的有效事件所覆盖的不同自然日数）。两条独立实现、独立测试，不得互相复用判断 |
| **R8** | 事务与并发 | 确认同一事务内：`pg_advisory_xact_lock(用户, 日期)` → 统计当日有效事件 → 插入 → 更新衣物状态；重复提交用 `(user_id, idempotency_key)` 唯一索引兜底，重复请求返回同一事件；撤销幂等 |
| **R9** | 模型调用日志隐私 | 只记录：功能编号、模型名、耗时、成功/失败、错误类型、HTTP 状态、token 数（若返回）、**输入摘要计数**（候选数、场景数、是否有天气）。**不记录**：完整提示词、完整模型回复、衣物名称/ID 清单、用户名、城市名、API 密钥；异常信息中若含密钥必须脱敏 |
| **R10** | AGENTS.md 过时规则 | 见 §5 |

---

## 4. 有意偏离（必须保留在报告中）

| # | 本期做法 | 原文档 | 类型 | 理由 |
|---|---|---|---|---|
| X1 | 穿着次数**按天去重**，一天最多计 1 次 | PRD v2 §4.3（同一衣物同日多条事件分别计数） | **规则相反** | 项目负责人：保证 CPW 公平性 |
| X2 | 每次**固定 3 套**，用户选 1 | PRD v2 无套数规定 | 新增约束 | 项目负责人决定 |
| X3 | 缺品类只提示、**不推荐购买** | PRD v2 §3.3 第 3 条（可提供新单品建议） | 范围裁剪 | R3 |
| X4 | 照片能力整体移除 | brief US-1/AC-1.1（AI 识别衣物照片）、ADR-0005 | 范围裁剪 | R1；两天内做不完且会引入 multipart 依赖 |
| X5 | 用户名 + 密码 | ADR-0004（无密码，简化学号/用户名） | **技术决策变更** | 项目负责人：改用用户名 + 密码，不用学号 |
| X6 | 天气摘要发送给模型 | design.md §「未决」（天气只展示、不发模型） | **与设计相反** | 与 PRD v2 / brief AC-2.1 一致 |
| X7 | 无 `activity` 表，无「解析→确认」两步 | design.md 数据模型与接口清单 | 结构简化 | 与 PRD v2 一致；R3、D8 |
| X8 | 待洗单列、用户主动选 | design.md §core（待洗可进候选） | **与设计相反** | 与 PRD v2 §3.2 一致（D6） |
| X9 | 不容器化 | brief NFR-1（容器部署验收） | 验收缺口 | AGENTS.md 第 41 行禁止第 14 周前生成 Dockerfile；本机未装 Docker |
| X10 | 活动只用固定标签 | brief AI-2/AC-2.4（自然语言活动解析） | 范围裁剪 | D8 |
| X11 | 越界 ID 整份拒绝，不展示「被拒候选」 | 无直接依据 | 严格化 | R2 |
| X12 | 单机单进程内存天气缓存 30 分钟 | 无直接依据 | 简化 | 两天 MVP；多进程部署需改为共享缓存 |

> **规则变更声明：** X1 与 PRD v2 §4.3 相反，是本项目负责人明确决定的规则变更。
> 验收报告必须逐字写出这一点，不得表述为「按 PRD 实现」。
> 同时，X1 使 PRD 的 AC-8（按 Event 统计）不再适用；本期以 §6 的验收用例替代。

---

## 5. AGENTS.md 过时课程作业规则的处理

### 5.1 现状

- `AGENTS.md` 与 `CLAUDE.md` **内容完全相同**，两者都会被加载为工作区指令。
- 第 3–12 行是 **week04 数据分析作业**规则（`stats.py`、`numbers.txt`、`CHANGELOG.md`、`bash weeks/week04/check.sh`、提交类型 `(stats)`），与 `project/` 无关。
- 第 14–17 行 Git 规矩、第 19–41 行结课项目与 Week 08 开发规矩，才是项目规则。
- 第 41 行「第 14 周前不得生成 Dockerfile 和 CI 配置」**仍然有效**，与 X9 一致。

### 5.2 本期处理（不修改文件）

依据「现有文档一律不修改」，本期**不编辑** `AGENTS.md` 与 `CLAUDE.md`，仅在此登记解释口径：

| AGENTS.md 段落 | 本期适用范围 |
|---|---|
| 数据约定（第 3–7 行，逗号小数 / WARN 行 / 退出码 2） | **仅 week04 作业**，不适用于 `project/` |
| 改动约定（第 9–12 行，只改 stats.py 与 CHANGELOG、跑 check.sh） | **仅 week04 作业**，不适用于 `project/` |
| Git 规矩（第 13–17 行） | **全局适用**：一次改动一提交；只 add 点名的文件；禁止 push / reset --hard / clean / checkout -- . / commit --amend |
| 结课项目约束（第 19–30 行） | **全局适用**（含候选 ID 约束、确认后写入、计划≠实际、失败保留输入） |
| Week 08 开发规矩（第 32–41 行） | **全局适用**（分层、依赖审批、日志、密钥、第 14 周前禁容器与 CI） |

**提交标题口径：** Git 规矩写的 `类型(stats):` 中 `(stats)` 是 week04 作业的 scope 示例。项目内 scope 指向实际模块，例如 `feat(api): …`、`fix(core): …`；类型仍只用 `feat / fix / docs / test`；每次提交保留一行正文说明原因。

### 5.3 建议的后续动作（需项目负责人批准，本期不做）

1. 把第 3–12 行迁出为 `weeks/week04/AGENTS.md`，根 `AGENTS.md` 只留项目规则与 Git 规矩；两份文件同步修改。
2. 或保留现状，长期接受「根指令里混有作业规则」，依赖本文件 §5.2 的解释。

> 本期结论：**不改文件、按 §5.2 解释执行**；若项目负责人选择动作 1，另行批准后执行。

---

## 6. 计数与状态规则（精确语义）

### 6.1 两套独立规则（R7）

**规则甲 — 每日有效事件上限**
- 计的是**事件条数**，不是衣物件数。
- 口径：同一 `user_id` + 同一**北京时间日期** + `status = confirmed` 的事件数 < 3。
- 第 4 条确认请求 → 409，提示「当天已确认 3 套穿搭」。
- 计划 Look（`outfit_plans`）**不占名额**、不计数。
- 撤销一条已确认事件后，当天有效数减 1，名额释放。

**规则乙 — 单件衣物穿着次数**
- `wear_days(garment) = count(distinct beijing_date)`，其中事件 `status = confirmed` 且事件包含该衣物。
- 同一件衣物同一天出现在 1–3 条有效事件中，只计 **1 次**。
- 同一条事件内重复出现同一衣物，只计 1 次（DB 唯一约束 `(event_id, garment_id)` 保证）。
- 次数**永远由事件重算**，不存增量计数器，不做 `+1 / -1`。

> 规则甲回答「今天还能记几套」，规则乙回答「这件衣服算穿了几次」。实现中不得用同一个查询或同一个函数承担两件事。

### 6.2 CPW

- 公式：`CPW = 已核对购买价格 ÷ wear_days(garment)`。
- 币种固定人民币，价格以 **分**（整数）存储；展示时 ÷100，保留 **2 位小数、四舍五入（ROUND_HALF_UP）**，用 `decimal.Decimal`，禁用浮点。
- 价格为 `NULL`、或 `wear_days = 0` → `cpw_status = "unavailable"`，附原因（`no_price` / `no_wear`），**不显示数值**。
- 撤销事件后 CPW 必须随之重算（因为次数是重算的，天然满足）。

### 6.3 WearEvent 生命周期

| 状态 | 计数 | 占名额 | 改衣物状态 |
|---|---|---|---|
| `draft` | 否 | 否 | 否 |
| `confirmed` | 是 | 是 | 是：置 `needs_wash`，写入本事件的 `wash_status_before`，衣物 `wash_state_version += 1` |
| `revoked` | 否 | 否 | 按 R4 协议检查其他有效事件后决定是否恢复（见下） |

#### 6.3.1 衣物状态恢复协议（state_version 与链起始状态）

**数据字段（`garments`）**
- `wash_status`：当前洗涤状态（`available` / `needs_wash`）。
- `wash_state_version`：整数，**只有状态实际发生变化时** +1。用户手动改洗涤状态、确认穿着置待洗、撤销恢复，都会使版本 +1。

**数据字段（`wear_event_items`，按事件记录）**
- `wash_status_before`：本事件置待洗之前该件衣物的状态。
- `wash_status_source_event`：触发本事件那一次状态写入的「起始事件」ID。
- `chain_version_baseline`：链建立后衣物的 `wash_state_version`（撤销时的版本比较基准）。
- 不变量：同一件衣物在其 needs_wash 链上，**所有已确认事件的这三个字段相同**（同一条链共享同一份起始状态、起始事件与版本基准）。

**确认穿着时（链的形成）**
1. 若衣物当前 `available`：本事件 `wash_status_before = available`、`wash_status_source_event = 本事件`，链基准 `chain_version_baseline = 置待洗后的 wash_state_version`；衣物置 `needs_wash`，版本 +1。
2. 若衣物已是 `needs_wash`（来自更早的未撤销事件）：本事件**沿用**其他有效事件记录的 `wash_status_before`、`wash_status_source_event` 与 `chain_version_baseline`，不重复改状态、不 +1。

由此保证：链的起点保存的是「最开始那次变为待洗之前」的真实状态，后续事件只是挂在同一条链上。

**撤销时（逐件处理，必须逐字对齐）**
```
for item in event.items:
    others = 该用户其他 status='confirmed' 且包含 item.garment_id 的事件
    if others 非空:
        # 仍有其他有效事件引用：不得提前恢复
        保持 needs_wash；不改状态、不改版本
    else:
        # 本件在链上已无有效事件
        if garment.wash_state_version == item.chain_version_baseline:
            garment.wash_status = item.wash_status_before   # 链起始状态
            garment.wash_state_version += 1
        else:
            # 用户在本链形成后手动改过状态（版本已变）
            不覆盖；保持当前值
```

> 版本比较口径：`chain_version_baseline` 是链建立后（置待洗后）的版本号。撤销时若当前版本仍等于它，说明期间没有任何后续状态写入 → 可以安全恢复；若不等，说明发生过用户手动修改 → 不得覆盖。

#### 6.3.2 必须覆盖的行为（原「连撤两条停在待洗」不再是可接受结果）

| # | 场景 | 期望结果 |
|---|---|---|
| 1 | **单事件撤销** | 衣物回到该事件发生前的原始状态（如 `available`），版本 +1 |
| 2 | **多事件撤销**（A、B 两事件都含同一件衣物） | 撤 A：衣物**仍是** `needs_wash`（B 有效）；撤 B：衣物回到**原始状态** `available`，不得停在待洗 |
| 3 | **用户手动修改后撤销** | 用户把衣物手动改回 `available`（或在待洗链外改状态）后撤销最后一个有效事件 → 状态保持用户改后的值，**不得被覆盖** |
| 4 | **重复撤销** | 对同一事件第二次撤销幂等：返回同一 `revoked` 事件，不改次数、不改衣物状态、版本不再变化 |

> 原版 §6.3「连撤两条可能停在待洗」的保守行为**作废**，改为本协议。撤销协议仍遵守「宁可多洗」原则：只要还有其他有效事件引用，就**绝不**提前恢复。

#### 6.3.3 与规则乙的一致性

穿着次数按事件重算（§6.1 规则乙）；撤销一条事件后次数自然减少，CPW 随之重算；衣物状态恢复只影响后续候选集（`needs_wash` 不进正常候选，D6），不影响历史次数。

### 6.4 日期与时间

- 所有「自然日」按**北京时间 UTC+8** 由服务端从 `created_at` 换算，不信任前端传值。
- 不实现多时区；用户设备时区不影响任何计数。

### 6.5 Look 合法结构与缺项说明（D15）

合法结构是 **OR** 关系，两条路线各自独立成立：

| 路线 | 构成 |
|---|---|
| 分体路线 | 上衣 + 下装 + 鞋 |
| 连衣裙路线 | 连衣裙 + 鞋（连衣裙替代上衣和下装） |

缺项提示口径（项目负责人 2026-12-10 确认）：

1. 分体路线完整时，**即使没有连衣裙，也不提示缺连衣裙**。
2. 连衣裙路线完整时，**即使没有上衣和下装，也不提示缺上衣/下装**。
3. 两条路线都不完整时，**分别**展示各路线需要补充的品类；不得把四个品类合并成同一组必需项。
4. 缺项由规则引擎在调用模型**之前**按候选集品类算出，不依赖模型输出（R3）。
5. 回归测试：`tests/test_core_looks.py` 中「分体完整不提示连衣裙」「连衣裙完整不提示上衣/下装」「两路都不完整分别列出」「空候选分别列出两路」。

#### 6.5.1 重复衣物与空结果（T2.5.3-R 定案，2026-12-10）

| 规则 | 口径 | 实现位置 |
|---|---|---|
| 同一套内重复 `garment_id` | **禁止**，抛 `duplicate_garment` | `core/looks.py::_check_structure`（既有） |
| 不同 Look 之间复用同一件衣物 | **允许**。三套是供用户选择的替代方案，共用一条裤子是正常的 | 无检查（`core.looks` 对各套独立校验） |
| 完全相同的两套 Look | **禁止**。按衣物集合比较，忽略顺序与 `reason`；只换理由不换衣物仍算重复 | `ai/compose.py::_check_distinct_looks`（Core 不做跨套比较，故在桥接层实现，未改 Core） |
| 空 `looks` 且候选组不出任何完整穿搭 | **合法空结果**：返回 `looks=()` + Core 算出的 `insufficient_note` | `ai/compose.py::compose_looks` |
| 空 `looks` 但候选够用 | **拒绝**，抛 `no_looks`（模型没干活） | `core/looks.py::parse_looks`（既有） |

> 空结果分支的判据完全来自 `core.looks.compute_insufficient_note()`：返回非 `None` 即表示两条路线都不完整。AI 层不自行计算品类缺口。

### 6.6 地点初始化与当前地点的并发规则（T5.1-R 定案，2026-12-11）

| 场景 | 口径 | 实现位置 |
|---|---|---|
| 用户首次创建有效地点 | **自动设为当前地点**（`is_current = true`） | `db/locations.py::create_location`（`is_current=None` 时按「该用户是否已有未删除地点」判定） |
| 已有地点后新建 | **不改变已有 current**，新地点为 `is_current = false` | 同上 |
| 已有地点但无 current（历史异常） | **不擅自自动修复**；后续新建地点也不会因为「没有 current」就抢占 | 判定依据是「是否已有地点」而非「是否已有 current」 |
| 地点重名 | **允许**，不加唯一约束 | 无额外实现（`locations` 表本来就没有名称唯一约束） |
| 切换 current | 只通过 `PUT /api/locations/{id}/current`；新建永不代表切换 | `api/locations.py::set_current` |
| 并发修改 current | 同一用户的创建、切换、软删除**串行化**：先取事务级 `pg_advisory_xact_lock(hash('ai-wardrobe:location-current:' || user_id))`，再在同一事务内清旧 current、置新 current | `db/locations.py::_lock_current_location` |
| 锁的选择依据 | 用事务级 advisory lock 而不是进程内 `threading.Lock`：多 worker / 多进程下只有数据库锁能保护；事务结束自动释放；键按用户区分，不同用户不被全局串行化 | 同上 |
| 唯一性兜底 | `locations_one_current_per_user` 部分唯一索引**保留**，不删除、不放宽 | `db/schema.sql`（既有） |
| 失败处理 | 任何异常都让整个事务回滚，旧的 current 保持原样；不靠宽泛捕获或无限重试掩盖竞争 | 事务由调用方（`api/deps.py::get_db`）统一提交/回滚 |

> 回归测试：`tests/test_db_locations.py`（D16 行为）、`tests/test_db_locations_concurrency.py`（真实多连接、`threading.Barrier` 制造并发）。

---

## 7. 模型调用的真实语义（R5）

| 项 | 规格 |
|---|---|
| 服务地址 | **课程提供的 OpenAI 兼容代理**，Base URL 取 `DEEPSEEK_BASE_URL`（形如 `http://<代理地址>:3000/v1`），请求拼接 `/chat/completions`。**禁止**请求 `https://api.deepseek.com` |
| 密钥 | 只从 `DEEPSEEK_API_KEY` 读取，仅放入 `Authorization: Bearer` 头；不打印、不写文件、不写日志、不写 `model_calls` |
| 模型名 | 只从 `DEEPSEEK_MODEL` 读取（当前值 `deepseek-v4.1-flash`），不得硬编码 |
| 协议 | HTTP POST `{DEEPSEEK_BASE_URL}/chat/completions`，OpenAI 兼容 JSON，`response_format={"type":"json_object"}` |
| 思考开关 | 请求体固定携带 `chat_template_kwargs: {"thinking": false}` |
| 环境变量缺失 | 启动/调用时抛明确错误（`SettingsError`），不猜测默认地址，不回退到任何公网地址 |
| 实现 | Python 标准库 `urllib.request`，**不新增 `openai` 依赖**；`timeout=15`（单次 socket 操作） |
| 重试 | 仅对超时、连接错误、HTTP 5xx、429 重试 **1 次**；两次尝试之间检查 `time.monotonic()`，累计超过 20 秒则不再重试 |
| 实际最坏耗时 | 约 2 × 15 秒 ≈ 30 秒；若上游「慢速滴流」，单次读取仍可能接近 15 秒，**端到端不保证 30 秒硬上限** |
| 前端「取消」 | 仅 `AbortController` 放弃本次 fetch 的读取。**服务端线程仍会跑完，上游请求不会被取消**；生成接口不写任何数据，故放弃无副作用 |
| 用户可见文案 | 「正在生成…（最多约 30 秒）」+「停止等待」按钮；按钮文案不得写「取消生成」 |
| 失败 | 超时/连接/5xx/429 → `ModelUnavailable` → API 502/503，页面提示「穿搭生成暂不可用，请重试或手动拼选」 |
| 输出不合格 | 整份拒绝（R2），502，**不落库、不展示** |

---

## 8. 隐私边界

### 8.1 发送给模型的内容（白名单）

- 场景标签、风格标签（用户填写）。
- 天气摘要：温度、体感温度、降水量、风速、天气代码、当日最高/最低、降水概率。
- 候选衣物：**内部 ID、类别、颜色、保暖等级、洗涤状态**。

> **关于 `wash_status`（T2.5.2-R 补充，2026-12-10）**：白名单新增洗涤状态，目的是让 AI 能识别哪些衣物处于待洗状态，从而遵守 D6 与 AC-3——「待洗衣物加入 Look 后必须持续显示待洗标记，AI 不得将其描述为干净或可直接穿着」。不发送该字段，模型无从区分待洗与可穿，该约束无法实现。此项**不扩大**其他模型可见字段：衣物名称、`user_id`、`location_id`、价格仍未发送。

**禁止发送：** 用户名、用户 ID、城市名、经纬度、地点名称、密码/令牌、其他用户的任何数据、数据库连接串。

### 8.2 写入 `model_calls` 表的内容（R9）

| 允许 | 禁止 |
|---|---|
| `feature`（如 `AI-2`）、模型名 | 完整提示词 |
| `elapsed_ms`、`ok` | 完整模型回复 |
| `error_type`、`http_status` | 衣物 ID 清单、衣物名称 |
| `prompt_tokens` / `completion_tokens`（若返回） | 用户名、城市名 |
| `summary`：候选数、场景数、有无天气（仅计数与布尔） | API 密钥 |

### 8.3 运行日志（`logs/app.log`）

- JSON 行：`ts, level, request_id, method, path_template, status, elapsed_ms, error_type`。
- 不记录请求体、响应体、Cookie、Authorization、查询字符串中的令牌。
- 异常堆栈中若出现密钥/连接串，必须脱敏后再写。

---

## 9. 验收与测试门槛

| 层 | 是否自动化 | 内容 |
|---|---|---|
| `core/` 纯函数 | 是 | 候选过滤、越界 ID、Look 结构、每日 3 条、按天去重、撤销、CPW |
| `api/` | 是 | 认证与会话、多用户隔离、越界 ID 整份拒绝、上限、幂等、并发确认 |
| `ai/` | 是（fake） | 超时、重试 1 次、JSON 解析失败、日志不含敏感字段 |
| DeepSeek 真实调用 | **否，手工 1 次** | 演示前用 `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` 指向课程代理执行，记录耗时与结果，写入验收报告；**在真实调用通过前不得宣称 AI 接入完成** |
| 前端 | 手工 | 五步主流程走查 + `npm run build` 通过 |

**所有用例在执行前标注「待执行」；只有真实执行通过后才可标「通过」。**
**禁止**把未执行的用例写成通过，禁止用主观推荐质量抵消硬规则失败。

---

## 10. 本期明确不做

AI 图像识别 · 身材照片 · 商品检索与购买建议 · 未拥有单品的任何展现 · 自然语言活动解析 · 长期偏好学习 · 多币种 · 规则降级 · 预置演示快照 · 容器与 CI · 多时区 · 天气共享缓存 · 移动端专门适配 · 邮件/推送通知。

---

## 11. 数据库：测试护栏、多用户完整性与迁移

### 11.1 测试库护栏（P0-1）

| 步骤 | 规则 |
|---|---|
| 1 | `TEST_DATABASE_URL` 必须存在 |
| 2 | 实际建立连接后执行 `select current_database()` |
| 3 | 库名必须严格等于 `ai_wardrobe_test` |
| 4 | 不符合时在**任何 `DROP` 之前**终止 |
| 5 | 保留 `TEST_DATABASE_URL` 与 `DATABASE_URL` 不同的检查（回环地址写法归一） |

第 3 步独立于 `DATABASE_URL` 是否存在：没有运行库变量时也不会跳过库名检查。
清理入口只有 `app.db.schema.reset_public_schema()`，它先验证库名再执行 DDL。

### 11.2 多用户关联完整性（P0-2）

父表补 `unique (user_id, id)`；子表一律用组合外键：

| 表 | 组合外键 |
|---|---|
| `garments` | `(user_id, location_id) → locations(user_id, id)` |
| `outfit_plans` | `(user_id, location_id) → locations(user_id, id)` |
| `outfit_plan_items` | `(user_id, plan_id) → outfit_plans(user_id, id)`、`(user_id, garment_id) → garments(user_id, id)` |
| `wear_event_items` | `(user_id, event_id) → wear_events(user_id, id)`、`(user_id, garment_id) → garments(user_id, id)` |

效果：数据库层面阻止用户 A 的计划/事件关联用户 B 的衣物或地点，不依赖应用层自觉。

### 11.3 `wash_status_source_event` 外键（P1-3）

该字段曾被误判为「会形成循环外键」。核实结论：**不存在循环**。两个列（`event_id`、`wash_status_source_event`）各自引用 `wear_events`，属于同一子表对同一父表的多重引用，PostgreSQL 完全支持。
现已添加 `(user_id, wash_status_source_event) → wear_events(user_id, id) ON DELETE RESTRICT`，并测试：不存在的来源事件被拒绝、跨用户来源事件被拒绝、被引用的事件不能删除。

### 11.4 初始化与迁移的边界（必须遵守）

- `python -m app init-db` 做两件事：执行 `schema.sql` 建表（全部 `if not exists`），以及在**安全条件**下建立迁移 baseline。它仍**不是数据库迁移工具**，不能表达「修改已有列/约束」。
- 任何 DDL 变更必须新增 `src/app/db/migrations/NNN_描述.sql`，用 `python -m app migrate` 执行；已应用版本记录在 `schema_migrations` 表，每个迁移单事务、失败整体回滚。
- 首个迁移 `001_multi_user_integrity.sql` 以非破坏方式升级旧结构（不删表、不删数据，只加列并从父表回填后再加约束）。
- 若旧数据本身违反新约束，迁移会失败并回滚，不会静默保留违规数据。
- **baseline 语义（T2.4-R 定案，2026-12-10）**：版本事实的唯一来源是 `discover_migrations()`，`schema.sql` 不包含任何版本字面量。`init-db` 在建表**之前**读取库状态再决定：

  | 库状态 | `init-db` 行为 |
  |---|---|
  | 真空库（无业务表、无版本记录） | 建立 baseline，记录当前全部迁移版本 |
  | 已有版本记录 | 只做一致性校验，**绝不补写**缺失版本 |
  | 有业务表但无版本记录 | 拒绝（`MigrationStateError`），需人工确认来源 |
  | 记录了未知版本 / 缺失中间版本 | 拒绝（`MigrationStateError`） |

  已有库的版本推进只能靠 `migrate` **真正执行**迁移，不能靠记录版本假装执行过。若版本记录与实际结构不一致，宁可拒绝也不能静默通过。

### 11.5 T2.1 审核定案（2026-12-10）

| # | 事项 | 最终决定 |
|---|---|---|
| 1 | 旧数据兼容 | **Fail Closed**：迁移发现跨用户脏数据时整体失败并回滚；**不**自动隔离、**不**新增异常数据表 |
| 2 | `outfit_plans` | **不增加 `adopted` 字段**；保存计划本身即代表用户已采纳。`wear_events.outfit_plan_id` 延后至 T2.5 API 设计时决定 |
| 3 | `db-check` 输出 | 保留 `host:port/dbname`；**严禁**输出密码、完整 DSN、API Key 与 Token |

### 11.6 T2.2 认证实现定案（2026-12-10）

本节只记录**已经实现并有自动化测试**的口径，不改变 R6 的任何安全要求。

| # | 事项 | 实现口径 |
|---|---|---|
| 1 | 密码 | PBKDF2-HMAC-SHA256、600000 次迭代、每用户独立 16 字节随机盐；验证走 `hmac.compare_digest`；用户不存在时也执行一次同等代价的哈希，避免用响应时间区分用户名是否存在 |
| 2 | 会话令牌 | 32 字节 `secrets.token_urlsafe`；库内只存 SHA-256（`sessions.token_hash`），明文只存在于 Cookie |
| 3 | 过期 | 7 天绝对过期；过期行在被出示时删除；`002_drop_session_expiry_check.sql` 删除「过期时间必须晚于创建时间」的 CHECK，使过期路径可测 |
| 4 | Session 轮换 | 注册与登录成功后，先删掉**当前浏览器**带来的旧会话，再签发新令牌；其他设备的会话不受影响（多设备登录，2026-12-10 负责人定案） |
| 5 | 登出 | 删除库内会话 **且** 清除浏览器 Cookie；只影响当前会话，其他设备继续有效；旧令牌重放返回 401 |
| 6 | Cookie | `session_token`：`HttpOnly; SameSite=Lax; Path=/`；`Secure` 仅由 `COOKIE_SECURE=1` 开启。`COOKIE_SECURE` 只接受 `0`/`1`（未设置视为 `0`），其他取值启动即报错（fail closed） |
| 7 | CSRF | 双提交 Cookie：`GET /api/auth/csrf` 下发非 HttpOnly 的 `csrf_token`（`SameSite=Lax`），所有 `POST/PUT/PATCH/DELETE` 必须在 `X-CSRF-Token` 头里回传同值；校验在**认证之前**的中间件里完成，跨站请求拿不到 401/403 差异来探测登录态 |
| 8 | 身份来源 | 只从服务端会话解析；请求体、查询参数里的 `user_id` / `id` 一律不参与身份判定（有专门回归测试） |
| 9 | 错误体 | 沿用 §5 固定集合，新增两个已登记代码：`username_taken`（409）、`csrf_failed`（403）；登录/CSRF 失败不透露哪一部分不匹配 |

---

## 12. 变更记录

- **1.0（2026-12-09）：** 依据阶段一评审 R1–R10 修订；确认 X1–X12 偏离；登记 AGENTS.md 处理口径；确定计数、CPW、模型超时、隐私四项精确语义。
- **1.1（2026-12-09）：** 按开工前要求重写撤销协议（MVD R4、§6.3）：引入 `wash_state_version`、链起始状态与 `chain_version_baseline`；作废「连撤两条可能停在待洗」的旧行为；新增 4 个强制测试（单事件、多事件、用户手动修改后、重复撤销）。
- **1.2（2026-12-10）：** 修正模型接入：确认使用课程提供的 OpenAI 兼容代理（Base URL `DEEPSEEK_BASE_URL`），**不再请求 `https://api.deepseek.com`**；D2 与 §7 同步改为三环境变量（`DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL`）、`chat_template_kwargs={"thinking": false}`、标准库 `urllib`、真实调用通过前不得宣称 AI 接入完成。原 PRD v2 未改动。
- **1.3（2026-12-10）：** 项目负责人确认 Look 合法结构为 **OR 路线**（§3.3）：分体路线「上衣+下装+鞋」与连衣裙路线「连衣裙+鞋」各自独立成立；连衣裙是替代路线、不是必需品类。分体路线完整时不提示缺连衣裙；连衣裙路线完整时不提示缺上衣/下装；两条都不完整时**分别**列出各路线缺项，不合并为四个必需品类。新增对应回归测试（`tests/test_core_looks.py`）。
- **1.4（2026-12-10）：** 按 T2.1 审核意见新增 §11：测试库库名护栏（P0-1）、组合外键保证多用户关联完整性（P0-2）、`wash_status_source_event` 外键与「不存在循环」的核实结论（P1-3）；明确 `init-db` 只是初始 Schema 的幂等初始化、后续 DDL 必须走版本化迁移（`python -m app migrate`）。运行库通过非破坏迁移升级，未修改任何正式数据。
- **1.5（2026-12-10）：** T2.1 最终审核通过，项目负责人对三个待决问题定案（§11.5）：①旧数据兼容采用 **Fail Closed**，迁移遇跨用户脏数据整体失败回滚，不自动隔离、不新增异常数据表；②`outfit_plans` **不增加 `adopted` 字段**（保存计划即代表用户已采纳），`wear_events.outfit_plan_id` 延后至 T2.5 决定；③`db-check` 保留 `host:port/dbname` 输出，但严禁输出密码、完整 DSN、API Key 与 Token。
- **1.6（2026-12-10）：** 新增 §11.6 T2.2 认证实现定案：密码与会话令牌参数、7 天绝对过期、注册/登录轮换会话、登出双失效、Cookie 属性与 `COOKIE_SECURE` 严格取值、双提交 CSRF（在认证前校验）、身份只取自服务端会话、新增 `username_taken` 与 `csrf_failed` 两个错误码。PRD v2、brief、design.md 与已审核的 core / 数据库规则均未改动。
- **1.7（2026-12-10）：** T2.2 审核收尾。①多设备 Session 定案：同一用户允许多个独立会话；注册/登录只轮换**当前浏览器**的会话，登出只失效当前会话，并新增 4 条多设备测试；②接口契约同步到 `mvp-two-day-plan.md` §5 / §5.1（先取 CSRF、写请求带 `X-CSRF-Token`、`username_taken` 与 `csrf_failed` 错误码）。
- **1.8（2026-12-10）：** T2.4-R 安全审查定案并同步 §11.4：`init-db` 的语义由「幂等初始化」扩展为「建表 + 受控 baseline」。版本事实唯一来源改为 `discover_migrations()`，`schema.sql` 不再播种版本；`init-db` 只在真空库建立 baseline，已有版本记录时只校验不补写，有业务表但无记录、或版本不一致时一律拒绝（`MigrationStateError`）。此条修正了 1.4 中「`init-db` 只是幂等初始化」的旧描述。其余 PRD、brief、design.md 与已审核规则均未改动。
- **1.9（2026-12-10）：** T2.5.2-R 协议一致性修订。①§8.1 白名单补充 `wash_status`，使 AI 能识别待洗状态以遵守 D6/AC-3，未扩大其他可见字段；②R3 补充「模型不输出 `insufficient_note`」，该字段完全由服务端规则引擎产生，模型擅自返回的同类字段一律忽略；③AI 输出协议收紧为 `looks[{garment_ids, reason}]`，`reason` 改为必需的非空字符串。
- **1.10（2026-12-10）：** T2.5.3-R 空结果与重复规则定案，见 §6.5.1：同套去重沿用 Core；跨套允许复用；完全相同的 Look 禁止凑数（在 `ai/compose.py` 实现，未改 Core）；空 `looks` 在候选不足时是合法空结果、候选够用时仍按 `no_looks` 拒绝。
- **1.11（2026-12-11）：** T5.1-R 地点规则收口，新增 D16 与 §6.6：①用户首次创建有效地点自动成为当前地点，之后创建不改变已有 current；已有地点但无 current 的历史异常不自动修复；②地点允许重名，不加唯一约束；③current 变更（创建/切换/软删除）统一走事务级、按用户区分的 advisory lock，与 `locations_one_current_per_user` 唯一索引共同保证并发下最多一个 current；④地点接口范围不变，仍只有 `GET/POST /api/locations` 与 `PUT /api/locations/{id}/current`，既有 `GET /{id}/weather` 未改。
