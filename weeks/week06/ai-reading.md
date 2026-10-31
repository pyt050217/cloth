\# Week 06 — AI Coding Agent Workflow Analysis



\## 1. Task Background



本次任务使用 Claude Code 辅助完成一个 Python 统计程序的功能扩展。



任务来自 GitHub Issue #1：



\*\*Add --median option to stats.py\*\*



目标是在已有的 `weeks/week04/stats.py` 中增加中位数计算功能，同时保留已有的统计功能。



本次任务不仅关注代码能否正确运行，也关注 AI Coding Agent 如何理解任务、分析现有代码、制定修改计划、实施修改、运行测试，以及如何通过 Git 和 Pull Request 管理开发过程。



\## 2. Task Understanding



首先向 Claude Code 提供 Issue 的任务要求，并要求它分析现有程序。



原有程序包含：



\- `load(path)`：读取数据并处理非法输入。

\- `mean(xs)`：计算算术平均值。

\- `variance(xs)`：计算样本方差。

\- `argparse`：解析命令行参数。

\- 文本输出和 JSON 输出。



需要增加的功能包括：



1\. 新增中位数计算函数。

2\. 增加 `--median` 命令行参数。

3\. 支持奇数和偶数个数据。

4\. 支持与 `--json` 同时使用。

5\. 保留原有 `--precision` 行为。

6\. 更新 CHANGELOG。



同时，Issue 限定只能修改：



\- `weeks/week04/stats.py`

\- `weeks/week04/CHANGELOG.md`



不能进行无关重构，也不能增加新的依赖。



\## 3. Planning Before Implementation



在实际修改代码之前，先要求 Claude Code 阅读现有代码并解释实现方案。



Claude Code 将任务拆分为几个具体步骤：



1\. 在现有统计函数后增加 `median(xs)`。

2\. 在 argparse 中注册 `--median`。

3\. 修改普通文本输出。

4\. 修改 JSON 输出。

5\. 更新 CHANGELOG。

6\. 运行原有检查和新增功能测试。



其中一个重要的设计要求是：



\*\*`--median` 必须是可选功能。\*\*



不指定该参数时，程序原有输出应保持不变。



这样可以避免新增功能破坏旧功能，也可以减少对已有自动化测试的影响。



在计划得到确认之后，再允许 Agent 修改代码。



\## 4. Implementation



Claude Code 修改了两个文件。



\### 4.1 stats.py



新增中位数函数：



```python

def median(xs):

&#x20;   s = sorted(xs)

&#x20;   mid = len(s) // 2

&#x20;   if len(s) % 2:

&#x20;       return s\[mid]

&#x20;   return (s\[mid - 1] + s\[mid]) / 2

```



同时增加：



```python

parser.add\_argument(

&#x20;   "--median",

&#x20;   action="store\_true",

&#x20;   help="输出中位数"

)

```



在文本输出和 JSON 输出中，只有指定 `--median` 时才增加对应结果。



\### 4.2 CHANGELOG.md



增加一条功能记录：



```text

2026-10-27 加 --median 参数输出中位数，

文本和 JSON 均可选显示

```



\### 4.3 Scope Control



整个修改过程遵守 Issue 的文件范围约束。



没有修改其他源代码文件，没有增加依赖，也没有进行无关重构。



\## 5. Testing and Verification



Claude Code 对新增功能进行了多组测试。



| 测试 | 结果 |

|---|---|

| 奇数个数据 | 通过 |

| 偶数个数据 | 通过 |

| JSON 与 median 组合 | 通过 |

| 原有 JSON 输出 | 通过 |

| precision 参数 | 通过 |

| 默认文本输出 | 保持不变 |

| 第 4 周原有检查 | 6/6 PASS |



其中：



```bash

printf '1\\n2\\n3\\n4\\n' | \\

python3 weeks/week04/stats.py /dev/stdin --median

```



输出：



```text

n=4 mean=2.500 var=1.667 median=2.500

```



原有回归测试：



```bash

bash weeks/week04/check.sh

```



结果：



```text

通过 6/6

PASS

```



\## 6. Human Review and Additional Modification



在第一次实现之后，进一步审查了 `median(xs)` 的边界输入。



发现一个问题：



如果直接调用：



```python

median(\[])

```



原始实现没有显式处理空列表。



虽然命令行程序已经在调用函数之前检查了空数据，但函数本身仍然缺少明确的输入检查。



因此要求 Claude Code 增加：



