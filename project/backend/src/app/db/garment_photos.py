"""正式衣物照片的读写（`garment_photos`，MVD §4.1 / D17）。

不变量：
- 每条查询都带 `user_id`；别人的、格式不对的一律返回空。
- 位置 1–3 唯一；删除后若剩 0 张由**调用方**在同一事务里拒绝（DB 不做下限，
  否则历史衣物会让读路径失败）。
- 本模块不碰文件系统：路径的迁移与校验在 `storage/photos.py` 与调用方。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg

_UUID_TEXT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

MAX_PHOTOS = 3
MIN_PHOTOS = 1

_COLUMNS = (
    "id, garment_id, photo_path, source_type, source_batch_id, "
    "crop_x, crop_y, crop_w, crop_h, width, height, byte_size, position, created_at"
)


def _is_uuid(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


@dataclass(frozen=True)
class GarmentPhoto:
    id: str
    garment_id: str
    photo_path: str
    source_type: str
    source_batch_id: str | None
    crop_x: int | None
    crop_y: int | None
    crop_w: int | None
    crop_h: int | None
    width: int
    height: int
    byte_size: int
    position: int
    created_at: object


def _row(row) -> GarmentPhoto:
    return GarmentPhoto(
        id=str(row[0]),
        garment_id=str(row[1]),
        photo_path=row[2],
        source_type=row[3],
        source_batch_id=None if row[4] is None else str(row[4]),
        crop_x=row[5],
        crop_y=row[6],
        crop_w=row[7],
        crop_h=row[8],
        width=row[9],
        height=row[10],
        byte_size=row[11],
        position=row[12],
        created_at=row[13],
    )


def insert_photo(
    conn: psycopg.Connection,
    *,
    user_id: str,
    garment_id: str,
    photo_path: str,
    source_type: str,
    width: int,
    height: int,
    byte_size: int,
    sha256: bytes,
    position: int,
    source_batch_id: str | None = None,
    crop: tuple[int, int, int, int] | None = None,
) -> GarmentPhoto:
    """插入一行正式照片。`crop` 仅 `daily_photo_crop` 使用。"""
    crop_x = crop_y = crop_w = crop_h = None
    if crop is not None:
        crop_x, crop_y, crop_w, crop_h = crop
    with conn.cursor() as cur:
        cur.execute(
            "insert into garment_photos "
            "(user_id, garment_id, photo_path, source_type, source_batch_id, "
            " crop_x, crop_y, crop_w, crop_h, width, height, byte_size, "
            " sha256, position) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            f"returning {_COLUMNS}",
            (
                user_id,
                garment_id,
                photo_path,
                source_type,
                source_batch_id,
                crop_x,
                crop_y,
                crop_w,
                crop_h,
                width,
                height,
                byte_size,
                sha256,
                position,
            ),
        )
        return _row(cur.fetchone())


def list_photos(
    conn: psycopg.Connection, *, user_id: str, garment_id: str
) -> list[GarmentPhoto]:
    if not (_is_uuid(user_id) and _is_uuid(garment_id)):
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from garment_photos "
            "where user_id = %s and garment_id = %s order by position",
            (user_id, garment_id),
        )
        return [_row(row) for row in cur.fetchall()]


def count_photos(
    conn: psycopg.Connection, *, user_id: str, garment_id: str
) -> int:
    if not (_is_uuid(user_id) and _is_uuid(garment_id)):
        return 0
    with conn.cursor() as cur:
        cur.execute(
            "select count(*) from garment_photos "
            "where user_id = %s and garment_id = %s",
            (user_id, garment_id),
        )
        return int(cur.fetchone()[0])


def get_photo(
    conn: psycopg.Connection, *, user_id: str, photo_id: str
) -> GarmentPhoto | None:
    if not (_is_uuid(user_id) and _is_uuid(photo_id)):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_COLUMNS} from garment_photos "
            "where id = %s and user_id = %s",
            (photo_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _row(row)


def delete_photo(
    conn: psycopg.Connection, *, user_id: str, garment_id: str, photo_id: str
) -> bool:
    if not (_is_uuid(photo_id) and _is_uuid(garment_id) and _is_uuid(user_id)):
        return False
    with conn.cursor() as cur:
        cur.execute(
            "delete from garment_photos "
            "where id = %s and garment_id = %s and user_id = %s",
            (photo_id, garment_id, user_id),
        )
        return cur.rowcount > 0


__all__ = [
    "MAX_PHOTOS",
    "MIN_PHOTOS",
    "GarmentPhoto",
    "count_photos",
    "delete_photo",
    "get_photo",
    "insert_photo",
    "list_photos",
]
