"""Prompt 构建（T2.5.2）。

Prompt **不是**安全边界：即使这里要求模型只使用候选衣物，服务端仍必须在
T2.5.3 独立验证全部输出（MVD R2）。这里只负责把输入讲清楚。

隐私：Prompt 只由 `AiInput` 渲染，而 `AiInput` 的白名单已经排除了身份、
地点、坐标、密钥。有测试钉住 Prompt 文本里不出现这些内容。
"""

from __future__ import annotations

from typing import Any

from app.ai.schemas import ACTIVITY_TAGS, AiInput

CATEGORY_LABELS: dict[str, str] = {
    "top": "上衣",
    "bottom": "下装",
    "dress": "连衣裙",
    "shoes": "鞋",
    "outerwear": "外套",
    "bag": "包",
    "accessories": "配饰",
}

SYSTEM_PROMPT = """你是一名严谨的私人穿搭助手。你的任务是根据用户当天的情况，\
从他本人的衣橱中挑选衣物，组出最多三套完整穿搭。

必须遵守的规则：

一、只能使用候选列表中出现的衣物
- 候选列表之外的衣物一概不得使用，即使你认为更合适。
- 不得编造衣物，不得虚构候选列表里没有的 ID。
- 每套穿搭的 garment_ids 只能填候选列表中真实出现的 ID。

二、品类组合规则（两条路线，各自独立成立即可；鞋是可选单品）
- 分体路线：上衣 + 下装；有合适的鞋时**可以**再加一双鞋，没有也可以。
- 连衣裙路线：连衣裙；有合适的鞋时**可以**再加一双鞋，没有也可以。
- 不得为了凑齐鞋而使用候选列表之外的衣物，也不得因为没有鞋就放弃一套本可成立的穿搭。
- 不要为了凑数把两条路线混在一起（连衣裙不得与上衣或下装同时出现）。
- 外套、包、配饰是**附加单品**：可以叠在上述任一合法路线之上，各最多一件；
  但它们不能替代上衣/下装/连衣裙，只有它们不构成一套。
- 同一套穿搭内，同一件衣物不得出现两次。
- 不同套之间可以复用同一件衣物：三套是供用户选择的替代方案，共用一条裤子是正常的。
- 但不得交出两套完全相同的搭配来凑数。

三、待洗衣物
- wash_status 为 needs_wash 的衣物属于待洗状态。
- 你可以在确实必要的时候使用它，但不得把它描述为干净、可直接穿着。
- 能在不在待洗衣物的情况下组出完整穿搭时，优先不使用待洗衣物。

四、套数
- 目标是给出三套不同的穿搭，按推荐程度排序，把最合适的放在第一套。
- 如果候选衣物不足以组出三套，就如实返回实际能组出的套数，不要为了凑数而重复或编造。
- 一套都组不出来时，返回空数组。缺少哪些品类由系统另行判断，你不需要说明。

五、输出格式
- 只输出一个 JSON 对象，不要输出任何解释性文字、不要使用 Markdown 代码块。
- JSON 结构固定为：
  {"looks": [{"garment_ids": ["<候选中的 ID>", "..."], "reason": "<一句话理由>"}]}
- looks 是数组，可以为空数组。
- 每项都必须有 garment_ids（字符串数组，至少一个元素）和 reason（非空字符串）。
- 除 looks 之外不要输出其他字段。"""


def _format_candidates(input_data: AiInput) -> str:
    if not input_data.candidates:
        return "（候选列表为空，无法组出任何穿搭）"

    lines: list[str] = []
    for candidate in input_data.candidates:
        label = CATEGORY_LABELS.get(candidate.category, candidate.category)
        parts = [
            f"id={candidate.garment_id}",
            f"品类={label}",
            f"状态={'待洗' if candidate.wash_status == 'needs_wash' else '可穿'}",
        ]
        parts.append(
            f"颜色={candidate.color}" if candidate.color else "颜色=未填写"
        )
        parts.append(
            f"保暖等级={candidate.warmth_level}/5"
            if candidate.warmth_level is not None
            else "保暖等级=未填写"
        )
        lines.append("- " + "，".join(parts))
    return "\n".join(lines)


def _format_weather(input_data: AiInput) -> str:
    weather = input_data.weather
    if weather is None:
        # AC-14：天气不可用就如实说，绝不编造数值。
        return "天气不可用（请只依据活动场景与衣物属性搭配，不要假设天气情况）"

    return (
        f"当前 {weather.temperature_c}°C，体感 {weather.apparent_temperature_c}°C，"
        f"今日 {weather.temp_min_c}~{weather.temp_max_c}°C，"
        f"降水量 {weather.precipitation_mm}mm，"
        f"降水概率 {weather.precipitation_probability}%，"
        f"风速 {weather.wind_speed_kmh}km/h，"
        f"天气代码 {weather.weather_code}"
    )


def build_user_prompt(input_data: AiInput) -> str:
    """把输入渲染成用户消息。内容只来自 `AiInput` 的白名单字段。"""
    return "\n".join(
        [
            f"活动场景：{input_data.activity_tag}",
            f"天气：{_format_weather(input_data)}",
            "",
            f"候选衣物（共 {len(input_data.candidates)} 件）：",
            _format_candidates(input_data),
            "",
            "请根据以上信息组出最多三套穿搭。",
            "只输出如下形状的 JSON，不要附带解释文字，也不要输出其他字段：",
            '{"looks": [{"garment_ids": ["<候选中的 ID>", "..."], '
            '"reason": "<一句话理由>"}]}',
        ]
    )


def build_prompt_payload(input_data: AiInput) -> dict[str, Any]:
    """便于调试/测试的结构化视图；不发送给模型。"""
    return {
        "system": SYSTEM_PROMPT,
        "user": build_user_prompt(input_data),
        "activity_tags": list(ACTIVITY_TAGS),
        "input": input_data.as_dict(),
    }


__all__ = [
    "CATEGORY_LABELS",
    "SYSTEM_PROMPT",
    "build_prompt_payload",
    "build_user_prompt",
]
