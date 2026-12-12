"""真实 Qwen 视觉冒烟（第六阶段，手工执行）。

    cd project/backend && .venv/bin/python scripts/vision_smoke.py <图片> [--kind single_garment|daily_photo]

规则（MVD §9 / vision-test-plan.md §3）：

- 配置不完整时**不发起任何请求**，只打印 `VISION_*` 的 SET/MISSING 与退出码 2。
- 只报告 HTTP 状态、耗时、token 计数与**模型实际输出**（截断），不打印密钥与图片字节。
- 失败如实打印，不伪造成成功；退出码非 0。
- 图片只从命令行给出的本地路径读取，不上传任何其他数据。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

# 允许 `python scripts/vision_smoke.py` 直接运行（src 布局未安装时）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.ai.vision.client import (  # noqa: E402
    QwenVisionClient,
    VisionRequest,
    describe_vision_env,
)
from app.ai.vision.errors import (  # noqa: E402
    InvalidVisionResponse,
    VisionError,
    VisionRequestError,
    VisionUnavailable,
)
from app.ai.vision.parser import VisionOutputParser  # noqa: E402
from app.ai.vision.schemas import ImageSize, VisionImage, VisionKind  # noqa: E402
from app.settings import SettingsError, load_vision_settings  # noqa: E402

MIME_BY_SUFFIX = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

MAX_OUTPUT_CHARS = 4000


def _load_images(paths: list[str]) -> list[VisionImage]:
    images: list[VisionImage] = []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise SystemExit(f"图片不存在：{raw}")
        mime = MIME_BY_SUFFIX.get(path.suffix.lower())
        if mime is None:
            raise SystemExit(f"不支持的扩展名（只接受 JPEG/PNG/WebP）：{raw}")
        images.append(VisionImage(data=path.read_bytes(), mime_type=mime))
    return images


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="真实 Qwen 视觉识别冒烟")
    parser.add_argument("images", nargs="+", help="1–8 张本地图片路径")
    parser.add_argument(
        "--kind",
        choices=[k.value for k in VisionKind],
        default=VisionKind.DAILY_PHOTO.value,
    )
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)

    env_status = describe_vision_env()
    print("VISION_* :", " ".join(f"{k}={'SET' if v else 'MISSING'}" for k, v in env_status.items()))
    if not all(env_status.values()):
        print("配置不完整：未发起任何请求。", file=sys.stderr)
        return 2
    print(
        "DEEPSEEK_* :",
        " ".join(
            f"{name}={'SET' if (os.environ.get(name) or '').strip() else 'MISSING'}"
            for name in ("DEEPSEEK_BASE_URL", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL")
        ),
    )

    try:
        settings = load_vision_settings()
    except SettingsError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    try:
        images = _load_images(args.images)
        # 与真实链路一致：把服务端已知的图片尺寸告诉模型。
        sizes = tuple(
            (int(i["width"]), int(i["height"])) for i in _probe_sizes(images)
        )
        request = VisionRequest(
            kind=VisionKind(args.kind), images=tuple(images), sizes=sizes
        )
    except (VisionRequestError, SystemExit) as exc:
        print(f"请求未发出：{exc}", file=sys.stderr)
        return 2

    client = QwenVisionClient(settings=settings, timeout=args.timeout)
    host = urllib.parse.urlparse(settings.base_url).hostname
    print(f"base_url_host={host} model={settings.model} kind={args.kind} images={len(images)}")
    started = time.monotonic()
    try:
        response = client.detect(request)
    except VisionUnavailable as exc:
        elapsed = time.monotonic() - started
        print(f"FAIL elapsed={elapsed:.2f}s error=VisionUnavailable: {exc}", file=sys.stderr)
        return 1
    except InvalidVisionResponse as exc:
        elapsed = time.monotonic() - started
        print(f"FAIL elapsed={elapsed:.2f}s error=InvalidVisionResponse: {exc}", file=sys.stderr)
        return 1

    elapsed = time.monotonic() - started
    print(
        f"HTTP status=200 elapsed={elapsed:.2f}s "
        f"prompt_tokens={response.prompt_tokens} "
        f"completion_tokens={response.completion_tokens} "
        f"finish={response.finish_reason}"
    )
    raw = response.content
    print("---- raw model output ----")
    print(raw[:MAX_OUTPUT_CHARS] + ("…（截断）" if len(raw) > MAX_OUTPUT_CHARS else ""))

    # 解析需要服务端已知的图片尺寸。冒烟脚本用 Pillow 读真实尺寸——
    # 真实链路里这些尺寸来自上传层的 Pillow 预处理结果（下一阶段），
    # 永远不来自模型输出或客户端。
    sizes = tuple(
        ImageSize(int(i.get("width", 4096)), int(i.get("height", 4096)))
        for i in _probe_sizes(images)
    )
    try:
        parsed = VisionOutputParser().parse(raw, images=sizes)
    except InvalidVisionResponse as exc:
        print(f"PARSER REJECTED: {exc}", file=sys.stderr)
        return 1

    print(f"---- parsed: regions={len(parsed.regions)} notes={len(parsed.notes)} ----")
    print(json.dumps(_as_json(parsed), ensure_ascii=False, indent=2))
    print(f"PASS regions={len(parsed.regions)} notes={json.dumps(list(parsed.notes), ensure_ascii=False)}")
    return 0


def _probe_sizes(images: list[VisionImage]) -> list[dict[str, int]]:
    """冒烟用：用 Pillow 读真实尺寸（仅本脚本用，client/parser 不依赖 Pillow）。"""
    from io import BytesIO

    from PIL import Image

    sizes = []
    for image in images:
        with Image.open(BytesIO(image.data)) as decoded:
            sizes.append({"width": decoded.width, "height": decoded.height})
    return sizes


def _as_json(parsed) -> dict:
    return {
        "regions": [
            {
                "image_index": region.image_index,
                "category": region.category,
                "color": region.color,
                "style_tags": list(region.style_tags),
                "warmth_level": region.warmth_level,
                "confidence": region.confidence,
                "crop": {
                    "x": region.crop_x,
                    "y": region.crop_y,
                    "w": region.crop_w,
                    "h": region.crop_h,
                },
            }
            for region in parsed.regions
        ],
        "notes": list(parsed.notes),
    }


if __name__ == "__main__":
    raise SystemExit(main())
