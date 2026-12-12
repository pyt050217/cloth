"""视觉识别的输入/输出结构（第六阶段）。

只定义数据形状，不碰网络/数据库/文件系统。

图片输入的关键约束：

- `VisionImage` 的字节来自**服务端预处理后的内容**（Pillow 解码、剥 EXIF、
  重新编码之后的字节），不是客户端原始上传；客户端坐标一律不进入这里。
- MIME 只接受 JPEG/PNG/WebP（MVD §13.7 定案）；
- 单张 ≤ 5 MB（MVD §13.7）；张数按 kind 限制（单件 1–3、日常 1–8）。

输出侧的 `Region` 是 Parser 的结果：坐标已经过**服务端**图片尺寸校验，
`suggested_*` 字段是模型的**建议值**，不构成正式数据。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from enum import Enum
from typing import Any

from app.ai.vision.errors import VisionRequestError

#: MVD §13.7 定案：单张 5 MB。
MAX_IMAGE_BYTES = 5 * 1024 * 1024
#: vision-clothing-architecture.md §13.9：裁剪短边 ≥ 128 px。
MIN_CROP_SIDE = 128
#: vision-api-contract.md §2：单次请求合计 ≤ 20 MB。
MAX_TOTAL_BYTES = 20 * 1024 * 1024

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


class VisionKind(str, Enum):
    """两种识别入口；决定图片张数上限与提示词。"""

    SINGLE_GARMENT = "single_garment"
    DAILY_PHOTO = "daily_photo"

    def __str__(self) -> str:  # pragma: no cover - 便于打印
        return str(self.value)


#: 各 kind 的图片张数范围（vision-api-contract.md §2/§6）。
IMAGE_LIMITS: dict[VisionKind, tuple[int, int]] = {
    VisionKind.SINGLE_GARMENT: (1, 3),
    VisionKind.DAILY_PHOTO: (1, 8),
}


@dataclass(frozen=True)
class ImageSize:
    """一张图片的像素尺寸；**由服务端解码结果提供**，不来自模型或客户端。"""

    width: int
    height: int

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise VisionRequestError(f"图片尺寸 {name} 必须是整数")
            if value <= 0:
                raise VisionRequestError(f"图片尺寸 {name} 必须为正")


@dataclass(frozen=True)
class VisionImage:
    """一张待识别图片：已预处理的字节 + 真实 MIME。"""

    data: bytes
    mime_type: str

    def __post_init__(self) -> None:
        if not isinstance(self.data, (bytes, bytearray)) or not self.data:
            raise VisionRequestError("图片内容不能为空")
        if self.mime_type not in ALLOWED_IMAGE_MIME_TYPES:
            raise VisionRequestError(f"不支持的图片类型：{self.mime_type!r}")

    @property
    def byte_size(self) -> int:
        return len(self.data)

    @property
    def data_url(self) -> str:
        """OpenAI 兼容视觉协议要求的 Base64 Data URL（不外链，见 §3.5）。"""
        encoded = base64.b64encode(self.data).decode("ascii")
        return f"data:{self.mime_type};base64,{encoded}"


@dataclass(frozen=True)
class VisionRequest:
    """一次识别请求。

    `images` 的顺序就是提示词里引用的 `image_index`（从 0 开始）。
    """

    kind: VisionKind
    images: tuple[VisionImage, ...]
    #: 服务端解码出的每张图 (宽, 高)，顺序与 `images` 一致。
    #: 只用于在提示词里告诉模型真实像素边界（模型看不到精确尺寸，
    #: 不告诉它就常按更大画布给坐标，服务端会整份丢弃）。可选。
    sizes: tuple[tuple[int, int], ...] | None = None
    json_object: bool = True
    max_tokens: int | None = None
    temperature: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.kind, VisionKind):
            raise VisionRequestError("kind 必须是 VisionKind")
        if not self.images:
            raise VisionRequestError("至少需要一张图片")
        low, high = IMAGE_LIMITS[self.kind]
        if not low <= len(self.images) <= high:
            raise VisionRequestError(
                f"{self.kind.value} 需要 {low}–{high} 张图片，收到 {len(self.images)} 张"
            )
        for index, image in enumerate(self.images):
            if not isinstance(image, VisionImage):
                raise VisionRequestError(f"images[{index}] 不是 VisionImage")
            if image.byte_size > MAX_IMAGE_BYTES:
                raise VisionRequestError(
                    f"images[{index}] 超过单张 5 MB 上限（{image.byte_size} 字节）"
                )
        total = sum(image.byte_size for image in self.images)
        if total > MAX_TOTAL_BYTES:
            raise VisionRequestError(f"图片合计超过 20 MB 上限（{total} 字节）")


@dataclass(frozen=True)
class VisionResponse:
    """解析后的稳定结构；Parser 与业务层只依赖这些字段。"""

    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None
    elapsed_seconds: float = 0.0


@dataclass(frozen=True)
class Region:
    """一条通过服务端校验的识别区域。

    坐标以原图像素计，已经过「非负 + 不越界 + 短边 ≥ 128」校验；
    这里**没有** `garment_id`——模型永远不会决定衣物身份。
    """

    image_index: int
    crop_x: int
    crop_y: int
    crop_w: int
    crop_h: int
    category: str | None = None
    color: str | None = None
    style_tags: tuple[str, ...] = ()
    warmth_level: int | None = None
    confidence: str | None = None


@dataclass(frozen=True)
class ParsedVisionOutput:
    """Parser 的最终结果：合法区域 + 给用户看的 notes。"""

    regions: tuple[Region, ...]
    notes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "regions": [
                {
                    "image_index": region.image_index,
                    "crop": {
                        "x": region.crop_x,
                        "y": region.crop_y,
                        "w": region.crop_w,
                        "h": region.crop_h,
                    },
                    "suggested": {
                        "category": region.category,
                        "color": region.color,
                        "style_tags": list(region.style_tags),
                        "warmth_level": region.warmth_level,
                    },
                    "confidence": region.confidence,
                }
                for region in self.regions
            ],
            "notes": list(self.notes),
        }


__all__ = [
    "ALLOWED_IMAGE_MIME_TYPES",
    "IMAGE_LIMITS",
    "MAX_IMAGE_BYTES",
    "MAX_TOTAL_BYTES",
    "MIN_CROP_SIDE",
    "ImageSize",
    "ParsedVisionOutput",
    "Region",
    "VisionImage",
    "VisionKind",
    "VisionRequest",
    "VisionResponse",
]
