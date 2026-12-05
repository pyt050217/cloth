"""穿搭请求必填校验（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.3（C-08）；PRD §3.2；D6。
必填字段为 ``date, city, activity, style_preferences, wardrobe_location_id``；
``style_preferences`` 固定为 ``string[]``（X-4），空数组合法（§0.4）。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

#: PRD §3.2 标为必填的请求字段。
REQUIRED_FIELDS: tuple[str, ...] = (
    "date",
    "city",
    "activity",
    "style_preferences",
    "wardrobe_location_id",
)


@dataclass(frozen=True)
class RequestValidation:
    """``validate_request`` 的业务校验结果。

    ``missing`` 的容器类型未冻结（R-1：F-1 仅覆盖 ``GarmentValidation``），
    测试只断言集合语义。
    """

    ok: bool
    missing: Any


def validate_request(request: Mapping[str, Any]) -> RequestValidation:
    """校验穿搭请求的必填字段；业务拒绝以 ``ok=False`` 表达。"""
    raise NotImplementedError("core.requests.validate_request 尚未实现")
