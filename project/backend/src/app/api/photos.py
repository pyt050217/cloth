"""照片上传与识别路由（第七阶段）。

契约见 `vision-api-contract.md` §1–§7，本阶段实现：

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/api/photos/batches` | 上传 1–8 张，创建识别批次 |
| POST | `/api/photos/batches/{id}/detect` | 调视觉模型，解析并持久化区域 |
| GET  | `/api/photos/batches/{id}` | 读取批次与区域（刷新/跨重启恢复） |
| POST | `/api/photos/batches/{id}/crops` | 按服务端保存的坐标裁剪 |
| GET  | `/api/photos/{image_id}` | 读取原图二进制（鉴权） |

安全边界（MVD §13.6 / 契约 §8A）：

- 身份只来自会话；请求里的 `user_id` 不参与判定。
- CSRF 由中间件统一处理。
- 文件一律经 `storage/images.py` 重新编码：不信客户端 MIME，不保留 EXIF。
- 落盘只经 `storage/photos.py`：UUID 文件名 + 根目录边界断言。
- 别人的、不存在的、过期的批次统一个 404。
- 坐标只来自模型输出 + 服务端按自己保存的图片尺寸校验；
  客户端提交的任何坐标都不采信。
- 不创建正式衣物；未确认草稿不会写 `garments`。
"""

from __future__ import annotations

import uuid
from typing import Any, Iterable

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from fastapi import File, Form, UploadFile
from starlette.concurrency import run_in_threadpool

from app.ai.vision.client import Client, QwenVisionClient
from app.ai.vision.errors import (
    InvalidVisionResponse,
    VisionRequestError,
    VisionUnavailable,
)
from app.ai.vision.parser import VisionOutputParser
from app.ai.vision.schemas import ImageSize, VisionImage, VisionKind, VisionRequest
from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_MODEL_OUTPUT_INVALID,
    ERROR_MODEL_UNAVAILABLE,
    ERROR_PAYLOAD_TOO_LARGE,
    ERROR_VALIDATION,
    ERROR_NOT_FOUND,
    ApiError,
)
from app.db.photo_batches import (
    Batch,
    BatchImage,
    BatchNotFound,
    BatchRegion,
    BatchStateError,
    claim_for_detection,
    create_batch,
    get_batch,
    get_batch_image,
    get_region,
    is_uuid,
    list_regions,
    replace_regions,
    set_region_crop_path,
)
from app.db.file_deletions import enqueue
from app.logging_setup import get_logger
from app.storage.images import InvalidImage, crop_image, normalize_image
from app.storage.photos import PhotoStorage, UnsafePath

router = APIRouter(prefix="/api/photos", tags=["photos"])

_log = get_logger()

#: 契约 §2：单次上传合计 ≤ 20 MB。
MAX_TOTAL_UPLOAD_BYTES = 20 * 1024 * 1024
#: 契约 §2：单张 ≤ 5 MB（与 storage.images 一致）。
MAX_SINGLE_BYTES = 5 * 1024 * 1024

#: `/crops` 一次最多处理的区域数；防止超长数组造成大量串行查询。
MAX_CROPS_PER_REQUEST = 64

#: 上传与识别时的每种 kind 允许的张数（与 VisionRequest 保持一致）。
_UPLOAD_LIMITS: dict[VisionKind, tuple[int, int]] = {
    VisionKind.SINGLE_GARMENT: (1, 3),
    VisionKind.DAILY_PHOTO: (1, 8),
}


# ---- 依赖装配 ----


def _storage(request: Request) -> PhotoStorage:
    storage = getattr(request.app.state, "photo_storage", None)
    if storage is not None:
        return storage
    from app.settings import load_upload_root

    storage = PhotoStorage(root=load_upload_root())
    request.app.state.photo_storage = storage
    return storage


def _vision_client(request: Request) -> Client:
    client = getattr(request.app.state, "vision_client", None)
    if client is not None:
        return client
    from app.settings import load_vision_settings

    client = QwenVisionClient(settings=load_vision_settings())
    request.app.state.vision_client = client
    return client


def _parser() -> VisionOutputParser:
    return VisionOutputParser()


# ---- 序列化 ----


def _replace_status(batch: Batch, status: str) -> Batch:
    """返回只改状态的副本（Batch 是 frozen dataclass）。"""
    return Batch(
        id=batch.id,
        user_id=batch.user_id,
        kind=batch.kind,
        status=status,
        created_at=batch.created_at,
        expires_at=batch.expires_at,
        images=batch.images,
    )


