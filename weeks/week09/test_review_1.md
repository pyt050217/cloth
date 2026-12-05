# 第 9 周：系统测试审查 — 首轮（test_review_1.md）

本报告按 `docs/templates/test_review.md` 逐条出具。审查人是另一审查会话（AI 代理），**只提供意见，不代替本人批准期望**。凡“待确认”项须由本人裁决。

## 被审版本与范围

| 项 | 值 |
|---|---|
| 被审提交号 `git rev-parse HEAD` | `85e3c47df3ebc12ba602c8bb08563ccc39a32cf2`（分支 `week09-tests`） |
| 工作区状态 | **有未提交改动**：测试计划正式路径同步、db-setup 复核、审查模板、本报告等（见文末“版本说明”）。按模板要求，未提交的改动**不冒称已审查提交内容**；下表中涉及这些文件的条目以“工作区内容 + 未提交”注明。 |
| 测试计划版本 | `weeks/week09/test-plan.md` 与 `project/docs/test-plan.md` 内容一致，sha256 `0ca3eb2d…1e5ea`（890 行） |
| 来源文档 | PRD `project/docs/PRD.md`（sha256 `4197e86c…d372b`）、brief（`0e8b1719…8936e`）、design（`75516a3e…3cdff`） |
| v0.1 Issue | #12（OPEN，未改、未关闭） |
| 审查模板 | `docs/templates/test_review.md`（sha256 `c927c41b…b7e96`，与 `student-templates/test_review.md` 一致） |
| 实际命令 | 见“命令与证据” |

## 审查表

| # | 条目 | 通过/不通过/待确认 | 文件及行号 | 证据 | 修改建议 |
|---|---|---|---|---|---|
| 1 | 全系统每项 AC、AI 功能、NFR 均有验证安排；暂不执行项有阶段/方法 | 通过 | test-plan §1.1–§1.6（test-plan.md:152–219）、§5.5（:703–713） | Must M-01～M-10 各行列“层/周次/状态”；Should S-01～S-04、Won't 反向守卫、AI 能力表（§1.4）、NFR 表（§1.5）、T/EVT 总映射（§1.6）齐全；未执行项均写明 W11/W12/W13/W14 | — |
| 2 | 本周测试对照 design 的 core/cli 两列及 v0.1 issue；用本项目模块和真实 CLI，无越界命令 | 通过 | test-plan §2.2.2（:367–374）、§5.4（:690–701）；cli.py:53–100 | 只注册 `garment check`/`candidate list`/`outfit validate`；`wear confirm`/`init-db` 标 W11，`location current` 标不属 V1（D7）；测试全走 `python -m app …` 子进程 | — |
| 3 | 用例来源可追踪，期望经人审定；新增行为/接口决定已同步 brief/design | **待确认** | test-plan §0.1–§0.8、§C.1–§C.5；brief/design 工作区改动 | 每条用例“需求/契约来源”列可追 PRD 编号；但 §4「人的审定记录」仍写“待审定”（test-plan.md:610–617），且 D1–D8/F-*/AUTH-*/F-CLI-* 只写在 test-plan，**未同步进 design.md**（design.md 仍是 97 行追溯稿，无 Core 模块/接口清单）。 | 见问题 P-1、P-2 |
| 4 | 期望有独立依据，不由被测函数生成 | 通过 | test-plan §3.4（:583–598）；test_core_wear_stats.py:57–69；test_core_garments.py:85–99 | ≥5 条详写独立依据（C-01/C-23/C-10/C-09/C-08）；C-23 用 PRD 公式手算 300÷3=100 再写 `Decimal("100")`；C-01 由 WardrobeItem 表逐列扣除系统字段得出 | — |
| 5 | Core 规则 ≥5 条有意义用例；v0.1 CLI ≥1 正常 +1 错误，覆盖对应 AC | 通过 | test-plan §5.2（:639–680）；tests/ 各文件 | W10 Core 23 个函数、CLI 7 个函数；Core 覆盖 M-01/03/04/05/08/09/10；CLI-01/03/06/09 正常、CLI-02/04/05 错误 | — |
| 6 | 断言检查真实目标行为；错误路径检查状态/数据；无 mock 被测对象 | 通过 | 全 tests/ | 无 mock；错误路径断言 Result 的 `ok is False`/`outcome`/精确集合；CLI 断言 returncode 类别 + 点名字段/ID + 通道分离 | — |
| 7 | 精确异常、合理容差；不用 `raises(Exception)` 接占位；无 skip/xfail | 通过 | test_core_wear_events.py:131–146；全 tests/ | `grep skip\|xfail` 无命中；`pytest.raises` 全文无（C-13 未知时区分支因异常类型未冻结而不写成 `raises(Exception)`）；C-24 显式断言不 `ZeroDivisionError`（到达断言即证明未抛） | — |
| 8 | Core 测试无真实网络/DB/时钟依赖；样本小而稳定，互不污染 | 通过 | 各 `_sample_items()`/`_event()` 构造器 | 样本为内存 dict；无 `datetime.now()`（C-13 用固定 UTC 时刻）；无 DB/网络 import；`core/` 无外部 import（见命令 §core-imports） | — |
| 9 | 测试能收集，无导入/语法/fixture 错误；CLI 红非未知参数/错误路径；冒烟/--help 可用 | 通过 | test-output.txt §1–§5 | `50 collected`（EXIT=0）；CLI 红为 `AssertionError: assert 1 == 0`，stderr 为“错误: 子命令 candidate list 尚未实现”，**已排除** `unrecognized arguments`；`test_smoke.py` 3 passed；`--help` EXIT=0 | — |
| 10 | 每条红有具体证据对应未实现行为；test-output 与 test-plan §5 数量/范围/退出码一致 | 通过 | test-output.txt（347 行）；test-plan §5.1–§5.2 | 全量 `47 failed, 3 passed`（EXIT=1）；归因 40 `NotImplementedError` + 7 `AssertionError`；与预期基线“50/40/7/3”完全吻合；test-output 记录 HEAD/bootstrap 与解释器 | — |
| 11 | 审定后记录基线提交号；实现阶段不擅改测试/数据/容差/收集配置 | **待确认** | test-plan §4（:610–617） | §4 六项均为“待审定/待记录”，尚缺“测试基线提交号”；另 **test-plan 正文 §2（:224）引用 `§0.9` 但全文无该节**（失效交叉引用，首轮发现，见 P-3） | 见 P-3、P-4 |
| 12 | 明确本批测试尚未证明什么；不把 Core 通过说成系统完成 | 通过 | test-plan §3.5（:600–606）、§5.5（:703–713）；本报告“结论” | 明确 DB 事务/并发/授权、AI、API、页面、部署未验证；CLI-07/08 标 W11 未实现 | — |

