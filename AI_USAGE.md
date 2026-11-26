# AI 使用记录

> 全学期累积记录。每次让 AI 参与关键工作后补一行。"AI 说可以"不构成验收证据，测试和检查才是。

| 日期 | 任务 | 工具 | 关键提示（概要） | AI 做了什么 | 我修改/否决了什么 | 我怎么验证的 |
|---|---|---|---|---|---|---|
| 2026-10-15 | Week04：上下文工程与循环工程实验 | Claude Code（DeepSeek v4 Pro） | A/B 轮使用相同提示修复 stats.py；实验二要求运行 check.sh 直到 PASS，禁止修改验证器及数据 | A 轮修复逗号小数；B 轮按照 AGENTS.md 增加坏行报告、退出码及 CHANGELOG；实验二根据测试反馈修复欧洲千分位和 nan/inf 问题 | 未直接修改 AI 最终代码；人工检查 Git diff，确认没有修改 check.sh 和 edge.txt；额外检查 NaN 和普通小数 | A 轮 1/6、B 轮 4/6、实验二 6/6 PASS；独立运行验证器，退出码 0；额外测试结果符合预期 |
| 2026-11-05 | Week07：产品探索与需求分析（Product Discovery & Requirements Drafting） | ChatGPT（GPT-6） | 通过多轮 Interview 明确 AI Wardrobe Agent 的用户需求、MVP 范围及功能优先级；根据课程要求整理需求文档，并准备 Claude 独立审查流程 | 整理用户访谈回答，确定核心问题、用户流程、MVP 功能、用户故事及验收标准；生成 brief.md 初稿、审查记录模板、GitHub Issue 规划和 Claude 工作指引 | 人工确定以 AI 天气穿搭推荐为核心；选择手动选择衣橱位置而非 GPS；要求用户先上传自己的衣服；暂不实现 AI 模特试穿和特殊场合穿搭；个人账户为主，暂不开发完整认证 | 已完成两轮 Claude 独立需求审查，最终按照老师原始 13 项标准通过；人工检查 Git Diff 和提交历史；GitHub Issues、Milestones 已创建，Week07 PR #4 和最终补充 PR #5 均已合并。用户痛点来自个人访谈，不代表对所有大学生的普遍调查结论 |
| 2026-11-26 | Week08：方案设计与项目骨架（Design & Skeleton） | Claude Code（deepseek v4 pro） | 按 brief + AGENTS.md 起草 design.md 与 ADR，技术选型以 ADR 选项问用户；按 design_review/skeleton_review 清单自审；按 Week08 规矩生成后端(FastAPI + src 布局)+前端(React+TS+Vite)骨架 | 起草 design.md（分层与模块/数据模型/接口清单由代理定）与五份 ADR 的问题+选项+决定+后果；两轮设计审查（11/12→12/12）；生成后端与前端骨架（提交 429f776）；两轮骨架审查（9/10→10/10）；按用户否决移除 oxlint | 五份 ADR 技术决定由我选：PostgreSQL、本地/离线模型、Open-Meteo、简化学号/用户名、照片文件系统；未批准 oxlint 额外 lint 依赖，决定删除并暂不新增其他 lint；不建 .env、改环境变量注入 | 人工：pytest 3 passed、`python -m app --help` 正常、`npm run build` 成功、requirements.lock 无差异；核对 git log（efa6227/37dcce7/429f776/31d8d96/f439f1d）；设计审查最终 12/12、骨架审查最终 10/10 |
