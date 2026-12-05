# 教师参考：AI 数据分析与报告系统

沿用第 7 周 brief_example.md、第 8 周 design_example.md；源文档副本在 project/docs/。
本包提供计划确认的 TDD 切片、统计样例和 CLI 的两条测试；CLI 新行为保留占位，不是完整 Web 应用。
所有代码均由 AI 代理生成，供教师演示、学生阅读；学生作业在自己的项目中完成，不复制本包覆盖骨架。
plan 的函数签名、字典字段、返回新字典与边界消息是本周教学补定的契约，见 plan-contract-week09.md。
尚未覆盖指标/方法/空值规则的全部校验、计划修改持久化、HTTP、权限、模型和报告联动。

## 运行本周参考

在 teacher-analysis 目录中为本参考另建虚拟环境，避免覆盖自己课程项目的 app 包：
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -e "project/backend[dev]"
    python -m pytest -q project/backend/tests/test_plan.py
    python -m pytest -q project/backend/tests
预期：计划模块 6 passed；完整范围 2 failed, 8 passed（计划 6 + 冒烟 1 + AC-3.1 1 通过，CLI 2 失败）。
两条 CLI 失败都应能追到 describe_csv_command 的 NotImplementedError，不是未知命令或导入失败。
仅核对本节 core：
    python -m pytest -q project/backend/tests/test_plan.py project/backend/tests/test_stats.py project/backend/tests/test_smoke.py
预期 8 passed。这是明确的局部检查，不能报告为全套通过。
原有入口检查：python -m app --help；python -m app describe 1 2 3（n=3 mean=2.000 sd=1.000）。
CLI 契约见 project/docs/cli-contract-week09.md；全部测试和入口代码由代理生成。
此处 stats 仅用于至少两个有限数值的正常示例；单值、空值、非有限数如何处理仍需另定产品契约。

## TDD 阶段参考

stages/ 的代码以 .py.txt 结尾，避免误收集。让代理在参考的临时副本中替换相应文件并运行：
1. 01-red-plan.py.txt -> src/app/core/plan.py；01-test-p01.py.txt -> tests/test_plan.py：1 failed，NotImplementedError。
2. 02-green-plan.py.txt -> plan.py，测试不变：1 passed。
3. 03-test-p01-p02.py.txt -> test_plan.py，实现仍是第 2 步：1 failed, 1 passed（DID NOT RAISE）。
4. 完成 P03–P06 后，04-before-refactor-plan.py.txt + 最终 test_plan.py：6 passed。
5. 用完成版 core/plan.py 重构，最终测试保持不变：6 passed；本节 core 范围 8 passed，CLI 两条保持红。
第 4 步是后续几轮完成后的快照，不是把所有规则一次写完的要求。正常 TDD 每轮很短。

## 状态污染的教学反例

stages/05-bug-plan.py.txt 是刻意安排的反例，不是真实代理事故。
在临时副本中使用它：弱测试 06-weak-test.py.txt 为 1 passed；强测试 07-strong-test.py.txt 为 1 failed。
恢复完成版 plan.py 后，强测试为 1 passed。若全套运行，合法计划的输入不变断言也会发现该缺陷。
运行摘要只用于帮助核对；学生操作解读必须使用自己项目的真实输出，不粘贴这些数值充当证据。

## 小样本与后续验证

samples/ 的 CSV 均为教学合成数据。样本说明列出行数、空值、期望和独立依据。
ai-quality-cases.json 保存第 12 周真实模型评估要用的输入情形与评价规则；本周未调用模型。
test-plan.md 展示全系统安排与当前切片，学生把方法迁移到自己的业务场景。

## 与第 8 周的衔接

源 brief / design 保留原文。plan-contract-week09.md 与 cli-contract-week09.md 明确本周新增决定。
学生在自己的 design 中记录经本人确认的补充，不把本参考的字段、格式、退出码当全班统一业务规范。
本包没有实现前端、数据库或完整 profile/report，也没有完成全部 v0.1 的测试覆盖。
自己的作业须按自身 v0.1 的 core / cli 两列补齐，不能只交本包的 10 条。
