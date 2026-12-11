"""图片解码与规范化（第七阶段；MVD §13.7 / D12″）。

唯一职责：把客户端上传的字节变成「服务端可信」的图片：

- **按真实内容识别格式**（Pillow 探针），不信 `Content-Type` 或扩展名；
- 只接受 JPEG / PNG / WebP；
- 拒绝截断/解码失败、像素炸弹（解码头里的尺寸超上限）；
- **重新编码以剥掉 EXIF**（GPS、设备信息），不把元数据带进后续流程；
- 返回重新编码后的字节、真实 MIME、扩展名与像素尺寸。

不碰数据库、不碰网络、不决定存储路径（那是 `storage/photos.py`）。

裁剪坐标永远由**服务端**提供：`crop_image()` 只接受已校验的整数框，
不读客户端提交的坐标。
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

#: Pillow 对「声明的像素数过大」的图片会抛 DecompressionBombError；它不是
#: ValueError/OSError 的子类，必须显式捕获，否则会变成 500。
_DECODE_ERRORS = (
    UnidentifiedImageError,
    OSError,
    ValueError,
    SyntaxError,
    Image.DecompressionBombError,
)

#: 单张上限 5 MB（MVD §13.7 定案）。上传与重编码后的结果都必须满足。
MAX_IMAGE_BYTES = 5 * 1024 * 1024
#: 像素炸弹防护：超过 4000 万像素直接拒绝（约 8000×5000）。
MAX_PIXELS = 40_000_000
#: 裁剪短边下限（MVD §13.7）。
MIN_CROP_SIDE = 128

#: Pillow 的格式名 → (MIME, 扩展名)。本项目的白名单。
_ALLOWED_FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

_JPEG_QUALITY = 88


class InvalidImage(ValueError):
    """图片不可用：格式不支持、解码失败、截断、像素超限或处理后仍过大。"""


@dataclass(frozen=True)
class NormalizedImage:
    """服务端重新编码后的图片；后续流程只用这些字段。"""

    data: bytes
    mime_type: str
    extension: str
    width: int
    height: int

    @property
    def byte_size(self) -> int:
        return len(self.data)


def normalize_image(
    raw: bytes, *, max_bytes: int | None = None
) -> NormalizedImage:
    """解码 → 校验 → 剥元数据 → 重新编码。

    失败一律抛 `InvalidImage`，调用方转成 400；不抛出 Pillow 的原始异常，
    避免把内部细节（库名、路径）带进响应。

    `max_bytes` 默认在**调用时**读取模块常量 `MAX_IMAGE_BYTES`，
    这样测试替换上限时不用改函数签名。
    """
    max_bytes = MAX_IMAGE_BYTES if max_bytes is None else max_bytes
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise InvalidImage("图片内容为空")
    if len(raw) > max_bytes:
        raise InvalidImage(f"单张图片超过 {max_bytes // (1024 * 1024)} MB 上限")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            width, height = probe.size
    except Image.DecompressionBombError:
        raise InvalidImage("图片像素超过上限") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise InvalidImage("无法识别的图片格式") from None

    if fmt not in _ALLOWED_FORMATS:
        raise InvalidImage("只支持 JPEG / PNG / WebP 图片")
    if width <= 0 or height <= 0:
        raise InvalidImage("图片尺寸非法")
    if width * height > MAX_PIXELS:
        raise InvalidImage(f"图片像素超过上限（{MAX_PIXELS}）")

    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.load()  # 触发完整解码：截断文件在这里失败
            clean = _clean_copy(image)
    except Image.DecompressionBombError:
        raise InvalidImage("图片像素超过上限") from None
    except _DECODE_ERRORS:
        raise InvalidImage("图片已损坏或无法解码") from None

    mime_type, extension = _ALLOWED_FORMATS[fmt]
    encoded = _encode(clean, fmt)
    if len(encoded) > max_bytes:
        # 重新编码偶尔会变大（例如照片存成 PNG）。退一步用 JPEG 重新压缩，
        # 保证交给视觉模型的字节始终低于单张上限；MIME 随之更新。
        encoded = _encode(_flatten_to_rgb(clean), "JPEG")
        mime_type, extension = _ALLOWED_FORMATS["JPEG"]
        if len(encoded) > max_bytes:
            raise InvalidImage("图片处理后仍超过单张大小上限")

    return NormalizedImage(
        data=encoded,
        mime_type=mime_type,
        extension=extension,
        width=clean.width,
        height=clean.height,
    )


def sniff_mime(raw: bytes) -> str:
    """只看文件头判断 MIME，用于读取已存文件时设置响应头。"""
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
    except Image.DecompressionBombError:
        raise InvalidImage("图片像素超过上限") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise InvalidImage("无法识别的图片格式") from None
    if fmt not in _ALLOWED_FORMATS:
        raise InvalidImage("只支持 JPEG / PNG / WebP 图片")
    return _ALLOWED_FORMATS[fmt][0]


def crop_image(
    raw: bytes, *, x: int, y: int, w: int, h: int
) -> NormalizedImage:
    """按**服务端已校验**的整数框裁剪，并重新编码（同样剥元数据）。

    额外再校验一次边界：调用方即便传错，也不会裁出越界框或空图。
    """
    for name, value in (("x", x), ("y", y), ("w", w), ("h", h)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidImage(f"裁剪坐标 {name} 必须是整数")
    if x < 0 or y < 0 or w < MIN_CROP_SIDE or h < MIN_CROP_SIDE:
        raise InvalidImage("裁剪区域过小或为负")

    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            if x + w > image.width or y + h > image.height:
                raise InvalidImage("裁剪区域越出原图边界")
            fmt = image.format
            cropped = image.crop((x, y, x + w, y + h))
            clean = _clean_copy(cropped)
    except InvalidImage:
        raise
    except Image.DecompressionBombError:
        raise InvalidImage("图片像素超过上限") from None
    except _DECODE_ERRORS:
        raise InvalidImage("图片已损坏或无法解码") from None

    if fmt not in _ALLOWED_FORMATS:
        raise InvalidImage("只支持 JPEG / PNG / WebP 图片")
    mime_type, extension = _ALLOWED_FORMATS[fmt]
    encoded = _encode(clean, fmt)
    if len(encoded) > MAX_IMAGE_BYTES:
        encoded = _encode(_flatten_to_rgb(clean), "JPEG")
        mime_type, extension = _ALLOWED_FORMATS["JPEG"]

    return NormalizedImage(
        data=encoded,
        mime_type=mime_type,
        extension=extension,
        width=clean.width,
        height=clean.height,
    )


def _clean_copy(image: Image.Image) -> Image.Image:
    """从像素重建一张图，丢掉所有元数据（EXIF / ICC / 文本块）。

    `Image.copy()` 会保留 `info`，所以不用它；`frombytes` 只带走像素。
    """
    mode = image.mode
    if mode == "P":
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    elif mode in {"CMYK", "YCbCr", "LAB", "HSV", "I", "F", "I;16", "I;16B"}:
        image = image.convert("RGB")
    elif mode not in {"RGB", "RGBA", "L", "LA"}:
        image = image.convert("RGB")
    return Image.frombytes(image.mode, image.size, image.tobytes())


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """把带透明通道的图铺白底，供 JPEG 编码。"""
    if image.mode in {"RGBA", "LA"}:
        background = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def _encode(image: Image.Image, fmt: str) -> bytes:
    buffer = io.BytesIO()
    if fmt == "JPEG":
        image = _flatten_to_rgb(image)
        # 不传 exif：JPEG 保存时就不会写入 EXIF 段。
        image.save(buffer, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
    elif fmt == "PNG":
        image.save(buffer, format="PNG", optimize=True)
    else:  # WEBP
        image.save(buffer, format="WEBP", quality=90, method=4)
    return buffer.getvalue()


__all__ = [
    "MAX_IMAGE_BYTES",
    "MAX_PIXELS",
    "MIN_CROP_SIDE",
    "InvalidImage",
    "NormalizedImage",
    "crop_image",
    "normalize_image",
    "sniff_mime",
]
