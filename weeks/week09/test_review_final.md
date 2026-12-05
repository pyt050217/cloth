# 第 9 周：系统测试审查 — 终轮（test_review_final.md）

本报告按 `docs/templates/test_review.md` 出具，是首轮（`test_review_1.md`）修订后的复审。审查人是另一审查会话（AI 代理），**只提供意见，不代替本人批准期望**。

## 被审版本与范围

| 项 | 值 |
|---|---|
| 被审代码与测试提交号 | `7b660ef`（tests）+ `58c20e1`（core 骨架/CLI），均在首轮被审内容之上；业务代码仍为 `NotImplementedError` 骨架 |
| 被审文档提交号 | `8389534`（test-plan 正式路径、模板、test-output、首轮/终轮报告） |
| 本报告新增/最终确定的提交 | 见第 7 节「提交与版本记录」 |
| 分支 | `week09-tests` |
| 被审工作区版本（test-plan） | sha256 `7d6374b6…5687`（891 行，`weeks/week09/` 与 `project/docs/` 一致） |
| 审查范围 | test-plan、Core 测试（7 文件）、CLI 测试、Core 占位实现（7 模块）、CLI 入口、PRD/Design、AI_USAGE/AGENTS、test-output.txt |
| 来源文档 | PRD `4197e86c…d372b`；brief `0e8b1719…8936e`；design `75516a3e…3cdff` |
| v0.1 Issue | #12（未改、未关闭） |
| 审查模板 | `docs/templates/test_review.md` `c927c41b…b7e96` |
| 原始输出 | `weeks/week09/test-output.txt`（347 行，2026-12-05 生成） |

> **版本说明（沿用模板第 7、8 行）：** 首轮在被审代码=HEAD `85e3c47`、文档未提交的状态下进行并如实记录。文件名要求先提交再复审：本轮之前，代码/测试/文档已分别提交为 `7b660ef`、`58c20e1`、`8389534`，本终轮即对上述已提交版本复审；本报告自身随后以单独文档提交落库（其提交号见第 7 节，提交后回填）。本报告**不虚构尚不存在的提交号**。

## 首轮问题的处置

| 编号 | 首轮状态 | 本轮处置 | 证据 |
|---|---|---|---|
| P-1 design 未同步接口决定 | 待确认 | **仍待本人决定**（不属代理可擅自修改范围；涉及设计文档，未动） | design.md 未改；test-plan §4 末项已标“待本人审定” |
| P-2 §4 人的审定记录为空 | 待确认 | **仍待本人填写**（不代填） | test-plan §4 保留“待本人审定” |
| P-3 §0.9 失效引用 | 问题 | **已订正** | §2 末段改为指向 §0.7/§0.8/§C.5；`grep '§0.9'` 仅命中订正说明本身 |
| P-4 基线提交号/复跑记录 | 问题 | **复跑记录已补**；基线提交号仍待本人审定 | §5.1 改为 2026-12-05 实际复跑表；§5.2 更新执行统计 |

## 审查表（终轮）

