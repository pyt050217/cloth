"""正式衣物创建服务（第七/第九阶段；R1′ / D17 / D18 / §5A）。

两条流程共用同一条创建路径：

```
A 单件：批次(single_garment) 的原图 ─────┐
B 日常：批次(daily_photo) 的裁剪区域 ────┤→ 同一事务
                                          │ 1. insert garments
                                          │ 2. 照片文件从 staging 移入 garments/
                                          │ 3. insert garment_photos
                                          │ 4. 批次置 consumed
                                          │ commit
```

失败恢复：
- 任一步抛错 → 事务回滚（衣物、照片行都不留），已移动的文件**移回** staging；
- commit 之后才把 staging 里不再需要的文件交给调用方处理；
- 同一批次再次确认时，条件更新 `status='consumed'` 会失配 → 整体回滚，
  绝不产生第二件衣物。

本模块只做编排；输入校验来自 `core.garments`，SQL 来自 `db.*`。
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

import psycopg

from app.core.garments import validate_garment
from app.core.models import Garment
from app.db import garment_photos
from app.db.garments import UnknownLocation, create_garment
from app.db.photo_batches import (
    Batch,
    BatchNotFound,
    get_batch,
    get_batch_image,
    get_region,
)
from app.storage.images import MIN_CROP_SIDE
from app.storage.photos import PhotoStorage, UnsafePath


class GarmentCreationError(ValueError):
    """创建请求不合法（字段、照片数量、照片归属）。"""


class BatchConflict(RuntimeError):
    """批次已被消费/取消/过期，或已被另一次确认拿走。"""


@dataclass(frozen=True)
class PhotoSource:
    """一张待转正的源图片。

    - 单件流程：`source_type=direct_upload`，path 是批次原图。
    - 日常流程：`source_type=daily_photo_crop`，path 是服务端裁剪图，
      且带原图像素坐标。
    """

    path: str
    width: int
    height: int
    byte_size: int
    source_type: str
    crop: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class CreationRequest:
    user_id: str
    batch_id: str
    fields: dict
    photo_ids: tuple[str, ...]


@dataclass(frozen=True)
class CreationResult:
    garment: Garment
    photos: tuple[garment_photos.GarmentPhoto, ...]


def _field_errors(payload: dict) -> dict:
    result = validate_garment(payload)
    if result.missing or result.invalid or result.unknown:
        details: dict = {}
        if result.missing:
            details["missing"] = list(result.missing)
        if result.invalid:
            details["invalid"] = dict(result.invalid)
        if result.unknown:
            details["unknown"] = list(result.unknown)
        raise GarmentCreationError(details)
    return payload


def _resolve_sources(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    *,
    user_id: str,
    batch: Batch,
    photo_ids: tuple[str, ...],
) -> list[PhotoSource]:
    """把客户端给的 photo_ids 映射为**服务端**可信的源文件。

    单件流程的 id 是原图 id；日常流程的 id 是区域 id。两者都必须在同一
    批次、同一用户名下，否则按「不存在」处理（调用方映射 404）。
    """
    sources: list[PhotoSource] = []
    if batch.kind == "single_garment":
        for photo_id in photo_ids:
            image = get_batch_image(
                conn, user_id=user_id, batch_id=batch.id, image_id=photo_id
            )
            if image is None:
                raise GarmentCreationError({"photo_ids": "照片不存在或不属于该批次"})
            sources.append(
                PhotoSource(
                    path=image.original_path,
                    width=image.width,
                    height=image.height,
                    byte_size=image.byte_size,
                    source_type="direct_upload",
                )
            )
        return sources

    for photo_id in photo_ids:
        region = get_region(
            conn, user_id=user_id, batch_id=batch.id, region_id=photo_id
        )
        if region is None or region.crop_path is None:
            raise GarmentCreationError(
                {"photo_ids": "区域不存在、不属于该批次，或尚未裁剪"}
            )
        if (
            region.crop_w < MIN_CROP_SIDE
            or region.crop_h < MIN_CROP_SIDE
        ):
            raise GarmentCreationError({"photo_ids": "裁剪区域过小"})
        sources.append(
            PhotoSource(
                path=region.crop_path,
                width=region.crop_w,
                height=region.crop_h,
                byte_size=storage.resolve_inside(region.crop_path).stat().st_size,
                source_type="daily_photo_crop",
                crop=(region.crop_x, region.crop_y, region.crop_w, region.crop_h),
            )
        )
    return sources


def _check_photo_count(count: int) -> None:
    if count < garment_photos.MIN_PHOTOS:
        raise GarmentCreationError({"photo_ids": "photo_required"})
    if count > garment_photos.MAX_PHOTOS:
        raise GarmentCreationError({"photo_ids": "照片最多 3 张"})


def create_garment_with_photos(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    request: CreationRequest,
) -> CreationResult:
    """在同一事务里建衣物 + 照片并消费批次。失败不留半成品。"""
    fields = _field_errors(dict(request.fields))
    _check_photo_count(len(request.photo_ids))
    if len(set(request.photo_ids)) != len(request.photo_ids):
        raise GarmentCreationError({"photo_ids": "同一张照片重复出现"})

    batch = get_batch(conn, user_id=request.user_id, batch_id=request.batch_id)
    if batch is None:
        raise BatchNotFound()
    if batch.status in {"consumed", "cancelled"}:
        raise BatchConflict(batch.status)

    try:
        sources = _resolve_sources(
            conn,
            storage,
            user_id=request.user_id,
            batch=batch,
            photo_ids=request.photo_ids,
        )
    except OSError:
        # 源文件在数据库里登记过、磁盘上却没了：数据不一致，按请求错误拒绝。
        raise GarmentCreationError({"photo_ids": "照片文件已不可用"}) from None

    garment_id = str(uuid.uuid4())
    moved: list[tuple[str, str]] = []  # (正式路径, staging 原路径)
    photo_rows: list[garment_photos.GarmentPhoto] = []

    try:
        garment = create_garment(
            conn,
            user_id=request.user_id,
            name=str(fields["name"]).strip(),
            category=fields["category"],
            location_id=fields["location_id"],
            wash_status=fields["wash_status"],
            color=fields.get("color"),
            style_tags=fields.get("style_tags"),
            warmth_level=fields.get("warmth_level"),
            price_cents=fields.get("price_cents"),
        )
        # create_garment 用数据库生成 id；为了把照片与衣物放进同一目录，
        # 这里把 id 用作目录名，不影响已插入的行。
        garment_dir = garment.id

        for position, source in enumerate(sources, start=1):
            extension = source.path.rsplit(".", 1)[-1]
            target = storage.garment_photo_path(
                user_id=request.user_id,
                garment_id=garment_dir,
                photo_id=str(uuid.uuid4()),
                extension=extension,
            )
            storage.move(source.path, target)
            moved.append((target, source.path))

            digest = hashlib.sha256(storage.resolve_inside(target).read_bytes()).digest()
            row = garment_photos.insert_photo(
                conn,
                user_id=request.user_id,
                garment_id=garment.id,
                photo_path=target,
                source_type=source.source_type,
                width=source.width,
                height=source.height,
                byte_size=source.byte_size,
                sha256=digest,
                position=position,
                source_batch_id=batch.id,
                crop=source.crop,
            )
            photo_rows.append(row)

        _mark_consumed(conn, user_id=request.user_id, batch_id=batch.id)
        # 在这里提交，而不是交给 get_db：文件已经移走，若提交推迟到
        # 请求返回之后才失败，就会出现「正式照片已移动、数据库没有追踪」。
        # 提交失败会进入下面的 except → 回滚 + 把文件移回 staging。
        conn.commit()
    except (UnknownLocation, UnsafePath, OSError):
        conn.rollback()
        _restore(storage, moved)
        raise GarmentCreationError({"photo_ids": "照片无法转为正式文件"}) from None
    except BatchConflict:
        conn.rollback()
        _restore(storage, moved)
        raise
    except Exception:
        conn.rollback()
        _restore(storage, moved)
        raise

    return CreationResult(garment=garment, photos=tuple(photo_rows))


def _mark_consumed(
    conn: psycopg.Connection, *, user_id: str, batch_id: str
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = 'consumed', consumed_at = now() "
            "where id = %s and user_id = %s "
            "and status in ('uploaded', 'detected') and expires_at > now() "
            "returning id",
            (batch_id, user_id),
        )
        if cur.fetchone() is None:
            raise BatchConflict("batch is no longer consumable")


def _restore(storage: PhotoStorage, moved: list[tuple[str, str]]) -> None:
    """把已 move 到 formal 的文件移回 staging（尽力而为，不掩盖原异常）。"""
    for formal, original in reversed(moved):
        try:
            storage.revert_garment_move(formal, original)
        except (OSError, UnsafePath):
            continue


__all__ = [
    "BatchConflict",
    "CreationRequest",
    "CreationResult",
    "GarmentCreationError",
    "create_garment_with_photos",
]