**首轮结果：9 通过 / 3 待确认 / 0 不通过。**

## 首轮发现的问题与修复建议（交本人裁决，代理不擅自改业务规则）

| 编号 | 级别 | 问题 | 涉及 | 建议 |
|---|---|---|---|---|
| P-1 | 文档同步 | D1–D8、F-1～F-6、AUTH-1～7、F-CLI-07/08 等已冻结的 Core/CLI 接口决定只存在于 test-plan，`design.md` 未记录 Core 模块职责、接口签名与数据模型（design.md 是需求追溯稿） | design.md；test-plan §2 | 由本人决定是否在本周把 §2.1/§2.2 的接口边界摘要补进 design.md；**不改动任何测试期望**。属 R-05 |
| P-2 | 人的审定 | test-plan §4「人的审定记录」六项为空（待审定） | test-plan.md:610–617 | 由本人填写采纳/不采纳意见与被审提交号；代理不代填 |
| P-3 | 失效引用 | test-plan §2 末段引用 `§0.9`，全文不存在该节 | test-plan.md:224 | **已在本工作区订正**为指向 §0.7/§0.8/§C.5 实体小节，并加订正说明；只改引用、不改冻结决定与用例数 |
| P-4 | 基线提交号 | test-plan §4 与 §5.1 尚缺“测试基线提交号”与本次复跑记录 | test-plan.md:610–680 | 本次已用 test-output.txt 记录实际复跑；提交后回填基线提交号 |

## 命令与证据（本次实际执行）

在 `project/backend/`，解释器 `/usr/bin/python3.12`（`.venv`）：

```
pytest --collect-only -q        → 50 tests collected, EXIT=0
pytest -q --tb=line             → 47 failed, 3 passed, 1 warning, EXIT=1
  └ NotImplementedError: 40   AssertionError: 7
pytest tests/test_smoke.py -q   → 3 passed, EXIT=0
python -m app --help            → EXIT=0（含 garment/candidate/outfit 子命令）
python -m app --version         → python -m app 0.1.0, EXIT=0
cd project/frontend && npm run build → ✓ built, EXIT=0
```

静态核对：

```
core-imports: grep -rnE '^(import|from)' src/app/core/ 仅 __future__/dataclasses/typing/datetime/decimal
skip-xfail:   grep -rn 'skip\|xfail' tests/ → 无
raises:       grep -rn 'pytest.raises' tests/ → 无
test-plan↔formal: sha256 一致（0ca3eb2d…1e5ea）
template↔formal:  sha256 一致（c927c41b…b7e96）
```

