# AI Wardrobe 课程项目

AI Wardrobe 是根据天气、活动和用户真实衣橱生成今日穿搭计划，并通过用户确认的实际穿着 Event 统计衣物使用次数与 CPW 的 AI Web 原型。

## 需求与设计基线

- **唯一详细开发需求：** [`docs/PRD.md`](docs/PRD.md)
- **产品总览与长期路线：** [`docs/brief.md`](docs/brief.md)
- **技术设计：** [`docs/design.md`](docs/design.md)
- **架构决策：** [`docs/adr/`](docs/adr/)

PRD 定义当前 MVP 的唯一规则、数据模型、工具契约和验收标准。Brief 必须与 PRD 保持一致，不得作为另一套独立需求。Design 只能解释如何实现 PRD，不得自行改变业务规则。

## 当前 MVP

- 用户资料与真实衣橱管理
- 天气驱动的今日 Look 生成、修改与审批保存
- 用户确认的实际穿着 Event、撤销/更正与每日上限
- 穿着次数与可靠价格条件下的 CPW

商品购买评估、图像识别、虚拟试穿和长期偏好自动学习不属于当前 MVP。
