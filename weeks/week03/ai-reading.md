# Week 03 AI Reading

## 1. AI 完成的工作

我将练习三的任务交给 AI：

- 检查 `weeks/week02/pipeline.sh` 是否已经支持文件名参数；
- 编写或修改 `weeks/week03/run_all.sh`；
- 对 `data/` 下的每个 `.log` 文件依次运行 `pipeline.sh`；
- 将结果分别写入 `weeks/week03/report/<文件名>.txt`；
- 任意一份失败时立即停止，并打印失败的文件名；
- 不在后台运行。

AI 检查后发现，`pipeline.sh` 已经包含：

```bash
LOG="${1:-app.log}"
```

因此它没有继续修改 `pipeline.sh`。

AI 发现原来的 `run_all.sh` 中存在：

```bash
|| true
```

这会把 `pipeline.sh` 的失败吞掉，使脚本即使遇到错误也继续执行，因此 AI 将 `run_all.sh` 修改为使用 `if ! ...; then` 判断失败。

核心修改后的逻辑为：

```bash
for f in data/*.log; do
  [ -e "$f" ] || continue
  name=$(basename "$f" .log)
  echo "== 处理 $f =="

  if ! bash weeks/week02/pipeline.sh "$f" \
      > "weeks/week03/report/$name.txt"; then
    echo "失败：$f" >&2
    exit 1
  fi
done
```

AI 还增加了：

```bash
cd "$(dirname "$0")/../.."
```

使脚本先切换到仓库根目录，因此即使从其他目录调用 `run_all.sh`，其中的 `data/` 和 `weeks/week03/report/` 相对路径仍然能够正确解析。

---

## 2. git diff 检查

我检查了 AI 对脚本的修改。

主要变化包括：

```diff
-bash weeks/week02/pipeline.sh "$f" > "weeks/week03/report/$name.txt" || true
+if ! bash weeks/week02/pipeline.sh "$f" > "weeks/week03/report/$name.txt"; then
+  echo "失败：$f" >&2
+  exit 1
+fi
```

这项修改的意义是：原来的 `|| true` 会忽略失败，现在如果某个日志处理失败，脚本会立即停止，并明确报告是哪一个文件失败。

AI 还添加了仓库根目录切换和报告目录创建逻辑，没有发现与任务无关的主要功能修改。

---

## 3. 四问检查

### 3.1 它遍历什么？

脚本使用：

```bash
for f in data/*.log
```

因此遍历的是 `data/` 目录下所有 `.log` 文件。

当前包括：

```text
data/a.log
data/b.log
data/c.log
data/d.log
```

其中 `d.log` 是故意准备的空文件，用于测试失败情况。

### 3.2 什么情况下停止？

脚本对每一个文件执行：

```bash
bash weeks/week02/pipeline.sh "$f"
```

如果 `pipeline.sh` 返回非 0 退出码，则：

```bash
if ! ...; then
```

条件成立，随后执行：

```bash
exit 1
```

因此脚本会在第一份失败的日志处立即停止，而不是继续处理后面的文件。

这里没有再使用 `|| true` 吞掉失败。

### 3.3 失败时输出什么？

失败时执行：

```bash
echo "失败：$f" >&2
```

因此可以明确看到是哪一个文件失败。

例如本次运行到空文件时输出：

```text
失败：data/d.log
```

### 3.4 它改了哪些文件？

本次 AI 的主要修改对象是：

```text
weeks/week03/run_all.sh
```

`weeks/week02/pipeline.sh` 已经支持文件参数，因此无需再次修改。

---

## 4. 运行验证

我运行：

```bash
bash weeks/week03/run_all.sh
```

脚本依次处理：

```text
data/a.log
data/b.log
data/c.log
data/d.log
```

前三份能够正常处理。

运行到：

```text
data/d.log
```

时，由于该文件为空，`pipeline.sh` 中的 `grep` 没有匹配内容，并在 `set -euo pipefail` 的作用下返回失败。

`run_all.sh` 随即输出：

```text
失败：data/d.log
```

并停止运行。

随后检查退出码，结果为非 0，说明失败状态成功传递给了外层脚本。

---

## 5. 对账

我检查了 `report/` 中的输出文件。

例如：

```bash
cat weeks/week03/report/a.txt
cat weeks/week03/report/d.txt
```

`a.txt` 中包含正常的日志统计结果，而 `d.txt` 只产生了开始部分的输出，没有得到和正常日志相同的完整统计。

这说明 `pipeline.sh` 确实使用了传入的不同日志文件，而不是每次都错误地统计默认的 `app.log`。

因此参数：

```bash
"$f"
```

已经正确传递给：

```bash
pipeline.sh
```

---

## 6. 结论

本次检查结论为：**确认通过。**

AI 正确发现了原脚本中的 `|| true` 会吞掉错误，并将其修改为显式判断退出状态。

修改后的 `run_all.sh` 能够：

- 遍历 `data/` 下的日志文件；
- 将每份日志的结果写入对应的报告文件；
- 正确使用 `pipeline.sh` 的文件名参数；
- 在遇到失败时立即停止；
- 输出具体失败的文件名；
- 返回非 0 退出码。

我通过阅读脚本、检查修改、实际运行以及比较报告内容确认了这些行为，而不是只根据 AI 的“已完成”结论判断任务是否正确。