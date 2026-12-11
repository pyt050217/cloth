"""视觉识别子包（第六阶段）。

`client` 负责传输，`parser` 负责严格校验，`prompt` 提供提示词，`schemas`
定义数据形状。四者都不碰数据库/Web 框架/文件系统。

刻意与既有 DeepSeek 模块并列而不是复用它：两者的配置（`VISION_*`）、
请求形状（多模态 content parts）与错误口径都不同，且本阶段明确禁止
修改 DeepSeek 模块。
"""

from __future__ import annotations

__all__ = ["client", "errors", "parser", "prompt", "schemas"]
