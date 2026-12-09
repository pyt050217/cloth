"""候选集拆分（MVD D6，PRD v2 §3.2）。

待洗衣物单列备选，绝不混入正常候选；其他地点 / 未确认 / 已丢弃 / 已删除
一律排除，并给出可解释的原因。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from app.core.models import (
    ConfirmationStatus,
    Garment,
    OwnershipStatus,
    WashStatus,
)


@dataclass(frozen=True)
class ExcludedGarment:
    garment_id: str
    reason: str


@dataclass(frozen=True)
class CandidateSet:
    normal: tuple[Garment, ...] = ()
    pending_wash: tuple[Garment, ...] = ()

    @property
    def normal_ids(self) -> frozenset[str]:
        return frozenset(g.id for g in self.normal)

    @property
    def pending_wash_ids(self) -> frozenset[str]:
        return frozenset(g.id for g in self.pending_wash)


@dataclass(frozen=True)
class CandidateResult(CandidateSet):
    excluded: tuple[ExcludedGarment, ...] = ()


def _exclusion_reason(garment: Garment, current_location_id: str) -> str | None:
    if garment.deleted_at is not None:
        return "deleted"
    if garment.confirmation_status is not ConfirmationStatus.CONFIRMED:
        return "unconfirmed"
    if garment.ownership_status is not OwnershipStatus.ACTIVE:
        return "not_owned"
    if garment.location_id != current_location_id:
        return "other_location"
    return None


def build_candidate_set(
    garments: Iterable[Garment], current_location_id: str
) -> CandidateResult:
    """按 PRD v2 §3.2 拆分候选。

    - `normal`：当前地点、已确认、在册、未删除、`available`。
    - `pending_wash`：同上门槛但 `needs_wash`，单独列出供用户主动选择。
    - `excluded`：其余全部，带原因；保持输入顺序。
    """
    if not current_location_id:
        raise ValueError("current_location_id 不能为空：候选集必须限定在当前地点")

    normal: list[Garment] = []
    pending_wash: list[Garment] = []
    excluded: list[ExcludedGarment] = []

    for garment in garments:
        reason = _exclusion_reason(garment, current_location_id)
        if reason is not None:
            excluded.append(ExcludedGarment(garment.id, reason))
        elif garment.wash_status is WashStatus.NEEDS_WASH:
            pending_wash.append(garment)
        else:
            normal.append(garment)

    return CandidateResult(
        normal=tuple(normal),
        pending_wash=tuple(pending_wash),
        excluded=tuple(excluded),
    )
