"""Look 结构与 ID 白名单（MVD R2 / R3 / D7，PRD v2 §3.3）。

严格模式：任何一个非法 ID 都让**整份结果**被拒绝；本模块不提供
「过滤后继续」的返回值，调用方无从拿到部分结果。
缺项说明只依据候选集本身的品类构成，不依赖模型输出。
"""

from __future__ import annotations

from typing import Any, Mapping

from app.core.models import Category, Look, LookItem

MAX_LOOKS = 3

INSUFFICIENT_NOTE_PREFIX = "候选衣物不足：缺少"

CATEGORY_LABELS: dict[Category, str] = {
    Category.TOP: "上衣",
    Category.BOTTOM: "下装",
    Category.DRESS: "连衣裙",
    Category.SHOES: "鞋",
}


class LookViolation(ValueError):
    """模型输出不合规。

    `reason` 取固定集合，供 API 转成 `model_output_invalid` 并记录日志：
    no_looks / too_many_looks / malformed_response / out_of_candidate_set /
    category_mismatch / incomplete_look / invalid_structure / duplicate_garment。
    """

    def __init__(
        self,
        reason: str,
        look_index: int | None = None,
        garment_ids: tuple[str, ...] = (),
        detail: str = "",
    ) -> None:
        self.reason = reason
        self.look_index = look_index
        self.garment_ids = garment_ids
        self.detail = detail
        message = f"{reason}"
        if look_index is not None:
            message += f" (look {look_index})"
        if garment_ids:
            message += f" {list(garment_ids)}"
        if detail:
            message += f": {detail}"
        super().__init__(message)


def _parse_items(
    raw_look: Any, candidates: Mapping[str, Category], look_index: int
) -> tuple[LookItem, ...]:
    if not isinstance(raw_look, Mapping) or not isinstance(
        raw_look.get("items"), list
    ):
        raise LookViolation("malformed_response", look_index)

    items: list[LookItem] = []
    for raw_item in raw_look["items"]:
        if (
            not isinstance(raw_item, Mapping)
            or not isinstance(raw_item.get("garment_id"), str)
            or not isinstance(raw_item.get("category"), str)
        ):
            raise LookViolation("malformed_response", look_index)
        try:
            category = Category(raw_item["category"])
        except ValueError as exc:
            raise LookViolation(
                "malformed_response",
                look_index,
                detail=f"未知类别 {raw_item['category']!r}",
            ) from exc
        items.append(LookItem(garment_id=raw_item["garment_id"], category=category))

    return tuple(items)


def _check_ids_and_categories(
    items: tuple[LookItem, ...], candidates: Mapping[str, Category], look_index: int
) -> None:
    outside = tuple(i.garment_id for i in items if i.garment_id not in candidates)
    if outside:
        # 整份拒绝（R2）：这里直接抛错，绝不返回过滤后的子集。
        raise LookViolation("out_of_candidate_set", look_index, outside)

    mismatched = tuple(
        i.garment_id
        for i in items
        if i.category is not candidates[i.garment_id]
    )
    if mismatched:
        raise LookViolation("category_mismatch", look_index, mismatched)


def _check_structure(items: tuple[LookItem, ...], look_index: int) -> None:
    ids = tuple(i.garment_id for i in items)
    if len(set(ids)) != len(ids):
        raise LookViolation("duplicate_garment", look_index)

    categories = [i.category for i in items]

    has_dress = Category.DRESS in categories
    if has_dress:
        if len(items) != 2 or sorted(categories) != sorted(
            [Category.DRESS, Category.SHOES]
        ):
            raise LookViolation("invalid_structure", look_index)
        return

    if len(items) != 3 or sorted(categories) != sorted(
        [Category.TOP, Category.BOTTOM, Category.SHOES]
    ):
        raise LookViolation("incomplete_look", look_index)


def parse_looks(
    raw: Any, candidates: Mapping[str, Category]
) -> tuple[Look, ...]:
    """把模型返回的原始 Look 列表解析成 `Look`。

    `candidates` 是「候选发生 ID → 类别」的白名单。任一违反都抛
    `LookViolation`，调用方不得展示任何一套。
    """
    if not isinstance(raw, list):
        raise LookViolation("malformed_response")
    if not raw:
        raise LookViolation("no_looks")
    if len(raw) > MAX_LOOKS:
        raise LookViolation("too_many_looks")

    looks: list[Look] = []
    for index, raw_look in enumerate(raw):
        items = _parse_items(raw_look, candidates, index)
        _check_ids_and_categories(items, candidates, index)
        _check_structure(items, index)
        reason = raw_look.get("reason")
        looks.append(
            Look(
                items=items,
                reason=reason if isinstance(reason, str) else None,
            )
        )
    return tuple(looks)


def compute_insufficient_note(candidates: Mapping[str, Category]) -> str | None:
    """按候选集品类构成给出缺项说明；齐全时返回 `None`。

    完整条件：上衣+下装+鞋，或连衣裙+鞋（PRD v2 §3.3）。
    """
    present = set(candidates.values())
    has_dress_route = (
        Category.DRESS in present and Category.SHOES in present
    )
    has_separates_route = (
        Category.TOP in present
        and Category.BOTTOM in present
        and Category.SHOES in present
    )
    if has_dress_route or has_separates_route:
        return None

    missing: list[Category] = [
        category
        for category in (Category.TOP, Category.BOTTOM, Category.SHOES)
        if category not in present
    ]
    # 上衣与下装都没有时，连衣裙也是缺失的一路替代方案。
    if (
        Category.TOP not in present
        and Category.BOTTOM not in present
        and Category.DRESS not in present
    ):
        missing = [Category.TOP, Category.BOTTOM, Category.DRESS, Category.SHOES]

    labels = "、".join(CATEGORY_LABELS[c] for c in missing)
    return f"{INSUFFICIENT_NOTE_PREFIX}{labels}"
