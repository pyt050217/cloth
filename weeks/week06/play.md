\# Week 06 Play Notes



本文件记录练习一第 1–6 题的操作过程。练习使用独立的模拟 Git 仓库 `/home/pyt/w6play`，不涉及课程仓库。



\## 第 1 题：最简单的合并——Fast-forward



\*\*情景：\*\* `feature-median` 分支增加了 `median()` 函数，而 `main` 没有新的提交，需要将功能合并到 `main`。



\*\*使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all

git merge feature-median

git log --oneline --graph --all

bash \~/w6/w6play.sh check 1

```



\*\*合并前：\*\*



```text

\* 2738eb7 (feature-median) feat: add median

\* 78a4ffa (HEAD -> main) feat: first version

```



\*\*合并后：\*\*



```text

\* 2738eb7 (HEAD -> main, feature-median) feat: add median

\* 78a4ffa feat: first version

```



\*\*检查结果：\*\*



```text

✓ 当前在 main 上

✓ main 里有 median()

✓ main 和 feature-median 指向同一次提交（快进）

✓ 工作区干净

第 1 题：通过 4/4

PASS

```



\*\*结论：\*\* 当目标分支没有新的提交，且可以直接沿着源分支的历史向前移动时，Git 可以使用 Fast-forward，不需要创建额外的合并提交。



\## 第 2 题：两边都向前发展——普通合并



\*\*情景：\*\* `feature-median` 增加了 `median()`，与此同时，`main` 增加了 `numbers.txt`。两个分支分别有自己的提交，需要同时保留双方的修改。



\*\*使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all

git merge feature-median

git log --oneline --graph --all

bash \~/w6/w6play.sh check 2

```



\*\*合并前：\*\*



```text

\* c02c6cd (HEAD -> main) feat: add sample data

| \* 2738eb7 (feature-median) feat: add median

|/

\* 78a4ffa feat: first version

```



\*\*合并后：\*\*



```text

\*   244e6de (HEAD -> main) Merge branch 'feature-median'

|\\

| \* 2738eb7 (feature-median) feat: add median

\* | c02c6cd feat: add sample data

|/

\* 78a4ffa feat: first version

```



\*\*检查结果：\*\*



```text

✓ 当前在 main 上

✓ 合并已完成

✓ main 最新的是一次合并提交（两个上一张）

✓ 合进来的是 feature-median

✓ median() 在 main 里

✓ numbers.txt 在 main 里

✓ 工作区干净

第 2 题：通过 7/7

PASS

```



\*\*结论：\*\* 当两个分支都有独立提交时，Git 使用普通合并创建一个新的合并提交，使双方的历史都得到保留。



\## 第 3 题：第一次冲突



\*\*情景：\*\* `main` 和 `feature-precision` 都修改了 README.md 中同一行用法说明。Git 无法自动决定保留哪一方。



\*\*使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all

git merge feature-precision

cat README.md

```



合并时出现冲突：



```text

<<<<<<< HEAD

用法：python3 stats.py 数据文件 \[--json]

=======

用法：python3 stats.py 数据文件 \[--precision N]

>>>>>>> feature-precision

```



两个参数都有实际用途，因此手动修改为：



```text

用法：python3 stats.py 数据文件 \[--json] \[--precision N]

```



然后执行：



```bash

git diff --check

git diff

git add README.md

git status

git commit -m "merge: combine json and precision options"

git log --oneline --graph --all

bash \~/w6/w6play.sh check 3

```



\*\*检查结果：\*\*



```text

✓ 合并已完成

✓ 当前在 main 上

✓ main 最新的是一次合并提交，合进来的是 feature-precision

✓ 用法只有一行，--json 和 --precision 都在

✓ 没有残留冲突标记

✓ 工作区干净

第 3 题：通过 6/6

PASS

```



\*\*结论：\*\* Git 冲突需要开发者根据实际需求决定最终内容。删除冲突标记只是第一步，还要确保双方需要保留的功能都存在。



\## 第 4 题：代理已经解决冲突



\*\*情景：\*\* 代理使用 `git merge -X theirs feature-precision` 自动解决冲突，导致原有的 `--json` 参数说明丢失。



\*\*检查使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all

git show HEAD

git diff HEAD^1 HEAD -- README.md

cat README.md

```



发现当前 README.md 只有：



```text

用法：python3 stats.py 数据文件 \[--precision N]

```



因此需要恢复 `--json`，修改为：



```text

用法：python3 stats.py 数据文件 \[--json] \[--precision N]

```



然后执行：



```bash

git diff --check

git diff

git add README.md

git commit -m "fix: restore --json in usage"

git log --oneline --graph --all

bash \~/w6/w6play.sh check 4

```