| # | 条目 | 通过/不通过/待确认 | 文件及行号 | 证据 | 修改建议 |
|---|---|---|---|---|---|
| 1 | 全系统 AC/AI/NFR 均有验证安排 | 通过 | test-plan §1.1–§1.6、§5.5 | 同首轮；未执行项均有阶段与方法 | — |
| 2 | 对照 design core/cli 两列与 Issue；真实 CLI，无越界命令 | 通过 | §2.2.2、§5.4；cli.py:53–100 | 仅 3 个只读子命令；W11/非 V1 命令已标注 | — |
| 3 | 用例来源可追踪，期望经人审定；决定已同步 brief/design | **待确认** | test-plan §4；design.md | 来源可追；但审定记录仍空、design 未同步（P-1/P-2 属本人事项） | 由本人审定并在需要时同步 design |
| 4 | 期望有独立依据 | 通过 | §3.4；test_core_wear_stats.py:57–69 等 | ≥5 条独立依据；C-23 手算、C-01 表逐列扣除 | — |
| 5 | Core ≥5、CLI ≥1 正常+1 错误 | 通过 | §5.2 | 23 Core 函数 + 7 CLI 函数 | — |
| 6 | 断言真实行为、错误路径查状态、无 mock 被测 | 通过 | 全 tests/ | 无 mock；Result 断言；CLI 通道/ID 断言 | — |
| 7 | 精确异常、无 skip/xfail、无 raises(Exception) | 通过 | 全 tests/ | 静态核对均无命中 | — |
| 8 | Core 无网络/DB/时钟依赖，样本稳定隔离 | 通过 | core/、各构造器 | core 仅标准库 import；固定时刻；内存样本 | — |
| 9 | 能收集、CLI 红非未知参数、冒烟/--help 可用 | 通过 | test-output §1–§6 | 50 collected；CLI 红为 AssertionError 且 `unrecognized arguments` 不在 stderr；3 smoke passed；--help 0 | — |
| 10 | 每条红对应未实现；test-output 与 §5 一致 | 通过 | test-output（347 行）；§5.1–§5.2 | 47 failed/3 passed；40 NotImplementedError + 7 AssertionError；与“50/40/7/3”吻合 | — |
| 11 | 审定后记基线提交号；实现阶段不擅改测试 | **待确认** | §4、§5.1 | 复跑已记；基线提交号与人工审定仍未填（本人事项） | 提交后回填 |
| 12 | 明确尚未证明什么 | 通过 | §3.5、§5.5；本报告结论 | DB/AI/API/页面/部署明确未验证 | — |

**终轮结论：9 通过 / 3 待确认 / 0 不通过。** 3 项待确认均属“须本人审定/决定”的事项（P-1 设计同步、P-2 审定记录、基线提交号），不属代理可擅自填充；**代码与测试层面无未解决问题**。

## 测试质量结论（与“是否变绿”分开报告）

- **测试质量：通过。** 用例可追溯、期望有独立依据、断言精确、无 mock/skip/xfail、Core 纯函数无外部依赖；CLI 用真实子进程与 `tmp_path` 隔离。
- **业务测试现状：按设计为 Red。** 47 条红全部归因“Core/CLI 业务函数未实现”（40 结构性 `NotImplementedError` + 7 业务断言 `AssertionError`），**不是测试写错、环境错误或 CLI 参数错误**。这是第 10 周的待实现基线，不记为失败。
- **已通过：** 3 条原有冒烟（保留未改）+ `--help`/`--version`/前端构建。

## 命令与证据（本次实际执行）

```
pytest --collect-only -q          → 50 tests collected, EXIT=0
pytest -q --tb=line               → 47 failed, 3 passed, 1 warning, EXIT=1（40 NIE + 7 Assertion）
pytest tests/test_smoke.py -q     → 3 passed, EXIT=0
python -m app --help / --version  → EXIT=0 / 0.1.0
npm run build (frontend)          → ✓ built, EXIT=0
```

静态核对：`core/` 仅标准库 import；`skip|xfail` 无；`pytest.raises` 无；两份 test-plan sha256 一致；模板两份 sha256 一致。

## 重申不对测试做的事（模板第 7 条）

未用 `skip`/`xfail` 隐藏未实现功能；未用 `raises(Exception)` 接受占位函数；未删除失败测试；未为转绿改业务规则或容差。

## 审查结束后的三个问题

> 状态：下列为**技术答复（代理据现有测试、PRD 与 test-plan 整理，待负责人确认）**，不代替负责人的主观评价与签字。原文「待本人填写」的确认标记保留在每问末尾。

1. 一条业务用例的期望由哪项独立依据确认？

   **技术答复：** 以 **C-01**（`tests/test_core_garments.py::test_missing_required_fields`）为例。期望 `missing == {category, wardrobe_location_id}` 由 PRD §6.1 `WardrobeItem` 字段表逐列读取得出（PRD.md:233–249）：必填「是」为 `item_id/user_id/wardrobe_location_id/name/category/status/confirmed/created_at/updated_at`，扣除系统生成项 `item_id/created_at/updated_at` 后，用户可提供的必填集为 `name/category/wardrobe_location_id/status/confirmed`；`photo` 不在表中且按 D4 非必填。输入缺 `category/wardrobe_location_id`，故期望该二元集合。**由表格逐项对照得出，未调用 `validate_garment`。** 另一例 C-23 由 §6.5 公式手算 300 ÷ 3 = 100（见 test-plan §3.4②）。两条都用「PRD 原文推导」而非被测函数输出作为期望来源。详见 test-plan §3.4①–⑤。**（待本人确认）**

