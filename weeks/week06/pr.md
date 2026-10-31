\# Week 06 — Issue, Pull Request and Code Review



\## 1. Task Background



本次任务通过 GitHub Issue、功能分支和 Pull Request 完成一次 AI-assisted software development workflow（AI 辅助软件开发流程）。



任务目标是在已有的 `weeks/week04/stats.py` 中增加 `--median` 参数，使程序能够计算并输出数据的中位数，同时保留原有功能。



\### GitHub Issue



\- Issue: \[Add --median option to stats.py #1](https://github.com/pyt050217/aiae201-2023141210142/issues/1)

\- Issue number: #1

\- Target file: `weeks/week04/stats.py`



主要要求：



1\. 保留原有 mean、sample variance、`--json` 和 `--precision` 功能。

2\. 使用 `--median` 时，在普通文本输出中增加 median。

3\. 与 `--json` 一起使用时，在 JSON 对象中增加 median 字段。

4\. 支持奇数和偶数个有效数据。

5\. 保持原有非法输入和空数据处理行为。

6\. 更新 `weeks/week04/CHANGELOG.md`。



\## 2. Create a Feature Branch



从 `main` 创建独立功能分支：



```bash

git switch main

git switch -c issue-1-add-median

```



分支名称：



`issue-1-add-median`



这样可以将功能开发与主分支隔离，避免直接修改稳定版本。



\## 3. AI-assisted Implementation



使用 Claude Code 辅助完成代码分析和实现。



首先分析现有代码，明确以下内容：



\- `load(path)`：读取和解析数据。

\- `mean(xs)`：计算算术平均值。

\- `variance(xs)`：计算样本方差。

\- `argparse`：处理命令行参数。

\- 文本输出和 JSON 输出的实现位置。



随后制定修改计划，并在确认后实施。



\### Implementation



在 `stats.py` 中：



1\. 新增 `median(xs)` 函数。

2\. 使用 `--median` 作为可选参数。

3\. 在文本输出中按指定精度追加 median。

4\. 在 JSON 输出中按需增加 median 字段。

5\. 不使用 `--median` 时，保持原有输出不变。



同时在 `CHANGELOG.md` 中记录新增功能。



\### Testing



完成以下测试：



| 测试场景 | 预期结果 |

|---|---|

| 奇数个数据 | 取排序后的中间值 |

| 偶数个数据 | 取中间两个数的平均值 |

| `--json --median` | JSON 中包含 median 字段 |

| 仅 `--json` | 不增加 median 字段 |

| `--precision 1` | median 遵循指定精度 |

| 不指定 `--median` | 原有输出保持不变 |



原有第 4 周检查：



```bash

bash weeks/week04/check.sh

```



结果：通过 6/6，PASS。



\## 4. First Commit and Pull Request



完成初次实现并检查 diff 后，只暂存两个允许修改的文件：



```bash

git add weeks/week04/stats.py weeks/week04/CHANGELOG.md

git diff --cached --check

git diff --cached --stat

```



第一次提交：



```text

3aa3800 feat: add median option (#1)

```



随后推送功能分支：



```bash

git push -u origin issue-1-add-median

```



创建 GitHub Pull Request：



\- PR: \[#2](https://github.com/pyt050217/aiae201-2023141210142/pull/2)

\- Source branch: `issue-1-add-median`

\- Target branch: `main`



\## 5. Code Review and Revision



在代码评审过程中，发现 `median(xs)` 对空列表没有明确的错误处理。



虽然命令行程序在调用 median 前已经检查空数据，但作为一个可复用函数，直接接收空列表时仍可能产生不够明确的异常。



因此增加了显式检查：



```python

def median(xs):

&#x20;   if not xs:

&#x20;       raise ValueError("median() 需要至少一个数据")

```



选择 `ValueError`，使错误能够明确表达输入数据不满足函数要求。



同时在 CHANGELOG 中记录这项修正。



\### Second Commit



```text

3cd586b fix: handle empty median input (#1)

```



提交说明中解释了修改理由，并保留了第一次功能提交。



再次推送：



```bash

git push origin issue-1-add-median

```



PR 自动包含第二次提交，无须重新创建 PR。



\## 6. Final Verification



第二次修改后重新测试：



\- 空列表：抛出 `ValueError`。

\- 奇数列表 `\[1, 3, 2]`：返回 `2`。

\- 偶数列表 `\[1, 2, 3, 4]`：返回 `2.5`。

\- 单元素列表 `\[3.5]`：返回 `3.5`。

\- 奇数和偶数数据的命令行测试均通过。

\- JSON 输出测试通过。

\- `--precision` 组合测试通过。

\- 第 4 周原有检查通过 6/6。



\## 7. Merge Pull Request



在 GitHub 上通过 Create a merge commit 方式合并 PR #2。



合并记录：



```text

f993585 Merge pull request #2 from pyt050217/issue-1-add-median

```



合并后，远程 `main` 包含两次功能分支提交及合并提交。



之后同步本地 `main`：



```bash

git fetch origin

git switch main

git merge origin/main

```



删除已经合并的本地功能分支：



```bash

git branch -d issue-1-add-median

```



\## 8. Final Check



使用课程提供的检查脚本：



```bash

bash weeks/week06/check\_pr.sh 1

```



最终结果：



```text

✓ 1 本地 main 和 GitHub 上的 main 一致

✓ 2 PR 已用合并提交并入 main

✓ 3 分支上至少两次提交（实际 2 次）

✓ 4 分支上每次提交都写了 #1

✓ 5 PR 只改了 stats.py 和 CHANGELOG.md

✓ 6 --median 结果正确

✓ 7 第 4 周的 check.sh 仍然 PASS

✓ 8 本地的 issue-1 分支已删除



通过 8/8

PASS

```



\## 9. Reflection



本次练习完整经历了从 Issue 到功能分支、代码实现、提交、Pull Request、Code Review、二次修改和最终合并的流程。



其中比较重要的体会是：



\- Issue 用于明确任务目标和约束。

\- Feature branch 用于隔离功能开发。

\- Pull Request 提供代码审查和讨论的空间。

\- Code Review 不只是检查功能能否运行，也需要考虑边界输入和函数的可复用性。

\- 评审后的修改应继续提交到原来的功能分支，而不是重新创建一个分支。

\- 最终合并前需要运行自动化检查，确认新功能和原有功能都没有被破坏。



本次任务通过 Claude Code 辅助实现，但代码修改、测试结果、Git 提交和合并过程均保留了可检查的记录。

