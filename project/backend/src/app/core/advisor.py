"""衣橱结构分析与购衣建议校验（D29，Shopping Advisor）。

本模块**不碰网络/数据库**，只做两件事：

1. 从用户自己的衣物列表算出结构化画像：类别分布、颜色分布、
   `warmth_level` 分布、版型（`style_tags`）分布，以及派生出的
   “裤/裙”细分（见下）。
2. 校验 DeepSeek 返回的购衣建议：类别、颜色、保暖等级、版型、优先级
   必须在允许集合内；重复建议必须被拒绝；非法建议整份拒绝（不展示
   “过滤后剩下的一半”）。

类别口径：
- 数据库 `Category` 自迁移 007 起有七类：top/bottom/dress/shoes/outerwear/
  bag/accessories。本模块的**画像统计**覆盖全部七类（见 `PROFILE_CATEGORIES`），
  否则外套、包、配饰会被误算成裤子，统计失真。
- 前端要区分「裤子」与「裙子」，二者都落库为 `bottom`。细分只在本分析层
  派生：`category=bottom` 且名称/标签含「裙」→ `skirt`，否则 `trousers`。
- **购衣建议**仍只允许五类（`ADVISOR_CATEGORIES`）：建议要求填写版型，
  而包与配饰没有版型语义；外套可走 top 的版型但暂不单列，避免凭空扩大
  需求范围。展示层据此标注，**不会**因此写入新的 Category 值。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from app.core.models import Category, Garment

#: 画像统计覆盖的类别（含 007 新增的三类，避免误算成裤子）。
PROFILE_CATEGORIES: tuple[str, ...] = (
    "top",
    "trousers",
    "skirt",
    "shoes",
    "dress",
    "outerwear",
    "bag",
    "accessories",
)

#: 购衣建议允许的类别（含裤子与裙子的细分）。
ADVISOR_CATEGORIES: tuple[str, ...] = (
    "top",
    "trousers",
    "skirt",
    "shoes",
    "dress",
)

CATEGORY_LABELS: dict[str, str] = {
    "top": "上衣",
    "trousers": "裤子",
    "skirt": "裙子",
    "shoes": "鞋子",
    "dress": "连衣裙",
    "outerwear": "外套",
    "bag": "包",
    "accessories": "配饰",
}

#: 版型白名单（沿用 style_tags 的常见取值）。
ALLOWED_FITS: tuple[str, ...] = (
    "修身",
    "常规",
    "宽松",
    "Oversized",
    "直筒",
    "阔腿",
    "A字",
    "收腰",
)

#: 每类衣物合理的版型（避免出现「直筒鞋」这类无意义组合）。
FITS_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "top": ("修身", "常规", "宽松", "Oversized"),
    "trousers": ("修身", "常规", "宽松", "直筒", "阔腿"),
    "skirt": ("修身", "常规", "宽松", "A字", "收腰"),
    "dress": ("修身", "常规", "宽松", "A字", "收腰"),
    "shoes": ("常规",),  # 鞋子不按版型细分，统一「常规」
}

#: 基础色（缺失时优先考虑补充）。
BASIC_COLORS: tuple[str, ...] = (
    "黑",
    "白",
    "灰",
    "米",
    "蓝",
    "棕",
    "藏青",
)

PRIORITIES: tuple[str, ...] = ("优先补充", "值得考虑")

MAX_SUGGESTIONS = 6
MIN_SUGGESTIONS = 3

_SKIRT_HINTS = ("裙", "skirt")


class AdvisorViolation(ValueError):
    """AI 购衣建议不合规（整份拒绝）。"""


def _is_skirt(garment: Garment) -> bool:
    text = f"{garment.name} {' '.join(garment.style_tags)}".lower()
    return any(hint.lower() in text for hint in _SKIRT_HINTS)


def advisor_category(garment: Garment) -> str:
    """把 `Category` 映射到画像统计用的类别之一（含裤子/裙子细分）。"""
    category = Category(garment.category)
    if category is Category.TOP:
        return "top"
    if category is Category.SHOES:
        return "shoes"
    if category is Category.DRESS:
        return "dress"
    if category is Category.OUTERWEAR:
        return "outerwear"
    if category is Category.BAG:
        return "bag"
    if category is Category.ACCESSORIES:
        return "accessories"
    # BOTTOM：按名称/标签细分为裙子或裤子。
    return "skirt" if _is_skirt(garment) else "trousers"


@dataclass(frozen=True)
class WardrobeProfile:
    """用户衣橱的结构化画像（只含可核验的统计）。"""

    total: int
    by_category: dict[str, int]
    by_color: dict[str, int]
    by_warmth: dict[int, int]
    by_fit: dict[str, int]
    #: 颜色 × 类别的组合计数，用于判断“某类别缺某颜色”。
    category_colors: dict[str, dict[str, int]] = field(default_factory=dict)
    #: 已识别出「缺少的基础色」（某类别一个都没有）。
    missing_basic_colors: dict[str, list[str]] = field(default_factory=dict)

    @property
    def has_enough_data(self) -> bool:
        """至少有两件衣物，且至少覆盖两个类别，才谈得上“补充”。"""
        return self.total >= 2 and len([c for c, n in self.by_category.items() if n]) >= 2


def _normalize_color(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    return text or None


def _color_family(color: str) -> str:
    """把「深蓝」「藏青色」等归到基础色族；识别不了就原样。"""
    for basic in BASIC_COLORS:
        if basic in color:
            return basic
    return color


def analyze(garments: Iterable[Garment]) -> WardrobeProfile:
    """从衣物列表生成画像。空列表返回全零画像（`has_enough_data=False`）。"""
    materialized = list(garments)
    by_category: Counter[str] = Counter()
    by_color: Counter[str] = Counter()
    by_warmth: Counter[int] = Counter()
    by_fit: Counter[str] = Counter()
    category_colors: dict[str, Counter[str]] = {}

    for garment in materialized:
        category = advisor_category(garment)
        by_category[category] += 1

        color = _normalize_color(garment.color)
        if color is not None:
            by_color[color] += 1
            category_colors.setdefault(category, Counter())[_color_family(color)] += 1

        if garment.warmth_level is not None:
            by_warmth[garment.warmth_level] += 1

        for tag in garment.style_tags:
            if tag in ALLOWED_FITS:
                by_fit[tag] += 1

    missing: dict[str, list[str]] = {}
    for category in ADVISOR_CATEGORIES:
        present = category_colors.get(category, Counter())
        absent = [color for color in BASIC_COLORS if present.get(color, 0) == 0]
        if absent:
            missing[category] = absent

    return WardrobeProfile(
        total=len(materialized),
        by_category=dict(by_category),
        by_color=dict(by_color),
        by_warmth=dict(by_warmth),
        by_fit=dict(by_fit),
        category_colors={k: dict(v) for k, v in category_colors.items()},
        missing_basic_colors=missing,
    )


def profile_as_dict(profile: WardrobeProfile) -> dict[str, Any]:
    """给模型看的画像（不含身份信息）。

    类别计数覆盖全部七类：让模型知道用户已有多少外套/包/配饰，
    避免建议「再买一个包」这类重复补充。建议本身仍只允许五类。
    """
    return {
        "total": profile.total,
        "category_counts": {
            CATEGORY_LABELS[c]: profile.by_category.get(c, 0)
            for c in PROFILE_CATEGORIES
        },
        "color_counts": profile.by_color,
        "warmth_counts": {str(k): v for k, v in sorted(profile.by_warmth.items())},
        "fit_counts": profile.by_fit,
        "missing_basic_colors_by_category": {
            CATEGORY_LABELS[c]: colors
            for c, colors in profile.missing_basic_colors.items()
            if colors
        },
    }


# ---- 建议校验 ----


@dataclass(frozen=True)
class Suggestion:
    name: str
    category: str
    color: str
    warmth_level: int
    fit: str
    priority: str
    reason: str
    gap: str


def _non_empty_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def parse_suggestions(raw: Any, *, profile: WardrobeProfile) -> tuple[Suggestion, ...]:
    """校验模型返回的建议列表；任一非法整份拒绝。

    允许空列表（衣橱资料不足时模型应返回空），由调用方转成“资料不足”。
    """
    if not isinstance(raw, list):
        raise AdvisorViolation("suggestions 必须是数组")
    if len(raw) > MAX_SUGGESTIONS:
        raise AdvisorViolation(f"suggestions 最多 {MAX_SUGGESTIONS} 条")

    suggestions: list[Suggestion] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise AdvisorViolation(f"suggestions[{index}] 必须是对象")

        name = _non_empty_str(item.get("name"))
        if name is None:
            raise AdvisorViolation(f"suggestions[{index}] 缺少 name")

        category = _non_empty_str(item.get("category"))
        if category not in ADVISOR_CATEGORIES:
            raise AdvisorViolation(
                f"suggestions[{index}] 类别非法：{category!r}"
            )

        color = _non_empty_str(item.get("color"))
        if color is None:
            raise AdvisorViolation(f"suggestions[{index}] 缺少 color")

        warmth = item.get("warmth_level")
        if isinstance(warmth, bool) or not isinstance(warmth, int) or not 1 <= warmth <= 5:
            raise AdvisorViolation(
                f"suggestions[{index}] warmth_level 必须是 1–5 的整数"
            )

        fit = _non_empty_str(item.get("fit"))
        allowed_for_category = FITS_BY_CATEGORY[category]
        if fit is None or fit not in ALLOWED_FITS:
            raise AdvisorViolation(
                f"suggestions[{index}] 版型非法：{fit!r}（允许 {', '.join(ALLOWED_FITS)}）"
            )
        if fit not in allowed_for_category:
            raise AdvisorViolation(
                f"suggestions[{index}] 的版型 {fit!r} 不适用于类别 {category!r}"
                f"（允许 {', '.join(allowed_for_category)}）"
            )

        priority = _non_empty_str(item.get("priority"))
        if priority not in PRIORITIES:
            raise AdvisorViolation(
                f"suggestions[{index}] 优先级非法：{priority!r}"
            )

        reason = _non_empty_str(item.get("reason"))
        gap = _non_empty_str(item.get("gap"))
        if reason is None or gap is None:
            raise AdvisorViolation(
                f"suggestions[{index}] 必须同时给出 reason 与 gap"
            )

        key = (category, name.replace(" ", ""))
        if key in seen:
            raise AdvisorViolation(f"suggestions[{index}] 是重复建议：{name}")
        seen.add(key)

        suggestions.append(
            Suggestion(
                name=name,
                category=category,
                color=color,
                warmth_level=warmth,
                fit=fit,
                priority=priority,
                reason=reason,
                gap=gap,
            )
        )

    return tuple(suggestions)


__all__ = [
    "ADVISOR_CATEGORIES",
    "PROFILE_CATEGORIES",
    "ALLOWED_FITS",
    "FITS_BY_CATEGORY",
    "AdvisorViolation",
    "BASIC_COLORS",
    "CATEGORY_LABELS",
    "MAX_SUGGESTIONS",
    "MIN_SUGGESTIONS",
    "PRIORITIES",
    "Suggestion",
    "WardrobeProfile",
    "advisor_category",
    "analyze",
    "parse_suggestions",
    "profile_as_dict",
]
