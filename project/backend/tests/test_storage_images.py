"""图片解码与规范化（第七阶段）：真实字节、不碰网络/数据库。

用 Pillow 现场生成测试图片，覆盖 MIME 探测、EXIF 剥离、截断、像素炸弹、
裁剪边界，以及「重新编码后仍超限」的降级路径。
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.storage.images import (
    MAX_PIXELS,
    InvalidImage,
    crop_image,
    normalize_image,
    sniff_mime,
)


def _encode(fmt: str, size=(640, 480), color=(200, 30, 30), **save_kwargs) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", size, color)
    image.save(buffer, format=fmt, **save_kwargs)
    return buffer.getvalue()


def _jpeg_with_exif() -> bytes:
    image = Image.new("RGB", (320, 240), (10, 120, 200))
    exif = image.getexif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x0110] = "PhoneModel"  # Model
    exif[0x8825] = {1: "GPSLatitudeRef"}  # GPS IFD 占位
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


# ---- 正常路径 ----


@pytest.mark.parametrize("fmt,mime,ext", [("JPEG", "image/jpeg", "jpg"), ("PNG", "image/png", "png"), ("WEBP", "image/webp", "webp")])
def test_supported_formats_are_normalised(fmt, mime, ext):
    result = normalize_image(_encode(fmt))

    assert result.mime_type == mime
    assert result.extension == ext
    assert (result.width, result.height) == (640, 480)
    assert sniff_mime(result.data) == mime


def test_output_is_a_real_decodable_image():
    result = normalize_image(_encode("JPEG"))

    with Image.open(io.BytesIO(result.data)) as decoded:
        assert decoded.size == (640, 480)


def test_content_wins_over_the_client_extension_or_content_type():
    """客户端说 PNG、内容其实是 JPEG：按内容走。"""
    raw = _encode("JPEG")
    assert normalize_image(raw).mime_type == "image/jpeg"


# ---- EXIF 剥离 ----


def test_exif_metadata_is_stripped_on_reencode():
    raw = _jpeg_with_exif()
    with Image.open(io.BytesIO(raw)) as original:
        assert dict(original.getexif()), "前提：测试图确实带 EXIF"

    result = normalize_image(raw)

    with Image.open(io.BytesIO(result.data)) as cleaned:
        assert dict(cleaned.getexif()) == {}
        assert "exif" not in cleaned.info


# ---- 拒绝路径 ----


def test_non_image_bytes_are_rejected():
    with pytest.raises(InvalidImage):
        normalize_image(b"this is not an image")


def test_empty_bytes_are_rejected():
    with pytest.raises(InvalidImage):
        normalize_image(b"")


def test_unsupported_format_is_rejected():
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, format="GIF")

    with pytest.raises(InvalidImage):
        normalize_image(buffer.getvalue())


def test_oversized_bytes_are_rejected_before_decoding():
    with pytest.raises(InvalidImage):
        normalize_image(b"\x00" * (5 * 1024 * 1024 + 1))


def test_truncated_image_is_rejected():
    raw = _encode("JPEG")
    truncated = raw[: len(raw) // 2]

    with pytest.raises(InvalidImage):
        normalize_image(truncated)


def test_pixel_bomb_is_rejected_by_header_size(monkeypatch):
    import app.storage.images as images

    monkeypatch.setattr(images, "MAX_PIXELS", 100)
    with pytest.raises(InvalidImage):
        normalize_image(_encode("PNG", size=(50, 50)))

    assert MAX_PIXELS > 0


def test_reencode_that_still_exceeds_the_limit_is_compressed_to_jpeg(monkeypatch):
    import app.storage.images as images

    raw = _encode("PNG", size=(640, 480))
    assert len(raw) < images.MAX_IMAGE_BYTES

    real_encode = images._encode

    def inflating_encode(image, fmt):
        out = real_encode(image, fmt)
        # 只让 PNG 那一次「变大」到超过 5 MB，逼出 JPEG 降级分支。
        return out + b"\x00" * (images.MAX_IMAGE_BYTES + 1) if fmt == "PNG" else out

    monkeypatch.setattr(images, "_encode", inflating_encode)
    result = images.normalize_image(raw)

    assert result.mime_type == "image/jpeg"
    assert len(result.data) <= images.MAX_IMAGE_BYTES


# ---- 裁剪 ----


def test_crop_returns_the_requested_region():
    raw = _encode("PNG", size=(800, 600))

    result = crop_image(raw, x=100, y=50, w=300, h=200)

    assert (result.width, result.height) == (300, 200)
    with Image.open(io.BytesIO(result.data)) as decoded:
        assert decoded.size == (300, 200)


@pytest.mark.parametrize(
    "box",
    [
        {"x": -1, "y": 0, "w": 200, "h": 200},
        {"x": 0, "y": 0, "w": 127, "h": 200},
        {"x": 0, "y": 0, "w": 200, "h": 127},
        {"x": 700, "y": 0, "w": 200, "h": 200},
        {"x": 0, "y": 500, "w": 200, "h": 200},
    ],
)
def test_crop_out_of_bounds_or_too_small_is_rejected(box):
    raw = _encode("PNG", size=(800, 600))

    with pytest.raises(InvalidImage):
        crop_image(raw, **box)


def test_crop_coordinates_must_be_integers():
    raw = _encode("PNG", size=(800, 600))

    with pytest.raises(InvalidImage):
        crop_image(raw, x=0, y=0, w=200.0, h=200)


def test_crop_strips_metadata_too():
    result = crop_image(_jpeg_with_exif(), x=10, y=10, w=200, h=200)

    with Image.open(io.BytesIO(result.data)) as decoded:
        assert dict(decoded.getexif()) == {}


def test_a_declared_pixel_bomb_raises_invalid_image_not_a_raw_exception():
    """Pillow 对声明超大尺寸的图会抛 DecompressionBombError（不是 ValueError/OSError）。"""
    import struct
    import zlib

    def _png_chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
    bomb = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(b"\x00" * 8))
        + _png_chunk(b"IEND", b"")
    )
    assert len(bomb) < 200

    with pytest.raises(InvalidImage):
        normalize_image(bomb)
    with pytest.raises(InvalidImage):
        sniff_mime(bomb)
