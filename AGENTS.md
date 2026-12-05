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

## 结课项目

- 唯一详细开发需求基线：`project/docs/PRD.md`。`project/docs/brief.md` 是完整产品愿景和版本路线说明，必须与 PRD 的 V1 范围及规则一致。
- 开始项目工作前先读 `project/docs/PRD.md`；需要产品背景和路线时再读 `project/docs/brief.md`；涉及实现时读 `project/docs/design.md` 与相关 ADR。
- 只实现 PRD 当前 V1 Must；Should 按项目负责人安排；Won't 和 V2/V3/V4 后续功能不得擅自加入。
- V2 购买顾问规划入口为 `project/docs/prd/V2_Purchase_Advisor_PRD.md`，当前不属于 V1 开发授权。
- 产品规则变更必须先更新 `project/docs/PRD.md`，再同步 Brief、Design、Proposal/README（如受影响）和本文件引用；写明变更原因与批准依据。
- 项目代码只放在 `project/` 下。
- `user_id` 必须来自后端认证上下文；不得信任客户端伪造身份。
- 不得绕过衣橱地点、用户归属、确认状态和衣物状态筛选；AI 只能引用本次工具返回且后端复核的候选衣物 ID。
- `needs_wash` 仅可作为独立特殊备选；只有用户本次主动选择后才可进入 Look，且必须持续标记“待洗”。
- 计划穿搭不等于实际穿搭；只有用户明确确认 WearEvent 才更新穿着次数和衣物状态。
- 每位用户每个本地日期最多 3 条有效 Event；确认/撤销必须幂等；已确认 Event 只能撤销后重建。
- Event 确认时将衣物状态设为 `needs_wash`；撤销时仅在状态版本未被用户后续修改时恢复原状态。
- Event、衣物状态和统计必须事务一致；CPW 只能使用已核对价格和有效 Event 次数。
- 不得编造天气、衣物属性、位置、价格或用户偏好；外部服务不可用时显示错误并保留用户输入。
- 模型数据发送仅限 PRD 规定的当前任务必要字段；不得发送密钥、认证令牌或其他用户数据。
- API Key 只能放后端环境变量/密钥管理服务，不得提交到 Git。
- 测试结果必须区分已执行通过、已执行失败和未执行；不得把测试设计写成通过证据。

### Week 08 开发规矩

1. **目录结构：** 后端放在 `project/backend`，使用 Python 包 `app` 和 src 布局，包含 `core/`、`ai/`、`db/`、`api/` 子包、`cli.py`，支持 `python -m app` 运行。前端放在 `project/frontend`，使用 React + TypeScript + Vite。具体设计遵循 `project/docs/design.md`。

2. **分层：** 业务规则只放在 `core/` 中。`core/` 不得 import Web 框架、数据库、网络服务或模型。

3. **依赖管理：** 后端新增依赖必须先询问我，只能安装在 `.venv` 中，修改依赖后更新 `requirements.lock`。前端只使用 Vite 官方模板已有依赖，新增库必须先询问我。

4. **日志：** 运行日志写入 `logs/` 目录下的文件；操作记录和模型调用记录写入数据库表。

5. **密钥管理：** 密钥和数据库连接字符串只能从环境变量读取，不得写入代码，不得创建 `.env` 文件。

6. **开发阶段限制：** 第 14 周之前不得生成 Dockerfile 和 CI 配置。

### Week 09 测试规范

此前已冻结的业务决定 D1–D8（见 `weeks/week09/test-plan.md` 第 0.1 节）继续有效；本阶段补充冻结以下接口与测试决策：

- Core 的业务校验使用明确的 Validation Result 表达成功或失败，不以异常或隐式真假代替业务校验结果。异常仅用于程序错误、非法调用或基础设施故障，不得用来替代预期的业务拒绝结果。
- `style_preferences` 统一使用 `string[]`。
- 天气附加角色（低温外套、降水防雨）不进入 W10 Core，留待后续层验证。
- 城市时区使用 IANA 名称（如 `Asia/Tokyo`）。
- WearEvent 采用严格状态转换，`revoked` 为终态。
- W10 实现 Core CLI；W11 接入 DB 命令。
- V1 只计算单件衣物实际 CPW，不做整套聚合。
- 本周建立全系统测试计划，实际测试优先 Core / CLI。

测试编写规则：

- 测试必须追溯到 PRD、Design 或已批准的业务决策。
- Core 业务规则测试与 DB 集成测试分开，不得用 mock 数据库把集成测试伪装成 Core 单元测试。
- 至少 5 条有意义的 Core 测试。
- CLI 至少 1 条正常路径和 1 条错误路径。
- 测试必须有独立依据和精确断言，不得使用模糊预期。
- 禁止用 skip、xfail 隐藏未实现功能。
- 不使用被测 Core 函数计算期望结果。
- 不把尚未实现的功能标记为 PASS。
- 保留原有冒烟测试。
- 不为通过测试擅自修改业务规则。
