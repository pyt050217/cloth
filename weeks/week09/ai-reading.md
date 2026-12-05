# 第 9 周操作解读

> 模板要求记录“人实际作出的判断”。本文件按 `weeks/week09/student-templates/ai-reading-template.md` 的六个小标题整理。
> **凡标【待本人确认】或【待本人填写】的地方，都是需要你本人核对/补全的，代理没有替你编造。**
> 可核实的事实（提交号、命令结果、用例编号）直接引用证据；无法核实的（逐字提示词、模型名）已注明来源或标“待核实”。

## 1. 委派任务与工具

### 1.1 工具

- **工具**：Claude Code（AI 代理，命令行）。
- **模型名**：【待本人确认】本会话环境显示为 `deepseek-v4.1-flash`；第 8 周记录用的是 `DeepSeek v4 Pro`。第 9 周实际会话所用模型请以你本人会话界面为准，此处不代为确定。

### 1.2 三次核心委派（任务概要，非逐字引用）

> 说明：逐字提示词无法从本仓库取得；以下依据本仓库可核实的产出（`test-plan.md`、`tests/`、`test_review_*.md`）与课程模板反推任务边界，**非逐字引用**。

| 阶段 | 交给代理做什么 | 产出证据 |
|---|---|---|
| ① 测试计划 | 按 AGENTS.md Week09 与 PRD 起草全系统测试计划；Core/CLI 用例要有独立依据；未定项标“待确认”而不写成断言 | `weeks/week09/test-plan.md`（891 行） |
| ② 生成测试 | 按计划把用例落成 pytest 测试，不实现业务代码（保留 `NotImplementedError`），CLI 用真实子进程 | `project/backend/tests/`（8 文件，50 实例） |
| ③ 审查与收尾 | 按 `test_review.md` 出首轮/终轮审查；同步正式路径文档；复核 PostgreSQL 记录 | `test_review_1.md`、`test_review_final.md`、`docs/test-plan.md` |

### 1.3 会话/日志位置

【待本人填写】本仓库内可引用的证据：`weeks/week09/test-plan.md`、`tests/`、`test-output.txt`、`pg_setup.log`、`test_review_1.md`、`test_review_final.md`。具体对话记录位置请按你的工具说明补上。

## 2. 我确认的场景与期望

下面两条是典型用例，独立依据都可在 PRD 原文核对，不由被测函数生成。

### 2.1 C-23 实际 CPW（`tests/test_core_wear_stats.py`）

- **场景**：已核对价格 300、有效 confirmed Event 3 次，求单件 CPW。
- **独立依据**：PRD.md:221 公式“实际 CPW = 已核对的购买价格 / 有效 confirmed Event 穿着次数”；PRD.md:579 EVT-12 夹具“300 / 3 次”。**手算 300 ÷ 3 = 100**，再写成 `Decimal("100")`。
- **为什么重要**：CPW 是 V1 Must（M-10），错误的口径会直接误导“值不值得买”。测试只断言**数值**，不绑死小数位/舍入/币种（那些是 `[待用户确认]`），所以它证明的是“公式对”，不是“展示格式对”。

### 2.2 C-01 衣物最低字段（`tests/test_core_garments.py:85`）

- **场景**：录入一件缺 `category`、`wardrobe_location_id` 的衣物。
- **独立依据**：PRD.md:233 `WardrobeItem` 字段表逐列——必填=是的列，扣掉系统生成的 `item_id/created_at/updated_at`，得用户可填必填集 `name/category/wardrobe_location_id/status/confirmed`；`photo` 不在表内（D4）。
- **为什么重要**：这是候选集的入口门槛（M-03）。门槛错了，后面所有候选/穿搭都会带脏数据。

## 3. 我作出的决定

以下为已落在 `test-plan.md` 的冻结决定（§0.5–§0.8、§C.4–§C.5）。**这些决定是否确由你本人拍板，请逐条打勾确认**；代理只把它们整理成文。

