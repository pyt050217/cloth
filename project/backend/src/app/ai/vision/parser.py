"""视觉输出 Parser（第六阶段）。

只吃一个 JSON 字符串 + **服务端已知的图片尺寸**，不碰网络/数据库/文件系统。

已批准规则（MVD §13.9；vision-api-contract.md §3）：

| 情形 | 处理 |
|---|---|
| 顶层不是 JSON / 不是对象 / 缺 `regions` 数组 | **整份拒绝** → `InvalidVisionResponse`（API 502） |
| 单个区域非法（非对象、图片序号非法、品类非法/缺失、坐标非法） | **只丢弃该区域** + note（T1） |
| `warmth_level` 非法或缺失 | 置 `None`，**不丢区域**（T2） |
| `regions: []` | 合法空结果 + note（T3） |
| 同一张图内 IoU > 0.8 | 视为重复，保留第一个 + note |
| 未知字段 | 忽略（向前兼容）；模型自带的 `garment_id` 不采信 |

坐标校验是**服务端**职责：模型给的 `crop` 必须满足非负、不越界、
短边 ≥ 128；图片尺寸取自服务端解码结果（`images` 参数），
绝不来自模型输出或客户端。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from app.ai.vision.errors import InvalidVisionResponse
from app.ai.vision.schemas import (
    MIN_CROP_SIDE,
    ImageSize,
    ParsedVisionOutput,
    Region,
)

#: 品类白名单。目录与 `core.models.Category` 一致，但这里**不 import core**：
#: Parser 只是格式/值域校验，视觉链路保持与业务层解耦。
# 视觉模型仍只输出这四类（提示词也只让模型输出四类）；
# outerwear / bag / accessories 由用户手动选择或后续版本扩展。
ALLOWED_CATEGORIES = ("top", "bottom", "dress", "shoes")

#: 模型可以给的可信度标签；其它值一律 None。
ALLOWED_CONFIDENCE = ("high", "medium", "low")

#: 同一张图内重复区域判定阈值（契约 §3）。
IOU_DUPLICATE_THRESHOLD = 0.8


@dataclass
class _RejectionCounter:
    """按原因累计被丢弃的区域数，最后合成一条 note。"""

    reasons: dict[str, int] = field(default_factory=dict)

    def add(self, reason: str, count: int = 1) -> None:
        if count < 1:
            return
        self.reasons[reason] = self.reasons.get(reason, 0) + count

    def notes(self) -> list[str]:
        notes: list[str] = []
        for reason, count in self.reasons.items():
            notes.append(f"已忽略 {count} 个无法采用的区域：{reason}")
        return notes


class VisionOutputParser:
    """把模型的原始回复解析成 `ParsedVisionOutput`。"""

    def parse(
        self, content: str, *, images: Sequence[ImageSize]
    ) -> ParsedVisionOutput:
        if not isinstance(content, str) or not content.strip():
            raise InvalidVisionResponse("模型返回为空")
        if not images:
            raise InvalidVisionResponse("缺少服务端图片尺寸，无法校验识别区域")

        try:
            data = json.loads(content)
        except (ValueError, TypeError) as exc:
            raise InvalidVisionResponse("模型返回的不是合法 JSON") from exc

        if not isinstance(data, Mapping):
            raise InvalidVisionResponse("模型返回的 JSON 顶层必须是对象")
        if "regions" not in data:
            raise InvalidVisionResponse("模型返回缺少 regions 字段")
        raw_regions = data["regions"]
        if not isinstance(raw_regions, list):
            raise InvalidVisionResponse("regions 必须是数组")

        rejected = _RejectionCounter()
        accepted: list[Region] = []
        for raw in raw_regions:
            region = self._parse_region(raw, images, rejected)
            if region is not None:
                accepted.append(region)

        deduped: list[Region] = []
        duplicates = 0
        for region in accepted:
            if any(
                kept.image_index == region.image_index and _iou(kept, region) > IOU_DUPLICATE_THRESHOLD
                for kept in deduped
            ):
                duplicates += 1
                continue
            deduped.append(region)
        if duplicates:
            rejected.add(
                "重复区域（与已有区域重合度过高，保留其中一个）", duplicates
            )

        notes = rejected.notes()
        if not deduped:
            notes.append("未识别到可用的衣物区域")
        return ParsedVisionOutput(regions=tuple(deduped), notes=tuple(notes))

    # ---- 单个区域 ----

    def _parse_region(
        self,
        raw: Any,
        images: Sequence[ImageSize],
        rejected: _RejectionCounter,
    ) -> Region | None:
        if not isinstance(raw, Mapping):
            rejected.add("区域结构不是对象")
            return None

        image_index = _as_index(raw.get("image_index"), len(images))
        if image_index is None:
            rejected.add("图片序号缺失或不在已提供图片范围内")
            return None

        category = _as_category(raw.get("category"))
        if category is None:
            rejected.add("品类缺失或不在 top/bottom/dress/shoes 之内")
            return None

        crop = _as_crop(raw.get("crop"), images[image_index])
        if crop is None:
            rejected.add(
                "坐标缺失、为负、越出原图边界，或短边不足 "
                f"{MIN_CROP_SIDE} 像素"
            )
            return None

        return Region(
            image_index=image_index,
            crop_x=crop[0],
            crop_y=crop[1],
            crop_w=crop[2],
            crop_h=crop[3],
            category=category,
            color=_as_optional_text(raw.get("color")),
            style_tags=_as_tags(raw.get("style_tags")),
            warmth_level=_as_warmth(raw.get("warmth_level")),
            confidence=_as_confidence(raw.get("confidence")),
        )


# ---- 字段规范化 ----


def _as_index(value: Any, image_count: int) -> int | None:
    index = _as_int(value)
    if index is None:
        return None
    if 0 <= index < image_count:
        return index
    return None


def _as_category(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    return candidate if candidate in ALLOWED_CATEGORIES else None


def _as_int(value: Any) -> int | None:
    """只接受整数；整数值的 float（如 120.0）允许并归一为 int。

    `bool` 是 `int` 的子类，必须显式排除，否则 `True` 会被当成 1。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _as_crop(value: Any, image: ImageSize) -> tuple[int, int, int, int] | None:
    if not isinstance(value, Mapping):
        return None
    x = _as_int(value.get("x"))
    y = _as_int(value.get("y"))
    w = _as_int(value.get("w"))
    h = _as_int(value.get("h"))
    if None in (x, y, w, h):
        return None
    if x < 0 or y < 0 or w < MIN_CROP_SIDE or h < MIN_CROP_SIDE:
        return None
    if x + w > image.width or y + h > image.height:
        return None
    return x, y, w, h


