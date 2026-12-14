"""购衣建议的提示词与解析（D29，Shopping Advisor；DeepSeek）。

职责与既有 `ai/prompt.py` 一致：本模块只渲染提示词、解析并做**格式**检查；
业务校验（类别/版型白名单、重复、优先级）在 `core/advisor.py`。

隐私：提示词只含结构化衣橱画像（数量/颜色/保暖/版型统计），不含用户名、
用户 ID、地点、坐标、价格或任何衣物 ID。
"""

from __future__ import annotations

import json
from typing import Any

from app.core.advisor import (
    ADVISOR_CATEGORIES,
    CATEGORY_LABELS,
    MAX_SUGGESTIONS,
    PRIORITIES,
    WardrobeProfile,
    profile_as_dict,
)

SYSTEM_PROMPT = """你是一名严谨的私人购衣顾问。用户会给出他本人衣橱的结构化统计
（类别、颜色、保暖等级、版型的数量分布，以及各类别缺失的基础色）。

你的任务：基于这份统计，建议用户值得补充购买的衣物（3–6 件），帮助补齐
衣橱缺口、增加搭配可能。你不是在推荐具体品牌或商品。

必须遵守：
一、只能依据给定统计，不得编造用户衣橱里已有的具体衣物或假设其风格。
二、每条建议必须是一个**类别 + 颜色 + 保暖等级 + 版型**的具体组合，
   并说明它填补了当前衣橱的什么缺口（gap）。
   name 要简短具体，形如「黑色直筒长裤」「白色宽松上衣」，不要把厚度、
   版型、颜色重复堆进名字里。
三、类别只能是：上衣、裤子、裙子、鞋子、连衣裙（分别对应 top、trousers、
   skirt、shoes、dress）。衣橱统计里还会出现外套、包、配饰的数量，
   它们只用于帮助你判断缺口，**不得**作为建议的 category。
四、保暖等级是 1–5 的整数，1 最薄、5 最厚；要与该类别现有分布相比有补充意义，
   不要推荐用户已经堆了很多的同类同级衣物。
五、版型必须与类别匹配：上衣只能 修身/常规/宽松/Oversized；裤子只能
   修身/常规/宽松/直筒/阔腿；裙子与连衣裙只能 修身/常规/宽松/A字/收腰；
   鞋子统一填「常规」（鞋子不按版型细分）。
六、优先级只能是：优先补充、值得考虑。
七、不要推荐与用户已有颜色高度重复、或彼此之间几乎相同的条目；不得重复。
八、若衣橱资料不足以给出有依据的建议，返回空数组，不要勉强凑数。

只输出一个 JSON 对象，不要 Markdown，不要解释文字：
{{"suggestions": [
  {{"name": "<例如：黑色短袖上衣>",
    "category": "top|trousers|skirt|shoes|dress",
    "color": "<主色中文名>",
    "warmth_level": 1,
    "fit": "<版型>",
    "priority": "优先补充|值得考虑",
    "reason": "<一句话理由>",
    "gap": "<当前衣橱的具体缺口>"}}
]}}
"""


def build_user_prompt(profile: WardrobeProfile) -> str:
    payload = json.dumps(profile_as_dict(profile), ensure_ascii=False, indent=2)
    return "\n".join(
        [
            "以下是我衣橱的结构化统计（JSON）：",
            payload,
            "",
            f"请据此给出 {3}–{MAX_SUGGESTIONS} 条购衣建议；资料不足就返回空数组。",
            "类别标签对应：" + "、".join(
                f"{CATEGORY_LABELS[c]}={c}" for c in ADVISOR_CATEGORIES
            ),
            "优先级允许：" + "、".join(PRIORITIES),
        ]
    )


class AdvisorFormatError(ValueError):
    """模型输出不是合法的建议 JSON（整份拒绝）。"""


def parse_raw(content: str) -> Any:
    """把模型原文解析成 `suggestions` 列表；结构不对抛 `AdvisorFormatError`。"""
    if not isinstance(content, str) or not content.strip():
        raise AdvisorFormatError("模型返回为空")
    try:
        data = json.loads(content)
    except (ValueError, TypeError) as exc:
        raise AdvisorFormatError("模型返回的不是合法 JSON") from exc
    if not isinstance(data, dict) or "suggestions" not in data:
        raise AdvisorFormatError("模型返回缺少 suggestions 字段")
    if not isinstance(data["suggestions"], list):
        raise AdvisorFormatError("suggestions 必须是数组")
    return data["suggestions"]


__all__ = [
    "AdvisorFormatError",
    "SYSTEM_PROMPT",
    "build_user_prompt",
    "parse_raw",
]