| 编号 | 决定 | 影响 | 本人确认 |
|---|---|---|---|
| D1 | Event 日期按本次所选城市时区归属 | C-13 | 【待本人确认】 |
| D2 | 每用户每本地日期最多 3 条 confirmed；撤销释放名额 | C-16/C-17 | 【待本人确认】 |
| D4 | 照片不属 V1 必填 | C-01/C-02 | 【待本人确认】 |
| D5 | “最多三套 Look”不作 V1 规则 | 删除该用例 | 【待本人确认】 |
| D6 | 无独立 Activity 实体，活动为请求文本 | C-08 | 【待本人确认】 |
| D7 | 地点只做“选已有+校验”，不做管理 | C-12 | 【待本人确认】 |
| F-1～F-3 | `missing`/`supplement_flags` 为 `frozenset`；`deleted_at` 不纳入 | C-01/C-02 | 【待本人确认】 |
| F-4 | C-22（直接编辑已确认 Event）移出 W10 Core | 用例数 33→调整 | 【待本人确认】 |
| F-5 | `draft` 允许撤销，返回结构未冻结 | 无 W10 用例 | 【待本人确认】 |
| AUTH-1～7 | Core 不做认证；`--user-id` 不得作身份；越权拒绝零写入 | CLI-07 设计 | 【待本人确认】 |
| F-CLI-07/08 | 夹具 `current_location_id` 决定地点；不跨地点合并 | CLI-05/06/09 | 【待本人确认】 |

> 另：CPW 精度/舍入/币种/折扣（Q-CPW-1/2/3/5）**尚未决定**，测试因此不写断言（C-25 无测试路径）。若你要决定，请在 `test-plan.md` §2.3 关闭对应 Q 项，再让代理补 C-25。

## 4. 测试审定过程

- **草稿提交号**：**待记录**（本批测试与文档在工作区整理，尚未提交；被审代码基线 = HEAD `85e3c47`）。
- **首轮审查**：`weeks/week09/test_review_1.md` — 9 通过 / 3 待确认 / 0 不通过；发现 P-1（design 未同步）、P-2（审定记录空）、P-3（§0.9 失效引用）、P-4（基线记录）。
- **修订**：P-3 已订正（只改引用不改契约）；P-4 已补实际复跑；P-1/P-2 属本人事项，保留待确认。
- **终轮审查**：`weeks/week09/test_review_final.md` — 9 通过 / 3 待确认 / 0 不通过；代码/测试未改，文档已复审。
- **采纳 / 不采纳**：【待本人填写】——请在终轮报告“驳回/采纳”处记录你的判断与理由。
- **修改 diff**：见 `git diff weeks/week09/test-plan.md`（§2 引用订正、§4/§5.1/§5.2 执行记录）。

## 5. 本人运行与判断

引用 `weeks/week09/test-output.txt`（2026-12-05 实际复跑，347 行）：

| 命令 | 真实结果 | 退出码 |
|---|---|---|
| `pytest --collect-only -q` | 50 collected | 0 |
| `pytest -q` | 47 failed, 3 passed（40 NotImplementedError + 7 AssertionError） | 1 |
| `pytest tests/test_smoke.py -q` | 3 passed | 0 |
| `python -m app --help` / `--version` | 正常 / 0.1.0 | 0 |
| `npm run build` | ✓ built | 0 |

**红的原因（已排除测试/环境/参数错误）**：

- 40 条 Core：traceback 落在 `src/app/core/*.py` 的 `raise NotImplementedError`，是“业务函数未实现”。
- 7 条 CLI：`AssertionError: assert 1 == 0`，stderr 为“错误: 子命令 … 尚未实现”，且 `unrecognized arguments` **不在** stderr——说明不是 argparse 未知参数噪声。

**尚未排除的不确定性**：【待本人确认】PostgreSQL 的 TCP 成功登录，服务端日志只记录到失败尝试（见 `db-setup.txt` 第 5 节）；请你复跑一次验证命令把“本人声明”升级为“已复核”。

## 6. 交给下周的任务

- **待变绿**：`tests/` 47 条红 → 对应 `core/` 7 模块 13 个函数（`garments/candidates/requests/outfits/locations/wear_events/wear_stats`）+ `cli.py` 3 个处理函数。完成标准 = 对应测试转绿。
- **尚未验证的层**（test-plan §5.5）：DB 事务/并发/授权（EVT-04/14/01/08、CLI-07/08）、AI（天气附加角色原 C-11）、API、页面、部署。
- **WP10 前须本人关闭**：P-1（design 是否同步）、P-2（审定记录）、测试基线提交号、Q-CPW 各项。

## 审查结束后的三个问题（本人回答）

1. 选一条业务用例：期望由哪项独立依据确认？**【待本人填写】**
2. 选一条红：证据怎样排除测试/环境/CLI 参数错误？**【待本人填写】**
3. 哪些 AC 还不能靠这批测试证明，后续在哪层/哪周？**【待本人填写】**

> 提示（供参考，不作为已答）：问题 2 可用 CLI-03 的证据——失败是 `returncode==0` 断言，stderr 是“子命令尚未实现”而非 `unrecognized arguments`；问题 3 见 test-plan §5.5。
