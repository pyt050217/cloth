"""识别草稿的数据库读写（第七阶段；MVD D18/D22）。

四张表：`photo_batches` / `photo_batch_images` / `photo_regions`，
以及清理队列（由 `db/file_deletions.py` 负责，本模块只入队）。

约束：
- **每条查询都带 `user_id`**；别人的、不存在的、格式不对的、已过期的一律
  返回 `None` —— 调用方据此统一回 404，不泄露存在性。
- 过期判据只用 `expires_at < now()`，不看文件 mtime（MVD D21）。
- 建议属性持久化的是**模型原始建议**；用户修改只会在将来建衣时写进
  `garments`，不写回这里（D22）。
- 本模块不碰文件系统、不调模型。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

import psycopg

_UUID_TEXT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def is_uuid(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(_UUID_TEXT, value) is not None


class BatchNotFound(Exception):
    """批次不存在、不属于当前用户或已过期。调用方统一映射为 404。"""


class BatchStateError(Exception):
    """批次状态不允许该操作（例如已 consumed 的批次不能再识别）。"""


@dataclass(frozen=True)
class BatchImage:
    id: str
    batch_id: str
    original_path: str
    width: int
    height: int
    byte_size: int


@dataclass(frozen=True)
class BatchRegion:
    id: str
    batch_id: str
    image_id: str
    crop_x: int
    crop_y: int
    crop_w: int
    crop_h: int
    suggested_category: str | None
    suggested_color: str | None
    suggested_style_tags: tuple[str, ...]
    suggested_warmth_level: int | None
    confidence: str | None
    crop_path: str | None


@dataclass(frozen=True)
class Batch:
    id: str
    user_id: str
    kind: str
    status: str
    created_at: datetime
    expires_at: datetime
    images: tuple[BatchImage, ...] = ()

    @property
    def image_count(self) -> int:
        return len(self.images)


_BATCH_COLUMNS = "id, user_id, kind, status, created_at, expires_at"
_IMAGE_COLUMNS = "id, batch_id, original_path, width, height, byte_size"
_REGION_COLUMNS = (
    "id, batch_id, image_id, crop_x, crop_y, crop_w, crop_h, "
    "suggested_category, suggested_color, suggested_style_tags, "
    "suggested_warmth_level, confidence, crop_path"
)


def _batch_row(row) -> Batch:
    return Batch(
        id=str(row[0]),
        user_id=str(row[1]),
        kind=row[2],
        status=row[3],
        created_at=row[4],
        expires_at=row[5],
    )


def _image_row(row) -> BatchImage:
    return BatchImage(
        id=str(row[0]),
        batch_id=str(row[1]),
        original_path=row[2],
        width=row[3],
        height=row[4],
        byte_size=row[5],
    )


def _region_row(row) -> BatchRegion:
    return BatchRegion(
        id=str(row[0]),
        batch_id=str(row[1]),
        image_id=str(row[2]),
        crop_x=row[3],
        crop_y=row[4],
        crop_w=row[5],
        crop_h=row[6],
        suggested_category=row[7],
        suggested_color=row[8],
        suggested_style_tags=tuple(row[9] or ()),
        suggested_warmth_level=row[10],
        confidence=row[11],
        crop_path=row[12],
    )


# ---- 创建 ----


def create_batch(
    conn: psycopg.Connection,
    *,
    user_id: str,
    kind: str,
    images: list[dict],
    batch_id: str | None = None,
) -> Batch:
    """新建批次与全部原图行，返回带 images 的 Batch。

    `images` 每项：`original_path / width / height / byte_size`。
    `batch_id` 可由调用方预先指定：文件先按该 id 落到
    `staging/<user>/<batch>/…`，数据库行必须使用同一个 id，否则文件与
    行对不上。不传则用数据库默认值（测试与将来复用）。
    """
    with conn.cursor() as cur:
        if batch_id is None:
            cur.execute(
                "insert into photo_batches (user_id, kind) values (%s, %s) "
                f"returning {_BATCH_COLUMNS}",
                (user_id, kind),
            )
        else:
            cur.execute(
                "insert into photo_batches (id, user_id, kind) values (%s, %s, %s) "
                f"returning {_BATCH_COLUMNS}",
                (batch_id, user_id, kind),
            )
        batch = _batch_row(cur.fetchone())

        created: list[BatchImage] = []
        for item in images:
            # `created_at` 用 `clock_timestamp()` 而不是 `now()`：同一事务里
            # `now()` 是常量，多张图的时间戳会一模一样，跨重启后就分不清
            # 上传顺序（前端依赖它把图和 regions 的 image_index 对上）。
            # `clock_timestamp()` 每次调用都前进，行序即可恢复。
            cur.execute(
                "insert into photo_batch_images "
                "(user_id, batch_id, original_path, width, height, byte_size, "
                " created_at) "
                "values (%s, %s, %s, %s, %s, %s, clock_timestamp()) "
                f"returning {_IMAGE_COLUMNS}",
                (
                    user_id,
                    batch.id,
                    item["original_path"],
                    item["width"],
                    item["height"],
                    item["byte_size"],
                ),
            )
            created.append(_image_row(cur.fetchone()))
    return Batch(
        id=batch.id,
        user_id=batch.user_id,
        kind=batch.kind,
        status=batch.status,
        created_at=batch.created_at,
        expires_at=batch.expires_at,
        images=tuple(created),
    )


# ---- 读取 ----


def get_batch(
    conn: psycopg.Connection, *, user_id: str, batch_id: str
) -> Batch | None:
    """按用户取未过期批次（含原图）。别人的/不存在的/已过期 → None。"""
    if not (is_uuid(batch_id) and is_uuid(user_id)):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_BATCH_COLUMNS} from photo_batches "
            "where id = %s and user_id = %s and expires_at > now()",
            (batch_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        batch = _batch_row(row)
        cur.execute(
            f"select {_IMAGE_COLUMNS} from photo_batch_images "
            "where batch_id = %s and user_id = %s order by created_at, id",
            (batch.id, user_id),
        )
        images = tuple(_image_row(item) for item in cur.fetchall())
    return Batch(
        id=batch.id,
        user_id=batch.user_id,
        kind=batch.kind,
        status=batch.status,
        created_at=batch.created_at,
        expires_at=batch.expires_at,
        images=images,
    )


def get_batch_image(
    conn: psycopg.Connection, *, user_id: str, batch_id: str, image_id: str
) -> BatchImage | None:
    """取批次内的一张原图；同时要求批次未过期且属于该用户。"""
    if not (is_uuid(batch_id) and is_uuid(image_id) and is_uuid(user_id)):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select i.{', i.'.join(_IMAGE_COLUMNS.split(', '))} "
            "from photo_batch_images i "
            "join photo_batches b on b.id = i.batch_id and b.user_id = i.user_id "
            "where i.id = %s and i.batch_id = %s and i.user_id = %s "
            "and b.expires_at > now()",
            (image_id, batch_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _image_row(row)


def list_regions(
    conn: psycopg.Connection, *, user_id: str, batch_id: str
) -> list[BatchRegion]:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_REGION_COLUMNS} from photo_regions "
            "where batch_id = %s and user_id = %s order by created_at, id",
            (batch_id, user_id),
        )
        return [_region_row(row) for row in cur.fetchall()]


def get_region(
    conn: psycopg.Connection, *, user_id: str, batch_id: str, region_id: str
) -> BatchRegion | None:
    if not (is_uuid(batch_id) and is_uuid(region_id) and is_uuid(user_id)):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"select {_REGION_COLUMNS} from photo_regions "
            "where id = %s and batch_id = %s and user_id = %s",
            (region_id, batch_id, user_id),
        )
        row = cur.fetchone()
    return None if row is None else _region_row(row)


# ---- 写入 ----


def replace_regions(
    conn: psycopg.Connection,
    *,
    user_id: str,
    batch_id: str,
    regions: list[dict],
) -> list[BatchRegion]:
    """用一次识别结果替换该批次的全部区域，并把状态置为 `detected`。

    `regions` 每项：`image_id / crop_x / crop_y / crop_w / crop_h /
    suggested_category / suggested_color / suggested_style_tags /
    suggested_warmth_level / confidence`。
    调用方已在事务内确认批次归属；这里**再检查一次状态与有效期**：
    模型调用期间如果批次被并发消费（consumed）、取消（cancelled）或过期，
    本次结果必须整体丢弃。已消费/取消抛 `BatchStateError`；已过期或行已不
    存在抛 `BatchNotFound`（调用方映射 404），与读取口径保持一致。
    """
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = 'detected' "
            "where id = %s and user_id = %s and status in ('uploaded', 'detected') "
            "and expires_at > now() "
            "returning id",
            (batch_id, user_id),
        )
        if cur.fetchone() is None:
            cur.execute(
                "select 1 from photo_batches "
                "where id = %s and user_id = %s and expires_at > now()",
                (batch_id, user_id),
            )
            if cur.fetchone() is None:
                raise BatchNotFound()
            raise BatchStateError("batch is no longer editable")
        cur.execute(
            "delete from photo_regions where batch_id = %s and user_id = %s",
            (batch_id, user_id),
        )
        created: list[BatchRegion] = []
        for item in regions:
            cur.execute(
                "insert into photo_regions "
                "(user_id, batch_id, image_id, crop_x, crop_y, crop_w, crop_h, "
                " suggested_category, suggested_color, suggested_style_tags, "
                " suggested_warmth_level, confidence) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                f"returning {_REGION_COLUMNS}",
                (
                    user_id,
                    batch_id,
                    item["image_id"],
                    item["crop_x"],
                    item["crop_y"],
                    item["crop_w"],
                    item["crop_h"],
                    item.get("suggested_category"),
                    item.get("suggested_color"),
                    None
                    if item.get("suggested_style_tags") is None
                    else list(item["suggested_style_tags"]),
                    item.get("suggested_warmth_level"),
                    item.get("confidence"),
                ),
            )
            created.append(_region_row(cur.fetchone()))
    return created


def claim_for_detection(
    conn: psycopg.Connection, *, user_id: str, batch_id: str
) -> Batch:
    """校验批次可识别并返回带 images 的 Batch（**不加行锁**）。

    可识别：`uploaded`（从未识别）或 `detected`（重试/重新识别）。
    `consumed` / `cancelled` 抛 `BatchStateError`；不存在/他户/过期抛
    `BatchNotFound`。

    刻意不在 SQL 里 `for update`：调用方随后要跨网络调模型（可能 30 秒），
    在这里加锁会把数据库事务与行锁拖满整个调用。并发消费由
    `replace_regions()` 的「状态检查 + 条件更新」兜底——模型回来时若批次
    已被 consumed/cancelled，写入失败并回滚，不会覆盖已确认状态。
    """
    batch = get_batch(conn, user_id=user_id, batch_id=batch_id)
    if batch is None:
        raise BatchNotFound()
    status = batch.status
    if status not in {"uploaded", "detected"}:
        raise BatchStateError(status)
    return Batch(
        id=batch.id,
        user_id=batch.user_id,
        kind=batch.kind,
        status=status,
        created_at=batch.created_at,
        expires_at=batch.expires_at,
        images=batch.images,
    )


def set_region_crop_path(
    conn: psycopg.Connection,
    *,
    user_id: str,
    batch_id: str,
    region_id: str,
    crop_path: str,
) -> str | None:
    """写入裁剪图路径，返回被替换掉的旧路径（没有则 None）。

    旧路径由调用方决定是否入清理队列：直接覆盖会让旧文件失去引用，
    又因为没有数据库行而永远不会被清理任务发现。
    """
    with conn.cursor() as cur:
        # 先锁住行再读旧值：UPDATE 的 RETURNING 只能看到新值。
        cur.execute(
            "select crop_path from photo_regions "
            "where id = %s and batch_id = %s and user_id = %s for update",
            (region_id, batch_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        previous = row[0]
        cur.execute(
            "update photo_regions set crop_path = %s "
            "where id = %s and batch_id = %s and user_id = %s",
            (crop_path, region_id, batch_id, user_id),
        )
    return previous


__all__ = [
    "Batch",
    "BatchImage",
    "BatchNotFound",
    "BatchRegion",
    "BatchStateError",
    "claim_for_detection",
    "create_batch",
    "get_batch",
    "get_batch_image",
    "get_region",
    "is_uuid",
    "list_regions",
    "replace_regions",
    "set_region_crop_path",
]
