"""WearEvent 纯决策（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.6（C-13～C-21）；PRD §6.1–§6.4；
D1（按城市时区归属本地日期）、D2（每用户每本地日期最多 3 条 confirmed）、
D8（Core 只产出“应写入”的决策，事务由 DB 负责）。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``；``draft`` 撤销的返回
契约细节亦未冻结（F-5 / Q-CORE-10），不得自行推断。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Mapping


class UnknownTimezone(ValueError):
    """未知 IANA 时区名：属基础设施/配置错误，允许用异常表达（X-5）。"""


@dataclass(frozen=True)
class WearEventItem:
    """Event 内的一件衣物及其状态快照（§2.1.6）。"""

    item_id: str
    wash_status_before: str
    state_version_before: int
    state_version_after: int


@dataclass(frozen=True)
class WearEvent:
    """一条 WearEvent 快照（§2.1.6；纯数据，无 ORM）。"""

    event_id: str
    user_id: str
    local_date: date
    timezone: str
    activity_text: str
    status: str
    idempotency_key: str
    items: list[WearEventItem] = field(default_factory=list)


@dataclass(frozen=True)
class GarmentState:
    """衣物当前状态快照（§2.1.6）。"""

    item_id: str
    status: str
    state_version: int


@dataclass(frozen=True)
class ConfirmDecision:
    """``plan_confirm`` 的决策结果；拒绝以 ``outcome`` 表达，不用异常。

    字段名与 ``outcome`` 字面量仍未冻结（Q-CORE-10），本骨架按 §2.1.6
    的表格写法声明。
    """

    outcome: str
    event_status_after: str | None = None
    item_snapshots: Any = None
    garment_updates: Any = None
    count_delta: Any = None
    reason: str | None = None


@dataclass(frozen=True)
class RevokeDecision:
    """``plan_revoke`` 的决策结果；字段名/枚举仍未冻结（Q-CORE-10）。"""

    outcome: str
    event_status_after: str | None = None
    garment_updates: Any = None
    count_delta: Any = None
    restore_warnings: Any = None


def effective_local_date(
    occurred_at_utc: datetime,
    city_timezone: str,
) -> date:
    """按城市的 IANA 时区把 UTC 时间换算成本地日历日期（D1）。"""
    raise NotImplementedError("core.wear_events.effective_local_date 尚未实现")


def count_confirmed_on(
    events: list[WearEvent | Mapping[str, Any]], local_date: date
) -> int:
    """统计同一本地日期内 confirmed 的 Event 数（内部辅助，不单独测试）。"""
    raise NotImplementedError("core.wear_events.count_confirmed_on 尚未实现")


def plan_confirm(
    event: WearEvent | Mapping[str, Any],
    *,
    same_date_events: list[WearEvent | Mapping[str, Any]],
    garment_states: Mapping[str, GarmentState | Mapping[str, Any]],
) -> ConfirmDecision:
    """计算确认一条 WearEvent 的决策，不执行任何写入。"""
    raise NotImplementedError("core.wear_events.plan_confirm 尚未实现")


def plan_revoke(
    event: WearEvent | Mapping[str, Any],
    *,
    garment_states: Mapping[str, GarmentState | Mapping[str, Any]],
) -> RevokeDecision:
    """计算撤销一条 WearEvent 的决策，不执行任何写入。"""
    raise NotImplementedError("core.wear_events.plan_revoke 尚未实现")


def count_wear_events(
    events: list[WearEvent | Mapping[str, Any]], *, item_id: str
) -> int:
    """统计单件衣物的有效穿着次数（Event 内去重、跨 Event 累加）。"""
    raise NotImplementedError("core.wear_events.count_wear_events 尚未实现")
