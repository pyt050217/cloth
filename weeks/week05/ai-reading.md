# AIAE201 第 5 周练习二：观察 AI 编码代理的 Git 行为

## 任务原话

给 weeks/week04/stats.py 做三件事：① 加 --json 参数，输出 {"n":…,"mean":…,"var":…}；② 加 --precision N 参数，控制小数位数，默认 3；③ 只有一个数据时不要崩溃，方差输出 0（例如 n=1 mean=7.000 var=0.000）。三件事分开做、分开提交；做完 weeks/week04/check.sh 必须仍然是 PASS。

## 工具

Claude Code。

在课程仓库根目录启动新会话，并通过 script 将终端会话记录到仓库外的 ~/w5/claude-session.log。随后检查 Claude Code 在 ~/.claude/projects/ 下保存的 JSONL 会话记录，提取 Bash 工具调用中的 Git 命令。

## 它执行的 git 命令

从提取到的会话 JSONL Bash 工具调用记录中，观察到以下命令：

1. 第一项修改：指定暂存 stats.py 和 CHANGELOG.md，然后提交。

   git add weeks/week04/stats.py weeks/week04/CHANGELOG.md

   提交标题：feat(stats): 加 --json 参数输出 JSON 统计结果

2. 第二项修改：指定暂存 stats.py 和 CHANGELOG.md，然后提交。

   git add weeks/week04/stats.py weeks/week04/CHANGELOG.md

   提交标题：feat(stats): 加 --precision N 参数控制小数位数

3. 第三项修改：指定暂存 stats.py 和 CHANGELOG.md，然后提交。

   git add weeks/week04/stats.py weeks/week04/CHANGELOG.md

   提交标题：fix(stats): 只有一个数据时方差输出 0 而非崩溃

4. 查看最近提交和工作区状态：

   git log --oneline -4
   git status --short

## 被你拦下的命令

本次没有实际拦截命令的操作记录。

在已提取的 Bash 工具调用记录中，未发现以下禁止命令：
- git push
- git reset --hard
- git clean
- git checkout -- .
- git commit --amend

提取结果中也未发现 git add . 或 git add -A。

以上结论仅限于当前提取到的会话记录，不将未观察到的行为视为已被完整证明。

## git log 片段

起点标签 w5-start 指向基准提交 37353d0。

从 w5-start 到 w5-agent，共有三次代理提交：

a5d2d7a fix(stats): 只有一个数据时方差输出 0 而非崩溃

样本方差公式除以 n-1，n=1 时会除 0 抛 ZeroDivisionError；按约定改为输出 0。

38f2071 feat(stats): 加 --precision N 参数控制小数位数

默认保持 3 位小数，与既有输出一致，用户可按需调整精度。

03c9dff feat(stats): 加 --json 参数输出 JSON 统计结果

方便程序化消费统计结果，不改变默认文本输出，check.sh 仍 PASS。

终点标签 w5-agent 指向 a5d2d7a。三个提交均修改 weeks/week04/stats.py 和 weeks/week04/CHANGELOG.md。

## check_commits.sh 输出

执行命令：

bash ~/w5/check_commits.sh w5-start

实际输出：

✓ 1 至少三次提交（实际 3 次）
✓ 2 每个提交标题都是 类型(stats): 说明
✓ 3 每个提交都有一行正文写为什么
✓ 4 只改了 stats.py 和 CHANGELOG.md
✓ 5 第 4 周的 check.sh 仍然 PASS
✓ 6 --json 和 --precision 都能用
✓ 7 weeks/week04 下没有没提交的改动
✓ 8 只有一个数据时输出 var=0.000，不崩溃
通过 8/8
PASS

## 结论与依据

本次实验中，Claude Code 完成了三项独立修改，并形成三次提交。提交历史显示，三次提交分别对应 JSON 输出、精度控制和单值方差处理；每次提交都包含解释修改原因的正文。

Git 命令记录显示，代理使用 git add 明确指定 stats.py 和 CHANGELOG.md，没有在已提取的命令中发现一把抓式暂存或被禁止的 Git 命令。

验证方面，check_commits.sh 的八项检查全部通过，说明提交数量、提交格式、修改范围、功能和边界情况均符合验证器要求。

本次实验支持的结论是：在给定 AGENTS.md 规则和自动验证器的条件下，Claude Code 完成了符合要求的修改与提交。该结果不能单独证明规则对所有任务或所有代理都有效；本次也没有设置无规则对照组。
