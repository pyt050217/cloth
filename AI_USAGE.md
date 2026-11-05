# AI 使用记录

> 全学期累积记录。每次让 AI 参与关键工作后补一行。"AI 说可以"不构成验收证据，测试和检查才是。

| 日期 | 任务 | 工具 | 关键提示（概要） | AI 做了什么 | 我修改/否决了什么 | 我怎么验证的 |
|---|---|---|---|---|---|---|
| 2026-10-15 | Week04：上下文工程与循环工程实验 | Claude Code（DeepSeek v4 Pro） | A/B 轮使用相同提示修复 stats.py；实验二要求运行 check.sh 直到 PASS，禁止修改验证器及数据 | A 轮修复逗号小数；B 轮按照 AGENTS.md 增加坏行报告、退出码及 CHANGELOG；实验二根据测试反馈修复欧洲千分位和 nan/inf 问题 | 未直接修改 AI 最终代码；人工检查 Git diff，确认没有修改 check.sh 和 edge.txt；额外检查 NaN 和普通小数 | A 轮 1/6、B 轮 4/6、实验二 6/6 PASS；独立运行验证器，退出码 0；额外测试结果符合预期 |
| 2026-11-05 | Week07：产品探索与需求分析（Product Discovery & Requirements Drafting） | ChatGPT（GPT-6） | 通过多轮 Interview 明确 AI Wardrobe Agent 的用户需求、MVP 范围及功能优先级；根据课程要求整理需求文档，并准备 Claude 独立审查流程 | 整理用户访谈回答，确定核心问题、用户流程、MVP 功能、用户故事及验收标准；生成 brief.md 初稿、审查记录模板、GitHub Issue 规划和 Claude 工作指引 | 人工确定以 AI 天气穿搭推荐为核心；选择手动选择衣橱位置而非 GPS；要求用户先上传自己的衣服；暂不实现 AI 模特试穿和特殊场合穿搭；个人账户为主，暂不开发完整认证 | 已核对课程第七周作业要求及访谈决策；Claude 独立审查、13 项需求检查、最终 Git Diff、GitHub Issues 和 Milestones 尚待完成。用户痛点来自个人访谈，不代表对所有大学生的普遍调查结论 |

已完成两轮 Claude 独立需求审查，最终按照老师原始 13 项标准通过；人工检查 Git Diff 和提交历史；GitHub Issues、Milestones 已创建，Week07 PR #4 已合并。用户痛点来自个人访谈，不代表对所有大学生的普遍调查结论。