```python

def median(xs):

&#x20;   if not xs:

&#x20;       raise ValueError("median() 需要至少一个数据")

```



选择 `ValueError`，使错误原因更加明确。



随后重新执行测试：



\- 空列表：抛出 `ValueError`。

\- 奇数列表 `\[1, 3, 2]`：返回 `2`。

\- 偶数列表 `\[1, 2, 3, 4]`：返回 `2.5`。

\- 单元素列表 `\[3.5]`：返回 `3.5`。



所有测试通过。



这次修改形成第二次提交：



```text

3cd586b fix: handle empty median input (#1)

```



\## 7. Git Workflow



本次开发使用独立功能分支：



```bash

git switch main

git switch -c issue-1-add-median

```



第一次提交：



```text

3aa3800 feat: add median option (#1)

```



第二次提交：



```text

3cd586b fix: handle empty median input (#1)

```



推送功能分支：



```bash

git push -u origin issue-1-add-median

```



创建 Pull Request #2。



在代码评审过程中完成第二次修改，并继续推送到原来的功能分支。



最后通过 GitHub 的 Merge Commit 合并到 `main`。



合并提交：



```text

f993585 Merge pull request #2 from pyt050217/issue-1-add-median

```



合并之后删除本地功能分支。



\## 8. Problems Encountered



\### 8.1 Git Push Permission Error



第一次使用 PowerShell 推送时，虽然远程分支创建成功，但本地 Git 无法更新 upstream 配置和远程跟踪引用。



错误信息包括：



```text

error: could not lock config file .git/config:

Permission denied

```



以及：



```text

Unable to create ... .lock:

Permission denied

```



之后直接使用：



```bash

git push origin issue-1-add-median

```



成功更新了远程功能分支。



\### 8.2 WSL Network Problem



WSL 中无法连接 GitHub：



```text

Failed to connect to github.com port 443

```



因此切换到 PowerShell 执行远程操作。



\### 8.3 Windows Invalid Path



同步远程 `main` 时遇到：



```text

error: invalid path

'weeks/week03/weeks/week03/report/\*.txt'

```



原因是 Windows 文件系统不支持包含 `\*` 的文件名。



虽然 Git 的提交指针最终成功同步到 `f993585`，但本地工作区仍存在异常文件状态。



这次问题提醒我们：Git 提交历史同步成功，不代表 Windows 工作区中的所有文件都已经正确检出。



\## 9. Lessons Learned



通过本次任务，可以总结出以下几点：



\### 9.1 AI Coding Agent Needs Clear Requirements



不能只告诉 Agent 增加一个功能，还需要明确：



\- 修改哪些文件。

\- 保留哪些旧功能。

\- 输入输出应该是什么。

\- 如何测试。

\- 哪些操作不允许执行。



明确的任务范围可以减少无关修改。



\### 9.2 Planning and Implementation Should Be Separated



先要求 Agent 分析现有代码、提出修改方案，再确认方案并实施。



这样可以在修改发生之前发现设计问题，而不是等代码全部写完后才审查。



\### 9.3 Automated Testing Is Not Enough



自动化测试可以检查已经设计的测试场景，但不一定覆盖所有边界情况。



本次空列表问题就是在进一步审查函数本身时发现的。



因此需要结合自动化测试和人工代码审查。



\### 9.4 Human Review Remains Important



AI Coding Agent 可以承担代码分析、修改和测试工作，但开发者仍然需要检查：



\- 修改是否符合任务要求。

\- 是否破坏原有功能。

\- 是否存在遗漏的边界情况。

\- Git 提交是否合理。

\- 最终代码是否值得合并。



\### 9.5 Git Is Part of the Development Workflow



Git 不只是保存代码的工具。



Issue、Branch、Commit、Pull Request 和 Code Review 共同构成了可追踪的开发过程。



通过提交历史和 PR，可以检查代码为什么被修改、修改了什么，以及评审后发生了哪些变化。



\## 10. Conclusion



本次任务展示了 AI Coding Agent 在一个小型软件开发任务中的实际工作流程。



Claude Code 帮助完成了代码分析、功能实现和测试；开发者通过任务约束、方案确认、边界检查、代码评审和 Git 管理来控制整个过程。



本次实践表明，使用 AI 编码代理并不意味着完全交出代码控制权。



更合理的方式是让 Agent 承担具体的工程执行工作，同时让开发者保留对需求、修改范围、正确性和最终合并的判断权。

