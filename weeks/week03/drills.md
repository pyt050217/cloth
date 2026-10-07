# Week 03 Drills

## Drill 1：可执行权限与 `./` 运行

先查看 `run_all.sh` 的权限：

```bash
$ ls -l weeks/week03/run_all.sh
-rwxrwxrwx 1 pyt pyt 328 Oct  7 22:28 weeks/week03/run_all.sh
```

添加可执行权限：

```bash
$ chmod +x weeks/week03/run_all.sh
```

再次查看：

```bash
$ ls -l weeks/week03/run_all.sh
-rwxrwxrwx 1 pyt pyt 328 Oct  7 22:28 weeks/week03/run_all.sh
```

当前文件原本已经具有 `x` 可执行权限，因此执行 `chmod +x` 前后显示没有变化。仓库位于 WSL 的 `/mnt/d` Windows 挂载目录中，权限显示也会受到挂载方式影响。

随后进入脚本所在目录并用 `./` 方式执行：

```bash
$ cd weeks/week03
$ ./run_all.sh
正在处理：data/*.log
bash: weeks/week02/pipeline.sh: No such file or directory
失败：data/*.log

$ echo $?
1
```

`./run_all.sh` 能够被直接执行，说明文件具有可执行权限。

本次运行失败的原因是脚本中的 `data/` 和 `weeks/week02/pipeline.sh` 使用了相对路径。我从 `weeks/week03` 目录启动脚本后，这些路径不再指向仓库根目录中的目标文件，因此脚本返回退出码 `1`。

---

## Drill 2：`set -u` 与未定义变量

创建测试脚本：

```bash
$ cat > weeks/week03/test_u.sh <<'EOF'
set -u
echo "$NOT_DEFINED"
EOF
```

运行：

```bash
$ bash weeks/week03/test_u.sh
weeks/week03/test_u.sh: line 2: NOT_DEFINED: unbound variable

$ echo $?
1
```

`NOT_DEFINED` 从未被定义，因此在启用 `set -u` 后，Bash 在访问该变量时立即报 `unbound variable` 并以非零退出码结束。

---

## Drill 3：比较开启和关闭 `pipefail`

首先关闭 `pipefail`：

```bash
$ set +o pipefail

$ grep ERRROR app.log | wc -l
0

$ echo $?
0
```

虽然 `ERRROR` 拼写错误，`grep` 没有匹配到任何内容，但整个管道的退出码仍为 `0`。

检查管道中各命令的退出码：

```bash
$ grep ERRROR app.log | wc -l
0

$ echo "${PIPESTATUS[@]}"
1 0
```

可以看到：

```text
grep -> 1
wc   -> 0
```

然后开启 `pipefail`：

```bash
$ set -o pipefail

$ grep ERRROR app.log | wc -l
0

$ echo $?
1
```

区别：默认情况下，管道整体主要使用最后一个命令的退出状态，因此虽然 `grep` 返回 `1`，`wc` 成功返回 `0`，整个管道仍显示成功。开启 `set -o pipefail` 后，前面命令的失败也会使整个管道返回失败状态。

---

## Drill 4：后台任务、`jobs` 和 `fg`

将 `sleep 30` 放到后台执行：

```bash
$ sleep 30 &
[1] 4283
```

使用 `jobs` 查看：

```bash
$ jobs
[1]+  Running                 sleep 30 &
```

说明 `sleep 30` 正在后台运行。

然后使用 `fg` 将它拉回前台：

```bash
$ fg
sleep 30
```

按 `Ctrl-C` 终止：

```text
^C
```

再次查看后台任务：

```bash
$ jobs
```

没有输出，说明任务已经被终止，不再存在于当前 Shell 的后台任务列表中。

---

## Drill 5：tmux 会话

创建名为 `work` 的 tmux 会话，在其中运行 `sleep 60`，然后使用 `Ctrl-b`、`d` 脱离会话。

脱离后终端显示：

```text
[detached (from session work)]
```

查看 tmux 会话：

```bash
$ tmux ls
work: 1 windows (created Wed Oct  7 22:56:22 2026)
```

虽然已经从 tmux 中脱离，但 `work` 会话仍然存在。

重新接入：

```bash
$ tmux attach -t work
```

之后再次脱离：

```text
[detached (from session work)]
```

这说明 tmux 会话可以在脱离之后继续保留，并可以通过 `tmux attach -t work` 再次接回。

---

## Drill 6：`git diff --stat`

运行：

```bash
$ git diff --stat
```

输出：

```text
 .gitignore                      |  44 +++++++++++++++---------------
 AI_USAGE.md                     |  14 +++++-----
 README.md                       |  62 +++++++++++++++++++++----------------------
 docs/starter/terminal-basics.md |  66 ++++++++++++++++++++++-----------------------
 docs/templates/ai-reading.md    |  30 ++++++++++-----------
 docs/templates/week1.md         |  50 +++++++++++++++++------------------
 project/README.md               |  18 ++++++-------
 project/docs/adr/README.md      |   6 ++---
 project/docs/brief.md           |  12 ++++-----
 scripts/hello_tool.py           |  34 ++++++++++++------------
 weeks/week01/README.md          |  22 +++++++--------
 weeks/week01/week1.md           | 114 +++++++++++++++++++++++++++++++++++++++---------------------------------------
 weeks/week02/README.md          |  22 +++++++--------
 weeks/week02/app.log            | 200 -----------------------------------------------------------------------------------------------------------------------------------------
 weeks/week02/pipeline.sh        |   8 +++---
 weeks/week03/README.md          |  22 +++++++--------
 weeks/week04/README.md          |  22 +++++++--------
 weeks/week05/README.md          |  22 +++++++--------
 weeks/week06/README.md          |  22 +++++++--------
 weeks/week07/README.md          |  22 +++++++--------
 weeks/week08/README.md          |  22 +++++++--------
 weeks/week09/README.md          |  22 +++++++--------
 weeks/week10/README.md          |  22 +++++++--------
 weeks/week11/README.md          |  22 +++++++--------
 weeks/week12/README.md          |  22 +++++++--------
 weeks/week13/README.md          |  22 +++++++--------
 weeks/week14/README.md          |  22 +++++++--------
 weeks/week15/README.md          |  22 +++++++--------
 weeks/week16/README.md          |  22 +++++++--------
 29 files changed, 405 insertions(+), 605 deletions(-)
```

本周真正与练习功能直接相关的修改是：

- `weeks/week02/pipeline.sh`：修改为接受日志文件名参数，不传参数时默认使用 `app.log`。
- `weeks/week02/app.log`：当前 diff 中显示该文件被删除，需要在提交前确认是否应该保留。
- 其余大量文件都出现了接近等量的增加和删除，例如许多 README 文件都是相同数量的 `+` 和 `-`。这种现象不像正常的内容修改，更像是换行符或行尾格式发生了整体变化，因此在提交前需要通过 `git diff` 进一步确认，避免把与本周任务无关的格式变化一起提交。

因此，`git diff --stat` 不只是用来看“改了多少”，也可以帮助快速发现异常的大范围修改，再决定哪些改动应该进入本次提交。