def _public_batch(batch: Batch) -> dict[str, Any]:
    return {
        "id": batch.id,
        "kind": batch.kind,
        "status": batch.status,
        "created_at": batch.created_at.isoformat(),
        "expires_at": batch.expires_at.isoformat(),
        "images": [
            {
                "id": image.id,
                "width": image.width,
                "height": image.height,
                "url": f"/api/photos/{image.id}",
            }
            for image in batch.images
        ],
    }


def _public_region(region: BatchRegion) -> dict[str, Any]:
    return {
        "id": region.id,
        "image_id": region.image_id,
        "crop": {
            "x": region.crop_x,
            "y": region.crop_y,
            "w": region.crop_w,
            "h": region.crop_h,
        },
        "suggested": {
            "category": region.suggested_category,
            "color": region.suggested_color,
            "style_tags": list(region.suggested_style_tags),
            "warmth_level": region.suggested_warmth_level,
        },
        "confidence": region.confidence,
        "crop_url": (
            f"/api/photos/crops/{region.id}"
            if region.crop_path is not None
            else None
        ),
        "warning": None,
    }


def _batch_payload(batch: Batch, regions: Iterable[BatchRegion], notes: list[str]) -> dict[str, Any]:
    return {
        "batch_id": batch.id,
        "kind": batch.kind,
        "status": batch.status,
        "images": _public_batch(batch)["images"],
        "regions": [_public_region(region) for region in regions],
        "notes": list(notes),
    }


# ---- 上传 ----


def _kind(value: str) -> VisionKind:
    try:
        return VisionKind(value)
    except ValueError:
        raise ApiError(
            ERROR_VALIDATION,
            "kind 只能是 single_garment 或 daily_photo",
            details={"invalid": {"kind": "只能是 single_garment 或 daily_photo"}},
        ) from None


def _validate_count(kind: VisionKind, count: int) -> None:
    low, high = _UPLOAD_LIMITS[kind]
    if not low <= count <= high:
        raise ApiError(
            ERROR_VALIDATION,
            f"{kind.value} 需要 {low}–{high} 张图片，收到 {count} 张",
            details={"invalid": {"images": f"需要 {low}–{high} 张，收到 {count} 张"}},
        )


def _read_uploads(files: list[UploadFile]) -> list[tuple[bytes, str]]:
    """边读边累计大小：单张 5 MB、合计 20 MB。超限立刻中止。"""
    payloads: list[tuple[bytes, str]] = []
    total = 0
    for upload in files:
        data = upload.file.read(MAX_SINGLE_BYTES + 1)
        if len(data) > MAX_SINGLE_BYTES:
            _log.warning("photo upload rejected: single file over 5 MB")
            raise ApiError(
                ERROR_VALIDATION,
                "单张图片超过 5 MB 上限",
                details={"invalid": {"files": "单张图片超过 5 MB"}},
            )
        total += len(data)
        if total > MAX_TOTAL_UPLOAD_BYTES:
            _log.warning("photo upload rejected: batch over 20 MB")
            raise ApiError(
                ERROR_PAYLOAD_TOO_LARGE,
                "本次上传合计超过 20 MB 上限",
            )
        payloads.append((data, upload.content_type or "application/octet-stream"))
    return payloads


def _normalize_all(payloads: list[tuple[bytes, str]]):
    try:
        return [normalize_image(data) for data, _mime in payloads]
    except InvalidImage as exc:
        # InvalidImage 的文案由我们自己写，只含格式/大小/损坏等粗分类，不含路径。
        raise ApiError(
            ERROR_VALIDATION,
            f"图片不可用：{exc}",
            details={"invalid": {"files": str(exc)}},
        ) from None


