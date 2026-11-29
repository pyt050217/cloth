# 潘雨彤｜PRD 第二轮复审

- 复审日期：2026-11-29
- 仓库：[pyt050217/aiae201-2023141210142](https://github.com/pyt050217/aiae201-2023141210142)
- 上次基线：`c047bde005842ad7250cf84053a85cc2341f5edc`（参考分 78/100，评审 PR #22 仍 OPEN、未回复）
- 本次基线：`85e3c47df3ebc12ba602c8bb08563ccc39a32cf2`
- 主评文档：[AI_Wardrobe_PRD_v2_draft.md:L1](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L1)（11-28 上传，650 行）；对照 [project/docs/brief.md:L1](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L1)（本期未改）与 [project/docs/design.md:L1](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L1)（11-26 新增）

## 复审口径与结论

本次为静态文档复审，按真实产品 MVP 标准检查需求能否作为开发与验收基线；未运行项目，不判断代码完成度。分数为参考分，不代表课程正式成绩。P0 为开发前应关闭的阻塞项，P1 为首版验收前应补齐，P2 为建议改进。文中规则与样例均为建议，未替作者决定需求，也不是已执行结果。

`git diff c047bde HEAD --stat` 显示 brief.md 无改动；需求修订全部落在仓库根目录新增的 `AI_Wardrobe_PRD_v2_draft.md`。该稿自述"Draft v2.0"、依据"并非完整的 Brief v0.5"的模板编写（L3–L8），而 AGENTS.md 仍规定"需求在 project/docs/brief.md"（[AGENTS.md:L20](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AGENTS.md#L20)）。同期生成的 design.md 又沿用第三套编号。

**79/100（上次 78）。** v2 草稿对 R1–R3 的业务规则给出了可实现的答案，质量提升明显；但它不在需求基线位置、与 brief 和 design 三方冲突，开发方无法判断以谁为准。**暂不能作为开发基线定稿**，合并为唯一基线后预计可到 85 分以上。

| 维度 | 上次 | 本次 | 变化依据 |
| --- | ---: | ---: | --- |
| 用户问题与价值证据 | 12/15 | 11/15 | v2 删去"用户与问题"一节，且仍无成功指标；证据缺口仅列为 OPEN-09 |
| MVP 范围与业务规则 | 16/20 | 18/20 | 状态枚举、候选集、完整 Look、Event 计数与更正规则已成文 |
| AI/工具职责与权限边界 | 17/20 | 17/20 | 能做/不能做/确认点清楚；但丢了数据发送边界与日志，天气是否发模型与 design 冲突 |
| 验收标准与异常恢复 | 15/20 | 17/20 | 16 条 GWT、超时取消、失败恢复；幂等键与 Event 对待洗状态的影响未定义 |
| 数据、性能与交付可行性 | 11/15 | 12/15 | 上传限制、时限、缓存、照片生命周期已冻结；15 天计划与课程周次、本地模型能力未核对 |
| 文档一致性与可维护性 | 7/10 | 4/10 | 草稿放根目录、brief 未更新、design 引用另一套编号，三份文档互相冲突 |
| **合计** | **78/100** | **79/100** | 内容加分被一致性扣分抵消 |

## 上次意见处理情况

链接均指向本次基线 `85e3c47` 的永久链接。

| 编号 | 状态 | 证据 | 说明 |
| --- | --- | --- | --- |
| R1 筛选与完整 Look 规则 | 已关闭（仅草稿内） | [v2:L134](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L134)、[v2:L161](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L161)、[v2:L180](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L180) | 字段枚举、四条件候选集、待洗特殊备选集、两种最低品类组合和服务端逐 ID 校验都已写明；但 [brief:L462](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L462)–L463 仍列为未决，[design:L14](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L14) 仍按"待洗可进候选"设计（见 N1、N2） |
| R2 Event 去重、更正与 CPW | 部分处理 | [v2:L222](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L222)、[v2:L245](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L245)、[v2:L262](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L262)、[v2:L273](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L273)、[v2:L294](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L294) | 按 Event 计数、同日语义、撤销后重建、事务一致、币种隔离已定；幂等键形式未定义，时区归属与金额精度仍为 OPEN-01/02（[v2:L599](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L599)），确认/撤销对待洗状态的影响未写（见 N4） |
| R3 资料偏好与长期记忆分界 | 已关闭（仅草稿内） | [v2:L201](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L201)、[v2:L209](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L209)、[v2:L427](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L427) | "可持久化 / 不自动持久化"两张清单加 AC-15，NFR-2/8 口径一致 |
| R4 推荐质量与图片匹配夹具 | 部分处理 | [v2:L562](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L562)、[v2:L578](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L578) | 固定衣橱的覆盖类型和"硬规则全部通过"门槛已有；但只有类型清单，没有具体衣物、输入与预期输出，实际穿搭照片匹配没有夹具 |
| R5 三周计划、性能与图片生命周期 | 部分处理 | [v2:L462](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L462)、[v2:L474](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L474)、[v2:L495](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L495)、[v2:L503](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L503)、[v2:L535](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L535) | 上传限制、四项时限与取消、30 分钟天气缓存、90 天照片保留和五个交付单元已冻结；但交付单元未映射到具体 AC，与 design 的周次冲突（见 N5）；[brief:L503](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L503) 仍写"0.4"，[brief:L442](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L442) 仍有"图像生成请求、语音原音"残留 |

计数：已关闭 2（R1、R3，均只在草稿内关闭），部分处理 3（R2、R4、R5），未处理 0。PR #22 未逐条回复；v2 自己也把"完成 R1–R5 评审回复"列为未完成（[v2:L650](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L650)）。

## 已有改进

- 规则写到可直接编码：四条件候选集、待洗特殊备选集、"连衣裙替代上衣+下装"、按 Event 计数、"撤销后重建、不允许直接编辑"。
- 第一次给出可验收的数字：10 MB / 1–5 张 / 1–3 张、30 s 与 45 s 时限、30 分钟缓存、90 天保留，并把未冻结的 90 秒和 30 天明确标为待确认。
- 区分"已确认 / 建议 / 待确认 / 已执行"（L31、L333、L583），OPEN-01 至 OPEN-09 汇总了剩余待决项，诚实度好。

## 新意见

### N1 · P0 · 确定唯一需求基线，把 v2 并入 project/docs

原文定位：[v2:L3](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L3)、[v2:L6](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L6)、[v2:L614](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L614)；[AGENTS.md:L20](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AGENTS.md#L20)、[AGENTS.md:L27](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AGENTS.md#L27)。

问题与影响：v2 放在仓库根目录、标 Draft、经网页上传提交，且自述并非基于 brief v0.5 全文；brief 本期未改，未决 5/6/8 仍开着。AGENTS.md 让代理只读 brief，因此按现状开发会继续沿用旧的、待定的规则，v2 的决策不会生效。

建议修改：明确 v2 是替换还是修订 brief。推荐把 v2 内容与 brief v0.5 逐段对照合并为 `project/docs/brief.md` v0.6（或改名 prd.md 并同步修改 AGENTS.md 与 project/README.md），删除或归档根目录草稿；在变更记录写明每条 R 的决定，关闭 brief 中已决的未决项，状态改为"基线"。

### N2 · P0 · design.md 引用的编号和规则与两份需求都不一致

原文定位：[design:L3](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L3)、[design:L14](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L14)、[design:L64](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L64)、[design:L74](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L74)；对照 [brief:L366](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L366)、[brief:L383](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L383)、[v2:L80](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L80)、[v2:L170](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L170)。

问题与影响：design 自称"每一项都指回 brief"，但其 AI-1 是"活动解析"、US-4 是"管理并切换衣橱地点"，而 brief 的 AI-1 是图像理解、US-4 是实际穿着与 CPW；design 让待洗衣物进入候选，v2 要求待洗进特殊备选集；design 不向模型发送天气，brief AI-2 与 v2 US-2 都把天气作为生成输入。按 design 开发出来的东西将无法通过 v2 的 AC-3 和 AC-4。另外 design 没有商品搜索、照片匹配和 Event 撤销的模块或接口。

建议修改：基线冻结后重做 design 的追溯：每个模块和接口改用基线编号，补齐 US-3 商品评估、实际穿搭照片匹配、Event 撤销/每日上限的接口和表（含 `event_id`、状态、幂等键）；把"天气是否发给模型"作为一条需求决定写回基线，而不是留在 design 的未决里（[design:L81](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L81)）。

### N3 · P1 · v2 丢失了 brief 中仍然有效的需求，且复用编号改变了含义

原文定位：[v2:L441](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L441)、[v2:L460](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L460)；对照 [brief:L438](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L438)、[brief:L442](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L442)、[brief:L283](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L283)。

问题与影响：brief 的 NFR-4 数据发送边界、NFR-5 日志、AC-1.4 身材照片识别以及"用户与问题"一节在 v2 中没有对应内容；v2 的 NFR-4 变成"图片上传限制"，AC 也从 AC-x.y 改成 AC-1…16。ADR 与 design 正是依据 brief NFR-3/4 选了本地模型，编号漂移会让这些决定失去依据。

建议修改：合并时加一张新旧编号对照表（brief 编号 → 新编号 / 已删除及原因）；保留数据发送边界和日志两条 NFR；身材照片识别要么明确保留在 MVP 并写 AC，要么写入"不做"。

### N4 · P1 · 补齐 Event 的幂等键与待洗状态联动规则

原文定位：[v2:L272](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L272)–L279、[v2:L236](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L236)；对照 [brief:L153](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L153)。

问题与影响：v2 要求确认"具有幂等性"，但没说用什么判断"同一请求"；brief 规定确认后更新待洗状态，v2 的 Event 章节完全没提，撤销后衣物是否恢复为干净也没定义，会直接影响下一次候选集。每日 3 条上限没有写依据。

建议修改：规定 Event 先以 `draft` 创建，确认请求以 `event_id` 作幂等键（`confirmed` 状态再次确认直接返回原结果）；确认时把清单衣物置为 `dirty`；撤销时只在衣物此后没有被手动改过洗涤状态的情况下恢复为 `clean`，其他情况保持不变并提示。补一句 3 条上限的理由（如防误操作刷次数）。

### N5 · P1 · 交付计划与课程周次、本地模型能力对齐

原文定位：[v2:L530](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L530)–L547、[v2:L474](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L474)–L479、[v2:L100](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L100)；对照 [design:L66](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/design.md#L66)、[ADR-0002:L35](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/adr/0002-model-service.md#L35)。

问题与影响：v2 在 Day 1–3 就做衣物图片识别，design 却安排 v0.1 只做 core+cli、第 12 周才接 AI；ADR-0002 选的是本地/离线模型，只考虑了文本任务，没评估衣物识别和照片匹配能否在 30/45 秒内完成。商品"有限可核验来源"仍没有指定任何来源。这几项任何一项落空，Iteration 2–4 都会顺延。

建议修改：交付单元写成具体日期或课程周，并标出各自对应的 AC；在 Iteration 1 前加一个 1 天的模型验证，用固定衣橱的 10 张图测识别准确与耗时，不达标就先用手动录入兜底，并按 ADR-0002 的回退条件切换；商品来源首版直接定为"只生成搜索关键词"，与 brief L251–L253 的削减顺序一致。

### N6 · P2 · 补 2–3 个可量化的 MVP 成功指标

原文定位：[v2:L617](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/AI_Wardrobe_PRD_v2_draft.md#L617)；对照 [brief:L52](https://github.com/pyt050217/aiae201-2023141210142/blob/85e3c47df3ebc12ba602c8bb08563ccc39a32cf2/project/docs/brief.md#L52)。

问题与影响：v2 只有工程门槛，没有产品成功的定义；用户证据仍停留在"问题假设"。演示时只能证明"功能能跑"，不能证明"值得做"。

建议修改：例如"5 名测试用户各录入 ≥10 件衣物后，生成的 Look 中被采纳为计划的比例 ≥ 50%""从打开到保存计划 Look 的中位时长 ≤ 3 分钟""连续 7 天内至少确认 3 次实际穿着的用户占比"；写明测试人数与时间，放在 Iteration 5。

## 建议补充的验收样例（待执行，未运行）

1. **Event 幂等与待洗联动**：Given 草稿 Event E 含衣物 A、B，A 当前穿着 2 次且为 `clean`；When 以同一 `event_id` 连续提交两次确认；Then 只存在一条 `confirmed` 的 E，A 的次数为 3，A、B 均为 `dirty`；When 连续提交两次撤销；Then A 的次数回到 2，E 为 `revoked`，当日有效 Event 数只减 1。
2. **每日上限并发**：Given 用户当天（本地日期）已有 2 条有效 Event；When 两个新建并确认请求同时到达；Then 恰好一条成功，另一条返回"已达当日上限"；撤销任一条后可再新建。
3. **待洗特殊备选集**：Given 当前地点有干净上衣 T1、待洗上衣 T2、干净下装 B、干净鞋 S，其他地点有鞋 S2；When 模型返回 {T2, B, S2}；Then 服务端拒绝 T2（用户未主动选择）和 S2（其他地点），结果中不展示二者为已有衣物；When 用户主动加入 T2；Then Look 为 {T2, B, S} 且 T2 持续显示"待洗"。

## 复审条件

1. 关闭 N1、N2：仓库内只保留一份需求基线（位于 project/docs，AGENTS.md 指向它），design 按该基线重新追溯，三份文档对待洗、天气、编号三处口径一致。
2. 在 PR #22 中逐条回复 R1–R5 与 N1–N6：已决的给修订位置，仍待定的（OPEN-01/02/04/05）给负责人和决定时间。
3. 实际执行的测试结果另存，不把本文样例或 v2 第 6 节的 AC 标为"已通过"。
