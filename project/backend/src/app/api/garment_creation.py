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


@dataclass(frozen=True)
class BatchCreationItem:
    """批量确认中的一件衣物：属性 + 该衣物使用的照片/区域 id。"""

    fields: dict
    photo_ids: tuple[str, ...]


@dataclass(frozen=True)
class BatchCreationResult:
    created: tuple[CreationResult, ...]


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


def create_garments_from_batch(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    *,
    user_id: str,
    batch_id: str,
    items: tuple[BatchCreationItem, ...],
) -> BatchCreationResult:
    """一次确认为多件正式衣物（MVD D23 起的批量审核）。

    适用场景：一张日常照片检出多件衣物、或多张照片累计多件衣物。
    与 `create_garment_with_photos` 的差别只有两点：

    - 一个批次里建 **N 件**衣物，每件带走自己那组照片/裁剪区域；
    - 批次在**全部衣物都建好之后**才置 `consumed`，再统一提交。

    事务语义仍然是全有或全无：任一衣物字段非法、照片不属于该批次、
    文件移动失败或 DB 失败 → 整体回滚，已移动的文件全部移回 staging，
    不留下半批衣物。同一批次被并发确认时，`_mark_consumed` 的条件更新
    会失配并抛 `BatchConflict`，绝不产生第二批。

    不做的事：不判断「区域是否已被别的衣物用过」之外的业务规则；
    去重与选择由用户在审核界面完成，这里只保证同一批照片不会同时落进
    两件衣物（`photo_ids` 全局唯一）。
    """
    if not items:
        raise GarmentCreationError({"items": "至少需要一件衣物"})

    # 先做纯校验，避免走到文件移动才发现某项缺字段。
    validated: list[tuple[dict, tuple[str, ...]]] = []
    seen_photo_ids: set[str] = set()
    for index, item in enumerate(items):
        fields = _field_errors(dict(item.fields))
        _check_photo_count(len(item.photo_ids))
        if len(set(item.photo_ids)) != len(item.photo_ids):
            raise GarmentCreationError({"photo_ids": "同一张照片重复出现"})
        overlap = seen_photo_ids.intersection(item.photo_ids)
        if overlap:
            raise GarmentCreationError(
                {"photo_ids": f"第 {index + 1} 件复用了其它衣物的照片"}
            )
        seen_photo_ids.update(item.photo_ids)
        validated.append((fields, item.photo_ids))

    batch = get_batch(conn, user_id=user_id, batch_id=batch_id)
    if batch is None:
        raise BatchNotFound()
    if batch.status in {"consumed", "cancelled"}:
        raise BatchConflict(batch.status)

    # 一次性把所有源文件解析出来：任何一张不属于该批次都整体拒绝。
    resolved: list[list[PhotoSource]] = []
    try:
        for _fields, photo_ids in validated:
            resolved.append(
                _resolve_sources(
                    conn,
                    storage,
                    user_id=user_id,
                    batch=batch,
                    photo_ids=photo_ids,
                )
            )
    except OSError:
        raise GarmentCreationError({"photo_ids": "照片文件已不可用"}) from None

    results: list[CreationResult] = []
    moved: list[tuple[str, str]] = []
    try:
        for (fields, _photo_ids), sources in zip(validated, resolved):
            garment = create_garment(
                conn,
                user_id=user_id,
                name=str(fields["name"]).strip(),
                category=fields["category"],
                location_id=fields["location_id"],
                wash_status=fields["wash_status"],
                color=fields.get("color"),
                style_tags=fields.get("style_tags"),
                warmth_level=fields.get("warmth_level"),
                price_cents=fields.get("price_cents"),
            )
            photo_rows: list[garment_photos.GarmentPhoto] = []
            for position, source in enumerate(sources, start=1):
                extension = source.path.rsplit(".", 1)[-1]
                target = storage.garment_photo_path(
                    user_id=user_id,
                    garment_id=garment.id,
                    photo_id=str(uuid.uuid4()),
                    extension=extension,
                )
                storage.move(source.path, target)
                moved.append((target, source.path))
                digest = hashlib.sha256(
                    storage.resolve_inside(target).read_bytes()
                ).digest()
                photo_rows.append(
                    garment_photos.insert_photo(
                        conn,
                        user_id=user_id,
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
                )
            results.append(CreationResult(garment=garment, photos=tuple(photo_rows)))

        _mark_consumed(conn, user_id=user_id, batch_id=batch.id)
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

    return BatchCreationResult(created=tuple(results))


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
    "BatchCreationItem",
    "BatchCreationResult",
    "CreationRequest",
    "CreationResult",
    "GarmentCreationError",
    "create_garment_with_photos",
    "create_garments_from_batch",
]
