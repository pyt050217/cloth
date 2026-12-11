"""后台维护任务（MVD D21）：目前只有 `cleanup-photos` 的清理逻辑。

刻意与 `api/` 分开：清理不经过 HTTP，也不在 FastAPI 进程内跑，
由外部 cron/systemd timer 调 CLI 触发。
"""

from __future__ import annotations

__all__ = ["cleanup"]
