"""候选集拆分：正常候选与待洗特殊备选（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.2（C-04～C-07）；
PRD §4.1/§4.2。``normal`` 仅包含满足五条件与最低字段的 ``available`` 衣物；
``needs_wash`` 单列（PRD §4.1）。

业务规则**尚未实现**：函数抛出 ``NotImplementedError``，不返回伪造结果。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class CandidateSets:
    """候选集拆分结果。

    ``normal`` 与 ``needs_wash`` 的元素形态（衣物字典或 ``item_id``）尚未
    冻结（Q-CORE-03）；测试按 ``item_id`` 集合断言。
    """

    normal: list[Any]
    needs_wash: list[Any]


def split_candidates(
    items: Iterable[Mapping[str, Any]],
    *,
    user_id: str,
    location_id: str,
) -> CandidateSets:
    """把衣物列表拆成正常候选与待洗特殊备选。"""
    raise NotImplementedError("core.candidates.split_candidates 尚未实现")
