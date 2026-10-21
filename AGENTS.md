# AGENTS.md

## 数据约定
- 数据来自欧洲的仪器，小数点可能写成逗号：3,5 就是 3.5，要按数值解析，不算坏行
- 空行静默跳过；其他无法解析的行写到错误流，格式固定为：WARN 第<行号>行: <原文>（行号从 1 开始）
- 没有任何可用数据时：错误流输出"没有可用数据"，退出码 2

## 改动约定
- 每次修改代码，在 weeks/week04/CHANGELOG.md 末尾追加一行：- 日期 改了什么
- 只改 stats.py 和 CHANGELOG.md，不要改数据文件
- 完成修改后运行 `bash weeks/week04/check.sh`，只有输出 PASS 才算完成。
## Git 规矩
- 每完成一个独立的改动就提交一次；标题格式：类型(stats): 一句话，类型只用 feat / fix / docs / test
- 每次提交都要有一行正文，写为什么
- 只 add 点名的文件；不许 git add -A、git add .
- 不许 push、reset --hard、clean、checkout -- .、commit --amend
