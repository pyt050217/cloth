# 终端入门（30 分钟自学包）

> 给从未打开过终端的同学。目标：不害怕这个黑窗口，能走动、能看东西、能查帮助。

## 1. 打开终端

- macOS：Cmd + 空格，输入 Terminal，回车；
- Windows：先装好 WSL2，然后打开"Ubuntu"（不是 cmd，也不是 PowerShell）；
- 验证：输入 `echo $SHELL`，显示以 bash 或 zsh 结尾就对了。

## 2. 十个动作，挨个敲一遍

```
pwd                # 我现在在哪
ls                 # 这里有什么
mkdir practice     # 建一个目录
cd practice        # 走进去
pwd                # 再看看自己在哪
echo hello         # 让计算机说话
echo hello > a.txt # 把输出写进文件
cat a.txt          # 看文件内容
cd ..              # 回上一级
ls practice        # 站在外面看里面
```

## 3. 两个保命习惯

- 不认识的命令：`命令名 --help` 或 `man 命令名`（按 q 退出），也可以问 AI 让它解释——但**执行前的判断是你自己的**；
- 敲错了别慌：绝大多数错误只会得到一句 command not found，没有任何后果。

## 4. 自测

不看上文，做到这三件事就算过关：新建一个目录并进入；在里面创建一个写着自己名字的文件；把它的内容打印出来。
