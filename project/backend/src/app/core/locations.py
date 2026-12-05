"""衣橱地点选择校验（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.5（C-12）；PRD §2.3、§4.2.3；
D7：只校验“所选地点存在且属于当前用户”，不做恢复/切换/增删（D7、Won't）。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class LocationCheck:
    """``validate_location_selection`` 的结果。"""

    ok: bool
    reason: str | None


def validate_location_selection(
    location_id: str,
    *,
    user_locations: Iterable[str],
) -> LocationCheck:
    """校验所选地点是否在该用户已有的地点列表内。"""
    raise NotImplementedError("core.locations.validate_location_selection 尚未实现")