\*\*检查结果：\*\*



```text

✓ 当前在 main 上

✓ 代理的那次合并提交还在 main 上（没有改写历史）

✓ 在它后面补了一次提交，标题以 fix 开头

✓ 用法只有一行，--json 和 --precision 都在

✓ 没有残留冲突标记

✓ 工作区干净

第 4 题：通过 6/6

PASS

```



\*\*结论：\*\* 自动解决冲突不代表结果一定正确。应检查合并后的实际内容，发现遗漏时通过新的修复提交补救，而不是随意改写已有历史。



\## 第 5 题：推送被拒绝



\*\*情景：\*\* 同学先向远程仓库推送了 `numbers.txt`，而本地 `main` 新增了 `total()`。此时直接推送会因为远程包含本地没有的提交而被拒绝。



\*\*使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all



git push

git fetch

git log --oneline main..origin/main

git pull --no-rebase

git log --oneline --graph --all

git push



bash \~/w6/w6play.sh check 5

```



第一次 `git push` 被拒绝：



```text

! \[rejected] main -> main (fetch first)

error: failed to push some refs

```



`git fetch` 后发现远程有同学的提交：



```text

acbcba4 (origin/main) feat: add sample data

```



执行 `git pull --no-rebase` 后，产生合并提交。



\*\*最终提交图：\*\*



```text

\*   b6ee92f (HEAD -> main) Merge branch 'main' of /home/pyt/w6play

|\\

| \* acbcba4 (origin/main) feat: add sample data

\* | 3067d76 feat: add total

|/

\* 78a4ffa feat: first version

```



\*\*检查结果：\*\*



```text

✓ 当前在 main 上

✓ 没有卡在合并或 rebase 中

✓ 远程有你的提交 feat: add total

✓ 远程还保留着同学的提交

✓ 本地 main 和 origin/main 一致

✓ numbers.txt 和 total() 都在

第 5 题：通过 6/6

PASS

```



\*\*结论：\*\* 推送被拒绝时，应先获取远程提交，再整合远程与本地的修改，最后推送。不能随意使用强制推送覆盖他人的工作。



\## 第 6 题：Rebase



\*\*情景：\*\* `feature-total` 有两次尚未推送的提交，而 `main` 又增加了两次提交。希望将功能分支接到最新的 `main` 后面，并保持历史线性。



\*\*使用的命令：\*\*



```bash

cd \~/w6play

git status

git log --oneline --graph --all



git switch feature-total

git rebase main

git log --oneline --graph --all



git switch main

git merge --ff-only feature-total

git log --oneline --graph --all



bash \~/w6/w6play.sh check 6

```



\*\*Rebase 前：\*\*



```text

\* 7dc10dc (HEAD -> main) chore: ignore pycache

\* 242c2c5 feat: add sample data

| \* 1bec235 (feature-total) docs: document total

| \* 3275092 feat: add total

|/

\* 78a4ffa feat: first version

```



\*\*Rebase 后：\*\*



```text

\* 9dc570f (HEAD -> feature-total) docs: document total

\* eb0ad05 feat: add total

\* 7dc10dc (main) chore: ignore pycache

\* 242c2c5 feat: add sample data

\* 78a4ffa feat: first version

```



随后使用 `git merge --ff-only feature-total` 将 main 快进到功能分支。



\*\*最终提交图：\*\*



```text

\* 9dc570f (HEAD -> main, feature-total) docs: document total

\* eb0ad05 feat: add total

\* 7dc10dc chore: ignore pycache

\* 242c2c5 feat: add sample data

\* 78a4ffa feat: first version

```



\*\*检查结果：\*\*



```text

✓ rebase 已经结束

✓ 当前在 main 上

✓ feature-total 接在了最新的 main 后面

✓ main 已快进到 feature-total

✓ 历史是一条直线，没有合并提交

✓ 你的两次提交都在，还是两次

✓ 工作区干净

第 6 题：通过 7/7

PASS

```



\*\*结论：\*\* Rebase 将功能分支上的提交重新应用到最新的目标分支之后，改变了原提交编号，但保留了修改内容。本题使用 Rebase 后再进行 Fast-forward，得到线性提交历史。



\## 总结



本次练习完成了六种 Git 场景：



1\. Fast-forward 合并。

2\. 普通合并。

3\. 手动解决合并冲突。

4\. 检查并修复自动合并造成的内容遗漏。

5\. 处理远程推送被拒绝。

6\. 使用 Rebase 整理提交历史。



第 1–6 题均通过对应检查脚本。第 7 题为选做，本次未完成。