## 审查结束后的三个问题

> 状态：下列为**技术答复（代理据现有测试、PRD 与 test-plan 整理，待负责人确认）**，不代替负责人的主观评价与签字。原文「待本人填写」的确认标记保留在每问末尾。

1. 选一条业务用例：它的期望由哪项独立依据确认？

   **技术答复：** 以 **C-23**（`tests/test_core_wear_stats.py::test_cpw_normal`）为例。期望 `value == Decimal("100")` 来自两处 PRD 原文而非运行被测函数：PRD §6.5 公式「实际 CPW = 已核对的购买价格 / 有效 confirmed Event 穿着次数」（PRD.md:221），以及 EVT-12 夹具「300 CNY / 3 次 → 100 CNY/次」（PRD.md:579），手算 300 ÷ 3 = 100。夹具的 CNY 只用于构造输入，不写入期望（PRD 未规定默认币种，PRD.md:547），故断言只比数值、不校验币种。**未调用 `actual_cpw` 生成期望**。同类独立依据另有 4 条：C-01（由 PRD §6.1 `WardrobeItem` 字段表逐列扣除系统字段得出 `missing`）、C-10（由 §5.1 结构枚举人工穷举）、C-09（由 §4.3 + AGENTS.md Result 约定直接推出）、C-08（由 PRD 非空约束逐字段比对）。详见 test-plan §3.4①–⑤。**（待本人确认）**

2. 选一条红：证据怎样排除测试/环境/CLI 参数错误？

   **技术答复：** 以 **CLI-03**（`tests/test_cli.py::test_candidate_list_filters`）为例：(a) 全量 `pytest --collect-only -q` 为 **50 collected、EXIT=0**，排除收集/导入/语法/fixture 错误；(b) 失败类型是 `AssertionError: assert 1 == 0`（对 `returncode==0` 的断言），不是 `ImportError`/`TypeError`，排除测试自身写错；(c) stderr 为「错误: 子命令 candidate list 尚未实现」，**不含** `unrecognized arguments`，退出码为 1 而非用法错误 2，故参数可正常解析，排除 CLI 参数/用法错误；(d) 子进程通过真实 `python -m app` 与 `tmp_path` 夹具运行、不连 DB/网络；(e) 对照 `pytest tests/test_smoke.py -q` 为 **3 passed、EXIT=0**，证明解释器与 pytest 环境正常。Core 侧的红同理为骨架函数的 `NotImplementedError`，定位到具体未实现函数，而非测试或环境噪声。**（待本人确认）**

3. 哪些 AC 还不能靠这批测试证明，后续在哪层/哪周？

   **技术答复：** 本批只覆盖 W10 Core 纯规则与 W10 只读 CLI。**不能证明**、按 test-plan §5.5 转下层的包括：
   - **DB / Service（W11）**：事务原子性、并发上限（EVT-04）、事务回滚（EVT-14）、`(event_id,item_id)` 唯一约束、`create_wear_event_draft` 不计数不改状态（EVT-01）、已确认 Event 不允许直接编辑（EVT-08，Service 侧拒绝）、所有权校验与拒绝零副作用（AUTH-3～AUTH-7）、`init-db` 与 `wear confirm`（CLI-07/08）。
   - **AI / 编排（W12）**：天气附加角色（原 C-11）、候选 ID 遵循率、搭配理由可追溯、超时/降级、发送边界。
   - **API（W13）**：身份隔离（T06/T07）、审批流（T13–T18，含 T14/T15/T16/T17）、天气降级（T09/10/19）、EVT-08 的对外表现（无编辑端点、修改已确认 Event 被拒且零写入）、状态码与幂等。
   - **页面（W13）**：今日穿搭 8 状态、衣橱页、计划详情页（§3.4）、计划≠实际（S-04）。
   - **生产认证（W13–W14）**：登录/会话/令牌方案；**部署与性能（W14–W15）**：容器化、P95 ≤15s。
   - **仍待负责人口径决定**：C-25（CPW 精度/舍入/币种/折扣，Q-CPW-1/2/3/5），未定前不写断言、不计入通过。
   具体归属以 test-plan §5.2 分布表与 §5.5 为准。**（待本人确认）**


## 版本说明（不冒称已审提交内容）

本报告是在**被审代码=HEAD `85e3c47`、文档尚未提交**的工作区状态下出具并如实记录的首轮结论。之后文档与测试按“先提交再复审”分别提交（代码/测试 `7b660ef`+`58c20e1`、文档 `8389534`），终轮 `test_review_final.md` 即针对该已提交版本复审，结论未变（9 通过 / 3 待确认 / 0 不通过）。本报告不虚构尚不存在的提交号。
