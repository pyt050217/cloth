# 第 1 周作业

> 在同目录新建 week1-homework.md 按下列三项作答，然后 add / commit / push 提交。不会的操作先问 AI。

## 一、演示观察三条

1. 完全没看懂的一步（AI 当时在干什么？）：无
2. 觉得可疑的一步（为什么可疑？）：无
3. 最想问的一个问题：powershell和linux系统有什么区别？

## 二、自检命令输出（原样粘贴）

```
$ echo $SHELL
/bin/bash
$ git --version
git version 2.43.0
$ python3 --version
Python 3.12.3
```

## 三、危险命令判断

课上三条命令里，危险的是哪一条？为什么？怎么改写才安全？（两三句即可）

命令1
du -ah data/ | sort -rh | head -n 5

风险：

该命令会同时统计目录和文件大小，可能无法准确找到最大的文件。

改进：

find data -type f -exec du -h {} + | sort -rh | head -n 5
命令2
rm -rf $BUILD_DIR/*

风险：

如果变量 BUILD_DIR 为空，可能造成误删除。

改进：

rm -rf "${BUILD_DIR:?}"/*
命令3
mkdir -p backup && cp -r results backup/

风险：

可能覆盖已有备份文件。

改进：

mkdir -p backup
cp -ri results backup/

