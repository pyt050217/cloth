"""视觉识别提示词（第六阶段）。

Prompt **不是**安全边界：模型给的任何属性都只是建议，Parser 仍会独立校验
（T1/T2/T3），裁剪坐标也会由服务端重新校验并用服务端保存的坐标执行。

两种入口各一套 system prompt：

- `single_garment`：1–3 张同一件衣物的照片 → 识别整件衣物的属性；
- `daily_photo`：1–8 张日常穿搭照片 → 定位照片中的衣物区域，
  输出坐标由模型给，但服务端会校验。

共同约束：

- 只输出 JSON，不要 Markdown；
- `image_index` 必须指向实际提供的图片（从 0 开始）；
- 不推断材质、品牌、价格、购买时间、洗涤状态、衣物归属；
- 保暖等级只给建议，不确定就填 `null`，**不得编造**；
- 不输出 `garment_id` 或任何身份信息。
"""

from __future__ import annotations

from typing import Any, Sequence

from app.ai.vision.schemas import VisionKind

CATEGORY_VALUES = ("top", "bottom", "dress", "shoes")

_OUTPUT_SPEC = """输出格式（只输出一个 JSON 对象，不要 Markdown、不要解释文字）：
{
  "regions": [
    {
      "image_index": <从 0 开始的整数，对应你收到的图片顺序>,
      "category": "top" | "bottom" | "dress" | "shoes",
      "color": "<主色的中文名称，例如 藏青；判断不了填 null>",
      "style_tags": ["<版型/款式标签，例如 针织、圆领、宽松>"],
      "warmth_level": <1 到 5 的整数，1 最薄、5 最厚；判断不了填 null>,
      "confidence": "high" | "medium" | "low",
      "crop": {"x": <整数>, "y": <整数>, "w": <整数>, "h": <整数>}
    }
  ]
}
crop 是该衣物在原图中的像素边界框，左上角为原点；x/y 为非负整数，
w/h 为宽高整数，且必须完整落在图片范围内，短边不小于 128 像素。
**坐标必须以原图像素为准**（用户消息会给出每张图的实际宽高）；
输入只有一张图且是单件衣物时，crop 用整张图的 0,0,宽,高 即可。
识别不到任何衣物时输出 {"regions": []}。"""

SYSTEM_PROMPTS: dict[VisionKind, str] = {
    VisionKind.SINGLE_GARMENT: f"""你是一名严谨的衣物属性识别助手。用户会提供同一件衣物的 1–3 张照片。

任务：判断这件衣物的品类、主色、版型/款式标签，并给出保暖等级建议。

必须遵守：
- 只识别照片里清晰可见的那一件衣物；照片里还出现其它衣物时不要单独列出。
- category 只能是 {", ".join(CATEGORY_VALUES)} 之一；拿不准时选择最接近的一项。
- 不推断材质成分、品牌、价格、购买时间、洗涤状态，也不判断衣物是否属于用户。
- 保暖等级只是建议值；证据不足就填 null，不要编造。
- 不输出 garment_id、用户信息或任何额外字段。

{_OUTPUT_SPEC}""",
    VisionKind.DAILY_PHOTO: f"""你是一名严谨的穿搭照片识别助手。用户会提供 1–8 张日常照片。

任务：在每张照片中**定位每一件清晰可见的衣物**，为每件衣物各输出一个区域，
并给出品类、主色、款式标签与保暖等级建议。一张照片里可以有多件衣物。

必须遵守：
- 一件衣物一个区域；同一件衣物不要重复列出。
- **不要把一整套穿搭当成一件衣物**：上衣、下装、鞋必须分别成为独立区域。
- 同一张照片里可以出现多个同类衣物（例如两件不同的上衣），只要它们都清晰可见。
- 尽可能识别所有清晰可辨的衣物，但**不猜测**被遮挡、只露出局部或无法判断品类的衣物。
- category 只能是 {", ".join(CATEGORY_VALUES)} 之一。
- image_index 必须对应你实际收到的图片顺序，从 0 开始。
- 不推断材质成分、品牌、价格、购买时间、洗涤状态，也不判断衣物是否属于用户。
- 保暖等级只是建议值；证据不足就填 null，不要编造。
- 不输出 garment_id、用户信息或任何额外字段。

{_OUTPUT_SPEC}""",
}

USER_INSTRUCTIONS: dict[VisionKind, str] = {
    VisionKind.SINGLE_GARMENT: (
        "以上是同一件衣物的照片，共 {count} 张（image_index 从 0 开始）。"
        "{sizes}"
        "请识别这件衣物并按要求输出 JSON。"
    ),
    VisionKind.DAILY_PHOTO: (
        "以上是日常照片，共 {count} 张（image_index 从 0 开始）。"
        "{sizes}"
        "请定位每张照片中的衣物并按要求输出 JSON。某张图没有衣物时不必为它输出区域。"
    ),
}


def _size_hint(sizes: Sequence[tuple[int, int]] | None) -> str:
    """把服务端已知的每张图宽高告诉模型（坐标必须以它为边界）。

    模型看不到精确像素，不告诉它就常按自己假设的更大画布给坐标，
    服务端校验会把这些区域全部丢弃。尺寸来自服务端解码结果。
    """
    if not sizes:
        return ""
    parts = [
        f"图片 {index}：{width}×{height} 像素"
        for index, (width, height) in enumerate(sizes)
    ]
    return "每张图的像素尺寸是：" + "；".join(parts) + "。crop 必须用这些像素坐标。"


def build_user_content(
    kind: VisionKind,
    *,
    image_count: int,
    sizes: Sequence[tuple[int, int]] | None = None,
) -> list[dict[str, Any]]:
    """用户消息里的文字部分；图片部分由 client 追加。

    `image_count` 是**服务端实际发送的张数**，不是模型声称的；
    `sizes` 是服务端解码出的每张图宽高，顺序与图片一致。
    """
    return [
        {
            "type": "text",
            "text": USER_INSTRUCTIONS[kind].format(
                count=image_count, sizes=_size_hint(sizes)
            ),
        }
    ]


__all__ = [
    "CATEGORY_VALUES",
    "SYSTEM_PROMPTS",
    "USER_INSTRUCTIONS",
    "build_user_content",
]
