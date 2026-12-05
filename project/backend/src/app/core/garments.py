"""衣物最低字段校验与候选资格判定（W10 接口骨架）。

契约来源：``weeks/week09/test-plan.md`` §2.1.1（C-01～C-03、C-07）；
PRD §6.1 ``WardrobeItem``、§4.2 五条件、D4（照片不属必填字段）。

本模块只声明冻结接口与结果结构。业务规则**尚未实现**：所有函数一律抛出
``NotImplementedError``，不返回伪造的成功结果（AGENTS.md Week09）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

#: 用户可提供、且 PRD §6.1 标为必填的字段（扣除系统生成的
#: ``item_id/created_at/updated_at``，photo 按 D4 不纳入）。
REQUIRED_FIELDS: tuple[str, ...] = (
    "name",
    "category",
    "wardrobe_location_id",
    "status",
    "confirmed",
)

#: PRD §6.1 可空、可稍后补充的字段；``deleted_at`` 属系统生命周期字段，
#: 不纳入（F-3）。
SUPPLEMENT_FIELDS: tuple[str, ...] = ("color", "style_tags", "warmth_level")


@dataclass(frozen=True)
class GarmentValidation:
    """``validate_garment`` 的业务校验结果（Validation Result）。

    ``missing`` 与 ``supplement_flags`` 的类型由 F-1/F-2 冻结为
    ``frozenset[str]``，测试用集合相等断言，不依赖顺序。
    """

    ok: bool
    missing: frozenset[str]
    supplement_flags: frozenset[str]


def validate_garment(item: Mapping[str, Any]) -> GarmentValidation:
    """校验衣物是否具备最低必填字段，并列出可补充字段。"""
    raise NotImplementedError("core.garments.validate_garment 尚未实现")


def is_candidate_eligible(
    item: Mapping[str, Any],
    *,
    user_id: str,
    location_id: str,
) -> bool:
    """按 PRD §4.2 五条件判定单件衣物能否进入正常候选集。"""
    raise NotImplementedError("core.garments.is_candidate_eligible 尚未实现")