def _as_optional_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _as_tags(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    seen: list[str] = []
    for item in value:
        text = _as_optional_text(item)
        if text is not None and text not in seen:
            seen.append(text)
    return tuple(seen)


def _as_warmth(value: Any) -> int | None:
    number = _as_int(value)
    if number is None or not 1 <= number <= 5:
        return None
    return number


def _as_confidence(value: Any) -> str | None:
    text = _as_optional_text(value)
    return text if text in ALLOWED_CONFIDENCE else None


def _iou(a: Region, b: Region) -> float:
    """两个边界框的交并比。"""
    left = max(a.crop_x, b.crop_x)
    top = max(a.crop_y, b.crop_y)
    right = min(a.crop_x + a.crop_w, b.crop_x + b.crop_w)
    bottom = min(a.crop_y + a.crop_h, b.crop_y + b.crop_h)
    if right <= left or bottom <= top:
        return 0.0
    intersection = (right - left) * (bottom - top)
    union = a.crop_w * a.crop_h + b.crop_w * b.crop_h - intersection
    return intersection / union if union else 0.0


__all__ = [
    "ALLOWED_CATEGORIES",
    "ALLOWED_CONFIDENCE",
    "IOU_DUPLICATE_THRESHOLD",
    "VisionOutputParser",
]
