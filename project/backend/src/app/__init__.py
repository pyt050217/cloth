"""AI Wardrobe 后端包。

分层（依赖只许向下：api -> ai/db -> core）：
- core：纯业务规则，不依赖外界。
- ai：模型调用（本地/离线模型，第 12 周接入）。
- db：存储（PostgreSQL，第 10 周建表）。
- api：路由与接口。
"""

__version__ = "0.1.0"