@router.post("/batches", status_code=201)
def upload_batch(
    request: Request,
    kind_str: str = Form(alias="kind", default=""),
    images: list[UploadFile] = File(default=[]),
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    kind = _kind(kind_str.strip())
    _validate_count(kind, len(images))
    payloads = _read_uploads(images)
    normalized = _normalize_all(payloads)
    # 20 MB 以**规范化后**的字节为准：重编码可能变大（例如压缩极好的 PNG），
    # 只检查原始上传字节会在 detect 阶段才失败，那时批次已经建好了。
    total_bytes = sum(image.byte_size for image in normalized)
    if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
        raise ApiError(
            ERROR_PAYLOAD_TOO_LARGE,
            "图片规范化后合计超过 20 MB 上限",
        )

    storage = _storage(request)
    user_id = current.user.id
    batch_id = str(uuid.uuid4())

    # 先落盘再写库；写库失败时文件成为可清理孤儿（由清理任务回收）。
    staged: list[dict[str, Any]] = []
    for index, image in enumerate(normalized):
        photo_id = str(uuid.uuid4())
        relative = storage.staging_original_path(
            user_id=user_id,
            batch_id=batch_id,
            photo_id=photo_id,
            extension=image.extension,
        )
        try:
            storage.write_bytes(relative, image.data)
        except (OSError, UnsafePath):
            _cleanup_files(storage, [item["original_path"] for item in staged])
            raise ApiError(
                ERROR_VALIDATION, "图片保存失败，请稍后重试"
            ) from None
        staged.append(
            {
                "original_path": relative,
                "width": image.width,
                "height": image.height,
                "byte_size": image.byte_size,
            }
        )

    try:
        # 文件已按 batch_id 落到 staging/<user>/<batch>/…，数据库行用同一个 id。
        batch = create_batch(
            conn,
            user_id=user_id,
            kind=kind.value,
            images=staged,
            batch_id=batch_id,
        )
    except Exception:
        _cleanup_files(storage, [item["original_path"] for item in staged])
        raise
    return {"batch": _public_batch(batch)}


def _cleanup_files(storage: PhotoStorage, paths: list[str]) -> None:
    for path in paths:
        try:
            storage.delete(path)
        except (OSError, UnsafePath):  # 清理失败不应掩盖原始错误
            continue


# ---- 识别 ----


def _model_images(batch: Batch, request: Request) -> tuple[VisionImage, ...]:
    """把服务端保存的原图读回来做识别输入。

    读的是**重新编码后的文件**，不是客户端原始字节；读不到说明数据不一致，
    按 404 处理而不是把半个批次送给模型。
    """
    storage = _storage(request)
    images: list[VisionImage] = []
    for image in batch.images:
        target = storage.resolve_inside(image.original_path)
        try:
            data = target.read_bytes()
        except OSError:
            raise ApiError(ERROR_NOT_FOUND, "批次图片已不可用") from None
        mime = _mime_for_path(image.original_path)
        images.append(VisionImage(data=data, mime_type=mime))
    return tuple(images)


def _mime_for_path(path: str) -> str:
    for suffix, mime in (
        (".jpg", "image/jpeg"),
        (".jpeg", "image/jpeg"),
        (".png", "image/png"),
        (".webp", "image/webp"),
    ):
        if path.lower().endswith(suffix):
            return mime
    raise ApiError(ERROR_NOT_FOUND, "批次图片已不可用")


def _call_model(
    request: Request, batch: Batch
) -> tuple[list[dict[str, Any]], list[str]]:
    kind = VisionKind(batch.kind)
    images = _model_images(batch, request)
    # 告诉模型每张图的真实像素尺寸：否则它按自己假设的更大画布给坐标，
    # 服务端校验会把这些区域全部丢弃。尺寸来自服务端保存的上传结果。
    sizes = tuple((image.width, image.height) for image in batch.images)
    try:
        vision_request = VisionRequest(kind=kind, images=images, sizes=sizes)
    except VisionRequestError:
        # 上传时按原始字节校验过一次；服务端重编码后可能变大（例如 PNG），
        # 这里按**实际要发送的字节**再校验一次。这个不一致是服务端造成的，
        # 所以提示用户重新上传，而不是含糊地说「不满足条件」。
        raise ApiError(
            ERROR_VALIDATION,
            "识别前的图片重新编码后超出限制，请压缩后重新上传",
        ) from None

    client = _vision_client(request)
    try:
        response = client.detect(vision_request)
    except VisionUnavailable:
        # 上游异常的文本可能含响应片段；不回显，统一给固定文案。
        _log.warning("vision model unavailable during detect")
        raise ApiError(ERROR_MODEL_UNAVAILABLE, "识别服务暂不可用，请稍后重试") from None
    except InvalidVisionResponse:
        _log.warning("vision model returned an invalid response")
        raise ApiError(ERROR_MODEL_OUTPUT_INVALID, "识别结果不可用，请重试") from None

    sizes = [ImageSize(width=image.width, height=image.height) for image in batch.images]
    try:
        parsed = _parser().parse(response.content, images=sizes)
    except InvalidVisionResponse:
        raise ApiError(ERROR_MODEL_OUTPUT_INVALID, "识别结果不可用，请重试") from None

    regions = [
        {
            "image_id": batch.images[region.image_index].id,
            "crop_x": region.crop_x,
            "crop_y": region.crop_y,
            "crop_w": region.crop_w,
            "crop_h": region.crop_h,
            "suggested_category": region.category,
            "suggested_color": region.color,
            "suggested_style_tags": list(region.style_tags),
            "suggested_warmth_level": region.warmth_level,
            "confidence": region.confidence,
        }
        for region in parsed.regions
    ]
    return regions, list(parsed.notes)


@router.post("/batches/{batch_id}/detect")
def detect(
    batch_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    try:
        batch = claim_for_detection(
            conn, user_id=current.user.id, batch_id=batch_id
        )
    except BatchNotFound:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在") from None
    except BatchStateError:
        raise ApiError(
            ERROR_VALIDATION, "该批次的当前状态不允许再次识别"
        ) from None

    # 结束刚才的只读事务，避免在 ~30 秒的模型调用期间一直占着数据库事务。
    # 并发消费由 replace_regions() 的条件更新兜底，不会覆盖 consumed 状态。
    conn.commit()
    regions, notes = _call_model(request, batch)
    try:
        saved = replace_regions(
            conn,
            user_id=current.user.id,
            batch_id=batch.id,
            regions=regions,
        )
    except BatchNotFound:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在") from None
    except BatchStateError:
        raise ApiError(
            ERROR_VALIDATION, "该批次的当前状态不允许再次识别"
        ) from None
    # 状态在写入时已推进到 detected；不能回显调用模型前的旧快照。
    return _batch_payload(_replace_status(batch, "detected"), saved, notes)


# ---- 读取 ----


@router.get("/batches/{batch_id}")
def read_batch(
    batch_id: str,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    batch = get_batch(conn, user_id=current.user.id, batch_id=batch_id)
    if batch is None:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在")
    regions = list_regions(conn, user_id=current.user.id, batch_id=batch.id)
    return _batch_payload(batch, regions, [])


# ---- 裁剪 ----


async def _json_body(request: Request) -> dict[str, Any]:
    """读取 JSON 体并做类型校验；`region_ids` 的长度上限由 `_region_ids` 负责。"""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象") from None
    if not isinstance(body, dict):
        raise ApiError(ERROR_VALIDATION, "请求体必须是 JSON 对象")
    return body


def _region_ids(payload: dict[str, Any]) -> list[str]:
    raw = payload.get("region_ids")
    if not isinstance(raw, list) or not raw:
        raise ApiError(
            ERROR_VALIDATION,
            "region_ids 必须是非空数组",
            details={"invalid": {"region_ids": "必须是非空数组"}},
        )
    if len(raw) > MAX_CROPS_PER_REQUEST:
        raise ApiError(
            ERROR_VALIDATION,
            f"region_ids 一次最多 {MAX_CROPS_PER_REQUEST} 个",
            details={"invalid": {"region_ids": "数量超过上限"}},
        )
    if not all(isinstance(item, str) and is_uuid(item) for item in raw):
        raise ApiError(
            ERROR_VALIDATION,
            "region_ids 必须是 UUID 字符串数组",
            details={"invalid": {"region_ids": "包含非法 ID"}},
        )
    return raw


@router.post("/batches/{batch_id}/crops")
async def create_crops(
    batch_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    payload = await _json_body(request)
    # 裁剪含 Pillow 解码/编码与磁盘写入，必须在工作线程跑，不能阻塞事件循环。
    return await run_in_threadpool(
        _crop_regions, conn, current, request, batch_id, payload
    )


def _crop_regions(
    conn: psycopg.Connection,
    current: CurrentUser,
    request: Request,
    batch_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    batch = get_batch(conn, user_id=current.user.id, batch_id=batch_id)
    if batch is None:
        raise ApiError(ERROR_NOT_FOUND, "批次不存在")

    ids = _region_ids(payload)
    storage = _storage(request)

    crops: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for region_id in ids:
        region = get_region(
            conn, user_id=current.user.id, batch_id=batch.id, region_id=region_id
        )
        if region is None:
            raise ApiError(ERROR_NOT_FOUND, "识别区域不存在")

        image = get_batch_image(
            conn, user_id=current.user.id, batch_id=batch.id, image_id=region.image_id
        )
        if image is None:
            skipped.append({"region_id": region.id, "reason": "image_missing"})
            continue

        try:
            source = storage.resolve_inside(image.original_path).read_bytes()
        except (OSError, UnsafePath):
            skipped.append({"region_id": region.id, "reason": "image_unreadable"})
            continue

        try:
            cropped = crop_image(
                source,
                x=region.crop_x,
                y=region.crop_y,
                w=region.crop_w,
                h=region.crop_h,
            )
        except InvalidImage as exc:
            skipped.append({"region_id": region.id, "reason": str(exc)})
            continue

        # 文件名用服务端 UUID，但对外只暴露 region_id：区域 id 是稳定的，
        # 重新裁剪后同一个 URL 仍然有效，也省掉一个冗余标识。
        relative = storage.staging_crop_path(
            user_id=current.user.id,
            batch_id=batch.id,
            photo_id=str(uuid.uuid4()),
            extension=cropped.extension,
        )
        try:
            storage.write_bytes(relative, cropped.data)
        except (OSError, UnsafePath):
            skipped.append({"region_id": region.id, "reason": "write_failed"})
            continue
        previous = set_region_crop_path(
            conn,
            user_id=current.user.id,
            batch_id=batch.id,
            region_id=region.id,
            crop_path=relative,
        )
        if previous and previous != relative:
            # 重新裁剪会覆盖 crop_path；旧文件不再有引用，入队让清理任务删除。
            enqueue(conn, path=previous, reason="orphan")
        crops.append(
            {
                "region_id": region.id,
                "url": f"/api/photos/crops/{region.id}",
                "width": cropped.width,
                "height": cropped.height,
            }
        )

    return {"crops": crops, "skipped": skipped}


# ---- 正式衣物照片二进制 ----


@router.get("/garment/{photo_id}")
def read_garment_photo(
    photo_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    """读取正式衣物照片；他人 → 404，与不存在同响应。"""
    from app.db.garment_photos import get_photo

    photo = get_photo(conn, user_id=current.user.id, photo_id=photo_id)
    if photo is None:
        raise ApiError(ERROR_NOT_FOUND, "图片不存在")

    storage = _storage(request)
    try:
        target = storage.resolve_inside(photo.photo_path)
        data = target.read_bytes()
    except (OSError, UnsafePath):
        raise ApiError(ERROR_NOT_FOUND, "图片不存在") from None

    return Response(
        content=data,
        media_type=_mime_for_path(photo.photo_path),
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, max-age=300",
        },
    )


# ---- 裁剪图二进制 ----


@router.get("/crops/{region_id}")
def read_crop(
    region_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    """读取已生成的裁剪图；归属按识别区域判断。"""
    if not is_uuid(region_id):
        raise ApiError(ERROR_NOT_FOUND, "图片不存在")
    with conn.cursor() as cur:
        cur.execute(
            "select r.crop_path from photo_regions r "
            "join photo_batches b on b.id = r.batch_id and b.user_id = r.user_id "
            "where r.id = %s and r.user_id = %s and b.expires_at > now() "
            "and r.crop_path is not null",
            (region_id, current.user.id),
        )
        row = cur.fetchone()
    if row is None:
        raise ApiError(ERROR_NOT_FOUND, "图片不存在")

    storage = _storage(request)
    try:
        target = storage.ensure_cleanable(row[0])
        data = target.read_bytes()
    except (OSError, UnsafePath):
        raise ApiError(ERROR_NOT_FOUND, "图片不存在") from None

    return Response(
        content=data,
        media_type=_mime_for_path(row[0]),
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, max-age=300",
        },
    )


# ---- 原图二进制 ----


def _image_id(value: str) -> str | None:
    if not is_uuid(value):
        return None
    return value


def _find_owned_image(
    conn: psycopg.Connection, *, user_id: str, image_id: str
) -> BatchImage | None:
    """在当前用户未过期的批次里找这张原图。"""
    with conn.cursor() as cur:
        cur.execute(
            "select i.id, i.batch_id, i.original_path, i.width, i.height, i.byte_size "
            "from photo_batch_images i "
            "join photo_batches b on b.id = i.batch_id and b.user_id = i.user_id "
            "where i.id = %s and i.user_id = %s and b.expires_at > now()",
            (image_id, user_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return BatchImage(
        id=str(row[0]),
        batch_id=str(row[1]),
        original_path=row[2],
        width=row[3],
        height=row[4],
        byte_size=row[5],
    )


@router.get("/{image_id}")
def read_photo(
    image_id: str,
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> Response:
    if _image_id(image_id) is None:
        raise ApiError(ERROR_NOT_FOUND, "图片不存在")
    image = _find_owned_image(
        conn, user_id=current.user.id, image_id=image_id
    )
    if image is None:
        raise ApiError(ERROR_NOT_FOUND, "图片不存在")

    storage = _storage(request)
    try:
        target = storage.resolve_inside(image.original_path)
        data = target.read_bytes()
    except (OSError, UnsafePath):
        raise ApiError(ERROR_NOT_FOUND, "图片不存在") from None

    return Response(
        content=data,
        media_type=_mime_for_path(image.original_path),
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, max-age=300",
        },
    )


__all__ = ["MAX_TOTAL_UPLOAD_BYTES", "router"]
