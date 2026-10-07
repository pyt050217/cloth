# AIAE201 课程仓库模板

《软件开发工具与流程基础》的个人仓库模板。接下来 16 周，你的所有练习、作业和结课项目都在**由它创建的你自己的仓库**里进行。

## 第一次课怎么用（5 步）

1. 点本页右上角绿色 **Use this template → Create a new repository**；
2. 仓库名填 `aiae201-你的学号`，可见性选 **Private**，点 Create；
3. 进入你的新仓库：Settings → Collaborators → Add people，把老师和助教的 GitHub 用户名加进去；
4. 克隆到本机（Windows 同学在 WSL2 的 Ubuntu 终端里）：
   `git clone git@github.com:你的用户名/aiae201-你的学号.git`
5. 把你的仓库链接填进助教的收集表。

之后每周：把产出放进对应的 `weeks/weekNN/` 目录，commit 并 push。不会的操作先问 AI，再按提问格式到课程群求助。

## 目录结构

| 位置 | 用途 |
|---|---|
| `weeks/week01/ … week16/` | 每周作业目录，各自的 README 写明本周要交什么 |
| `project/` | 结课项目（第 7 周立项后启用） |
| `docs/templates/` | 每周 AI 操作解读等模板，复制出来填 |
| `docs/starter/` | 零基础终端入门自学包（30 分钟） |
| `scripts/` | 课程练习用的小程序 |
| `AI_USAGE.md` | 全学期的 AI 使用记录，持续更新 |

## 三条约定

1. 每周至少提交一样东西（commit、issue 或解读），当周完成；
2. AI 随便用，但关键提示与人工修改记入 `AI_USAGE.md`；
3. 不提交自己解释不了的代码。
