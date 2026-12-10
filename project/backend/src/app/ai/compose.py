"""服务端 Look 校验与类型桥接（T2.5.3）。

把 `ParsedOutput`（纯格式解析结果）桥接进 `core.looks.parse_looks()`，
由 **Core** 做全部业务判定。本层只做 Core 做不到的三件事：

1. **候选集白名单**：模型只返回 ID，品类要由服务端自己查。越界 ID
   一律**整份拒绝**（MVD R2），绝不"过滤掉非法 ID 再返回剩下的套"。
2. **补全品类**：Core 需要 `{garment_id: Category}` 与带 category 的 item，
   而模型输出里没有品类——品类只能取自服务端候选映射，不信任模型。
3. **计算缺项说明**：调用 `core.looks.compute_insufficient_note()`，
   不信任模型给的 `insufficient_note`（MVD R3）。

刻意**不**在这里实现：品类组合判断、数量上限、同套去重。
这些都来自 `core.looks`，重复实现会导致两处规则漂移。

唯一在此实现的业务规则是「禁止完全相同的 Look 凑数」（T2.5.3-R 产品决策），
因为 `core.looks` 对每套独立校验、不做跨套比较，不设此检查就无处安放。
跨套**复用部分**衣物是允许的——三套是替代方案，共用一条牛仔裤很正常。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from app.ai.parser import ParsedOutput
from app.ai.schemas import AiCandidate
from app.core.looks import compute_insufficient_note, parse_looks
from app.core.models import Category, Look


class CandidateMismatch(ValueError):
    """模型返回了候选集之外的 ID，或候选映射自身不一致。

    与 `core.looks.LookViolation` 区分：那类是 Core 的业务规则拒绝，
    这一类是"模型越界/输入不自洽"。两者都应映射为 API 的
    `model_output_invalid` (502)，但分开便于日志区分。
    """


@dataclass(frozen=True)
class ComposeResult:
    """校验通过后的业务结果。"""

    looks: tuple[Look, ...]
    insufficient_note: str | None


def build_core_candidates(
    candidates: Iterable[AiCandidate],
) -> dict[str, Category]:
    """把 AI 候选列表转成 `core.looks` 需要的 `{id: Category}` 映射。

    同一 ID 出现两次时会核对品类：
    - 品类相同 → 视为重复条目，保留一条（幂等，不报错）；
    - 品类不同 → 输入自相矛盾，抛 `CandidateMismatch`（fail closed）。
    未知品类直接抛 `ValueError`（`Category` 构造失败）。
    """
    mapping: dict[str, Category] = {}
    for candidate in candidates:
        category = Category(candidate.category)
        existing = mapping.get(candidate.garment_id)
        if existing is None:
            mapping[candidate.garment_id] = category
        elif existing is not category:
            raise CandidateMismatch(
                f"候选集中的 {candidate.garment_id} 出现了两种品类："
                f"{existing} 与 {category}"
            )
    return mapping


def _check_whitelist(
    parsed: ParsedOutput, core_candidates: Mapping[str, Category]
) -> None:
    """先于 Core 校验：任何越界 ID 立刻整份拒绝。

    放在 Core 之前，是为了让错误信息指向"越界"而不是被 Core 的其它
    校验（如 incomplete_look）抢先报出来，导致真正的原因被掩盖。
    """
    outside = [
        garment_id
        for look in parsed.looks
        for garment_id in look.garment_ids
        if garment_id not in core_candidates
    ]
    if outside:
        unique = sorted(set(outside))
        raise CandidateMismatch(
            "模型返回了候选集之外的衣物 ID：" + "、".join(unique)
        )


def _to_core_raw(
    parsed: ParsedOutput, core_candidates: Mapping[str, Category]
) -> list[dict]:
    """把 `ParsedOutput` 转成 `parse_looks` 认得的原始结构。

    品类一律取自**服务端**的候选映射；模型给的任何品类信息都不采信
    （协议里本来也没有）。
    """
    return [
        {
            "items": [
                {
                    "garment_id": garment_id,
                    "category": str(core_candidates[garment_id]),
                }
                for garment_id in look.garment_ids
            ],
            "reason": look.reason,
        }
        for look in parsed.looks
    ]


def _check_distinct_looks(parsed: ParsedOutput) -> None:
    """禁止用完全相同的 Look 凑数（产品决策 T2.5.3-R）。

    三套是供用户选择的**替代方案**：两套一模一样等于只给了一套。
    `core.looks` 对每套独立校验、不做跨套去重，所以这条只能在桥接层实现，
    不改 Core。

    判决口径：按「衣物的多重集合」比较，忽略顺序与 `reason`——
    只换理由不换衣物仍是同一套。跨套**复用部分**衣物是允许的，
    只有整套完全相同才拒绝。
    """
    seen: dict[frozenset[str], int] = {}
    for index, look in enumerate(parsed.looks):
        key = frozenset(look.garment_ids)
        if key in seen:
            raise CandidateMismatch(
                f"looks[{index}] 与 looks[{seen[key]}] 是完全相同的搭配，"
                "不能用重复的 Look 凑数"
            )
        seen[key] = index


def compose_looks(
    parsed: ParsedOutput,
    candidates: Iterable[AiCandidate],
) -> ComposeResult:
    """校验并桥接。任一步失败都抛异常，绝不返回"部分成功"的结果。

    空 looks 的语义（T2.5.3-R）：
    - 候选确实组不出任何完整穿搭 → 这是**合法结果**，返回空套 + Core 算的说明；
    - 候选够用却返回空 → 模型没干活，按 Core 的 `no_looks` 拒绝。
    判据完全来自 Core 的 `compute_insufficient_note()`，本层不自己算缺口。
    """
    core_candidates = build_core_candidates(candidates)
    _check_whitelist(parsed, core_candidates)

    if not parsed.looks:
        note = compute_insufficient_note(core_candidates)
        if note is not None:
            # Core 说两条路线都不完整：空结果就是正确答案。
            return ComposeResult(looks=(), insufficient_note=note)
        # 候选够用却给了空数组：交给 Core 抛 no_looks，保持错误口径统一。
        parse_looks([], core_candidates)

    _check_distinct_looks(parsed)

    looks = parse_looks(_to_core_raw(parsed, core_candidates), core_candidates)

    return ComposeResult(
        looks=looks,
        insufficient_note=compute_insufficient_note(core_candidates),
    )


__all__ = [
    "CandidateMismatch",
    "ComposeResult",
    "build_core_candidates",
    "compose_looks",
]
