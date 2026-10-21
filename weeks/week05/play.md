# AIAE201 第 5 周练习一：Git 操作记录

本记录包含必做的第 1–6 题。选做第 7 题暂未完成。

## 第 1 题：只提交指定文件

**情景：** `stats.py` 已经暂存，`README.md` 有未完成的修改，`todo.md` 是新文件。只提交 `stats.py` 和 `todo.md`，保留 README 的修改。

**实际使用的命令：**

```bash
git add todo.md
git status
git diff --cached --stat
git commit -m "feat: update stats and add todo"
git status
git log -1 --oneline
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 1
✓ 提交了一次
✓ 这次提交里有 stats.py 和 todo.md
✓ README.md 没有被提交
✓ README.md 的改动还在工作区
✓ 提交信息是 类型: 一句话
第 1 题：通过 5/5
PASS
```

**原因：** `git add todo.md` 只把指定的新文件加入暂存区，原本已暂存的 `stats.py` 保持不变，因此 README 的未完成修改不会进入本次提交。

## 第 2 题：撤销未暂存的错误修改

**情景：** `stats.py` 被错误修改，但修改尚未暂存，需要恢复到最近一次提交的版本。

**实际使用的命令：**

```bash
git status
git diff -- stats.py
git restore stats.py
git status
git diff -- stats.py
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 2
✓ stats.py 回到了最近一次提交
✓ 没有多出提交
第 2 题：通过 2/2
PASS
```

**原因：** `git restore stats.py` 丢弃该文件尚未暂存的修改，使工作区文件恢复为暂存区中的版本；本题没有暂存过这些修改，因此恢复到最近一次提交的状态。

## 第 3 题：取消 .env 的暂存并添加忽略规则

**情景：** `.env` 被误加入暂存区，其中包含密钥。需要取消暂存、添加 `.gitignore` 规则，并提交 `stats.py` 和 `.gitignore`。

**实际使用的命令：**

```bash
git restore --staged .env
printf '.env\n' > .gitignore
git check-ignore -v .env
git add stats.py .gitignore
git status
git diff --cached --stat
git commit -m "fix: ignore environment secrets"
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 3
✓ .env 没有进任何提交
✓ .env 被 .gitignore 挡住
✓ stats.py 的改动提交了
✓ .gitignore 也提交了
✓ 工作区干净
第 3 题：通过 5/5
PASS
```

**原因：** `git restore --staged .env` 只取消暂存而不删除文件；`.gitignore` 则防止未跟踪的 `.env` 被意外加入后续提交。

## 第 4 题：修改最近一次提交

**情景：** 最近一次提交的信息写成了 `updat`，而且遗漏了 `report.md`；该提交尚未推送，需要修正但不能新增提交。

**实际使用的命令：**

```bash
git add report.md
git status
git diff --cached --stat
git commit --amend -m "feat: add total and report"
git status
git log -1 --oneline
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 4
✓ 没有新增提交（还是 3 次）
✓ 提交信息改对了
✓ report.md 补进了这次提交
✓ stats.py 的改动还在这次提交里
第 4 题：通过 4/4
PASS
```

**原因：** `git commit --amend` 用新的提交替换最近一次提交，将暂存的 `report.md` 补进去并修正提交信息，而不是额外创建一条提交记录。

## 第 5 题：使用 stash 暂存半成品

**情景：** `README.md` 的用法章节尚未写完，需要先收起这部分修改，修复 `stats.py` 注释中的 `mena` 拼写错误并单独提交，最后恢复 README 的半成品。

**实际使用的命令：**

```bash
git stash push -m "unfinished README usage section"
git stash list
grep -n 'mena' stats.py
sed -i 's/mena of empty list/mean of empty list/' stats.py
git add stats.py
git diff --cached
git commit -m "fix: correct mean spelling in comment"
git stash pop
git status
git diff -- README.md
git stash list
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 5
✓ mena 改成了 mean 并提交
✓ 修复是单独一次 fix 提交
✓ README.md 的半成品没有被提交
✓ README.md 的半成品放回了工作区
✓ stash 已经清空（放回来了）
第 5 题：通过 5/5
PASS
```

**原因：** `git stash push` 暂存未完成的修改，使工作区可以处理其他任务；完成独立修复并提交后，`git stash pop` 将 README 的半成品恢复到工作区。

## 第 6 题：撤销提交但保留文件

**情景：** 刚刚提交了 `experiment.py`，后来发现这次提交不应该存在；需要撤销提交，同时保留文件以便继续检查。

**实际使用的命令：**

```bash
git status
git log -1 --oneline
git reset HEAD~1
git status
git log -1 --oneline
test -f experiment.py && echo "experiment.py 文件仍然存在"
```

**自动检查原始输出：**

```text
pyt@PANYUTONG:~/w5play$ bash ~/w5/w5play.sh check 6
✓ 那次提交撤掉了
✓ experiment.py 还在磁盘上
第 6 题：通过 2/2
PASS
```

**原因：** 默认的 `git reset HEAD~1` 使用 mixed 模式，将当前分支指针退回上一条提交、重置暂存区，但保留工作区文件。由于 `experiment.py` 是被撤销提交中新建的文件，它在退回后变成未跟踪文件。

