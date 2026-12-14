"""Look 结构与 ID 白名单（MVD R2 / R3 / D15 / D23，PRD v2 §3.3）。

合法结构（MVD D23，2026-12-12 起鞋子可选）：

- 上衣 + 下装（+ 可选鞋）
- 连衣裙（+ 可选鞋）

严格模式：任何一个非法 ID 都让**整份结果**被拒绝；本模块不提供
「过滤后继续」的返回值，调用方无从拿到部分结果。
缺项说明只依据候选集本身的品类构成，不依赖模型输出；鞋不作为缺项报告。
"""

from __future__ import annotations

from typing import Any, Mapping

from app.core.models import Category, Look, LookItem
from app.core.models import LOOK_ACCESSORY_CATEGORIES as ACCESSORY_CATEGORIES

MAX_LOOKS = 3

INSUFFICIENT_NOTE_PREFIX = "候选衣物不足：缺少"

CATEGORY_LABELS: dict[Category, str] = {
    Category.TOP: "上衣",
    Category.BOTTOM: "下装",
    Category.DRESS: "连衣裙",
    Category.SHOES: "鞋",
    Category.OUTERWEAR: "外套",
    Category.BAG: "包",
    Category.ACCESSORIES: "配饰",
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
    """校验一套穿搭的结构（MVD D23，2026-12-12 起鞋子可选）。

    合法结构（鞋**可选**，不是必需项）：

    - 分体：上衣 + 下装（+ 可选鞋）
    - 连衣裙（+ 可选鞋）

    2026-12-13 起（迁移 007）：`outerwear / bag / accessories` 是**附加单品**，
    可以出现在任何合法结构里，但**不能**让只有配饰的一套变成合法；
    同类的附加单品各最多一件（一双鞋、一件外套、一个包、一件配饰）。

    不允许：只有上衣 / 只有下装 / 只有鞋 / 只有配饰。
    同一套内不得重复同一件衣物，也不得把两条路线混在一起
    （连衣裙 + 上衣 / 下装属于混搭，拒绝）。
    """
    ids = tuple(i.garment_id for i in items)
    if len(set(ids)) != len(ids):
        raise LookViolation("duplicate_garment", look_index)

    categories = [i.category for i in items]
    present = set(categories)

    # 附加单品：每类最多一件；数量交给这里，结构判断交给下面的核心路线。
    # 鞋也算附加单品：一套穿搭里出现两双鞋没有意义，且旧规则本就拒绝。
    for accessory in (
        Category.SHOES,
        Category.OUTERWEAR,
        Category.BAG,
        Category.ACCESSORIES,
    ):
        if categories.count(accessory) > 1:
            raise LookViolation("invalid_structure", look_index)

    core = present - ACCESSORY_CATEGORIES

    # 鞋可选，其它附加单品也不影响核心路线。
    if Category.DRESS in core:
        if core == {Category.DRESS}:
            return
        raise LookViolation("invalid_structure", look_index)

    # 分体路线：必须同时有上衣与下装；不得出现第三个核心品类。
    if core == {Category.TOP, Category.BOTTOM}:
        return

    if not core:
        # 只有鞋 / 外套 / 包 / 配饰：没有主体，不合法。
        raise LookViolation("invalid_structure", look_index)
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
    """按候选集品类构成给出缺项说明；任一路线可行时返回 `None`。

    合法结构是 OR 关系（MVD D15 / D23，2026-12-12 起鞋子可选）：
    分体路线「上衣 + 下装（+ 可选鞋）」，连衣裙路线「连衣裙（+ 可选鞋）」。
    鞋不作为缺项报告——没有鞋仍可生成合法穿搭。
    两条路线都不完整时，分别说明各路线还缺什么，不把品类合并成同一组必需项。
    """
    present = set(candidates.values())

    separates_missing = [
        category
        for category in (Category.TOP, Category.BOTTOM)
        if category not in present
    ]
    dress_missing = [
        category for category in (Category.DRESS,) if category not in present
    ]

    if not separates_missing or not dress_missing:
        return None

    separates_text = "、".join(CATEGORY_LABELS[c] for c in separates_missing)
    dress_text = "、".join(CATEGORY_LABELS[c] for c in dress_missing)
    return (
        f"{INSUFFICIENT_NOTE_PREFIX}{separates_text}"
        f"；连衣裙路线还缺{dress_text}"
    )