2. 一条红怎样排除测试/环境/CLI 参数错误？

   **技术答复：** 以 **CLI-05**（`tests/test_cli.py::test_outfit_validate_rejects_out_of_set`）为代表：(a) `pytest --collect-only -q` 为 **50 collected、EXIT=0**，排除收集/导入/语法/fixture 错误；(b) 失败类型是 `AssertionError`（`returncode` 断言），非 `ImportError`/`TypeError`，排除测试自身缺陷；(c) stderr 为「错误: 子命令 outfit validate 尚未实现」，**显式排除** `unrecognized arguments`，且未出现用法错误（退出码 2）的形态，故 `--fixture`/`--fixture-user` 参数已按 §2.2.3 正确传入、参数解析正常；(d) 用例通过真实 `python -m app` 子进程与 `tmp_path` 夹具执行，不连 DB/网络；(e) `test_smoke.py` **3 passed** 证明环境正常。Core 的 40 条红同理为骨架 `NotImplementedError`，逐条定位到具体未实现函数（test-output.txt 已按用例记录）。**（待本人确认）**

3. 哪些 AC 还不能靠这批测试证明，后续在哪层/哪周？

   **技术答复：** 本批只覆盖 W10 Core 与 W10 只读 CLI，**不能证明**以下 AC，归属按 test-plan §5.2 分布表与 §5.5：
   - **W11 DB / Service**：事务原子性与并发上限（EVT-04）、回滚（EVT-14）、`(event_id,item_id)` 唯一、EVT-01（draft 不计数不改状态）、EVT-08（已确认 Event 禁止直接编辑，Service 层拒绝）、AUTH-3～AUTH-7（`ActorContext` 归属校验、拒绝零副作用、`--user-id` 不被接受）、`init-db`/`wear confirm`（CLI-07/08）。
   - **W12 AI / 编排**：天气附加角色（原 C-11）、候选 ID 遵循率、理由可追溯（S-02）、超时/降级（NFR-3/6）、发送边界（PRD §14）。
   - **W13 API**：身份隔离（T06/T07）、审批流（T13–T18）、天气降级（T09/10/19）、EVT-08 对外表现、状态码与幂等；**W13 页面**：8 状态、衣橱页、计划详情页、计划≠实际（S-04）。
   - **W13–W14 权限**：生产认证（登录/会话/令牌）；**W14–W15 部署/性能**：容器化、P95 ≤15s、持久化重启验证（NFR-2）。
   - **待口径决定**：C-25（CPW 精度/舍入/币种/折扣，Q-CPW-1/2/3/5）——未定前不写断言，不计入通过。
   本批的 3 passed 仅为原冒烟测试，**不得**据此宣称系统 AC 完成。**（待本人确认）**


## 对第 10 周交接

- 待变绿：`tests/` 中 47 条（对应 `core/` 7 模块 13 个函数 + `cli.py` 3 个处理函数）。
- 尚未验证：DB（事务/并发/授权 EVT-04/14/01/08）、AI、API、页面、部署（见 §5.5）。
- 阻塞项（本人）：P-1（design 同步）、P-2（审定记录）、基线提交号。

## 提交与版本记录

| 提交 | 类型 | 内容 |
|---|---|---|
| `154da5d` | docs(project) | AGENTS/PRD/brief/design/proposal/README 对齐 PRD V1 基线 |
| `7b660ef` | test(week09) | 47 条 Core/CLI 测试（W10 red 基线） |
| `58c20e1` | feat(backend) | 7 个 Core 骨架模块 + 3 个只读 CLI 子命令（均 NotImplementedError） |
| `8389534` | docs(week09) | test-plan 正式路径、模板、test-output、首轮/终轮审查 |
| `dc1c74d` | docs(week09) | ai-reading、PostgreSQL 记录、AI_USAGE |
| `fe5c6b6` | fix(week09) | AI_USAGE 行尾空白清理 |

> 分支 `week09-tests` → `main` 的 Draft PR 见交付报告（Refs #12，不使用 Closes）；未合并。
