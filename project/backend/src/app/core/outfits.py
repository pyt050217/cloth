"""Look 候选 ID 校验与结构完整性判定（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.4（C-09、C-10）；
PRD §4.3（越界 ID 整份拒绝）、§5.1（方案 A/B 结构）。
天气附加角色不进入 W10 Core（X-2）。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class LookValidation:
    """``validate_item_ids`` 的结果（X-1：业务拒绝用 Result，不用异常）。"""

    ok: bool
    invalid_ids: Any


@dataclass(frozen=True)
class Completeness:
    """``build_completeness`` 的结果：结构完整性与缺失角色。"""

    status: str
    missing_roles: Any
    notes: Any = None


def validate_item_ids(
    item_ids: Iterable[str],
    *,
    candidate_ids: Iterable[str],
) -> LookValidation:
    """校验 Look 中的每个衣物 ID 是否属于本次候选集。"""
    raise NotImplementedError("core.outfits.validate_item_ids 尚未实现")


def build_completeness(look: Mapping[str, Any]) -> Completeness:
    """按 PRD §5.1 判定 Look 结构是否完整，并给出缺失角色。"""
    raise NotImplementedError("core.outfits.build_completeness 尚未实现")
