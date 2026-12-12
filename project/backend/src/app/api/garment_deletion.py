"""衣物删除编排（第三轮任务 A）。

沿用项目既有的**软删除**：`garments.deleted_at` 置值，行保留，历史
`wear_event_items` / `outfit_plan_items` 引用不破坏。

照片处理才是本模块的重点：

```
开事务
  1. 校验衣物属于当前用户且未删除（否则 404，统一口径）
  2. 读出该衣物的全部正式照片路径
  3. 把路径**先入** photo_file_deletions（reason='garment_deleted'）
  4. 删除 garment_photos 行
  5. 软删除 garments 行
提交
  6. 提交成功后才尝试删除文件；删除成功即从队列移除，
     失败则留在队列里由 cleanup 退避重试（路径绝不丢失）
```

为什么不在事务内直接删文件：文件删除不可回滚。若先删文件、数据库后来回滚，
照片行还在但文件没了；若先提交再删、删失败，只要路径已入队就不会成为
永久孤儿。两个顺序里只有「先入队、后删文件」同时满足这两点。

本模块只做编排：SQL 在 `db.*`，文件在 `storage.photos`。
"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg

from app.db import garment_photos, file_deletions
from app.db.garments import get_garment
from app.storage.photos import PhotoStorage, UnsafePath

DELETION_REASON = "garment_deleted"


@dataclass(frozen=True)
class GarmentDeletionResult:
    garment_id: str
    photo_paths: tuple[str, ...]
    files_deleted: int
    files_failed: int


def delete_garment_with_photos(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    *,
    user_id: str,
    garment_id: str,
) -> GarmentDeletionResult | None:
    """软删除衣物并清理其正式照片。

    衣物不存在、已删除或不属于该用户 → 返回 `None`（接口映射 404，
    与「从未存在」不可区分）。

    事务语义：入队 + 删照片行 + 软删除在同一事务内；任一步失败整体回滚，
    文件不会被删、队列行也不会留下。提交后再删文件，失败可重试。
    """
    garment = get_garment(conn, user_id=user_id, garment_id=garment_id)
    if garment is None:
        return None

    photos = garment_photos.list_photos(
        conn, user_id=user_id, garment_id=garment.id
    )
    paths = [photo.photo_path for photo in photos]

    try:
        for path in paths:
            # 先入队：即便随后删文件失败，路径也始终有记录。
            file_deletions.enqueue(conn, path=path, reason=DELETION_REASON)
        for photo in photos:
            garment_photos.delete_photo(
                conn,
                user_id=user_id,
                garment_id=garment.id,
                photo_id=photo.id,
            )
        with conn.cursor() as cur:
            cur.execute(
                "update garments set deleted_at = now() "
                "where id = %s and user_id = %s and deleted_at is null",
                (garment.id, user_id),
            )
            if cur.rowcount == 0:
                # 并发删除：另一个请求抢先标了 deleted_at。整体回滚，
                # 不重复入队，也不重复删照片行。
                conn.rollback()
                return None
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    deleted, failed = _drain_paths(conn, storage, paths)
    return GarmentDeletionResult(
        garment_id=garment.id,
        photo_paths=tuple(paths),
        files_deleted=deleted,
        files_failed=failed,
    )


def _drain_paths(
    conn: psycopg.Connection, storage: PhotoStorage, paths: list[str]
) -> tuple[int, int]:
    """提交后尽力删除文件；成功即移除队列行，失败留给 cleanup 重试。"""
    deleted = 0
    failed = 0
    for path in paths:
        try:
            storage.delete_formal(path)
        except (OSError, UnsafePath):
            failed += 1
            continue
        # 文件确认已不存在，才删追踪行（与 D21 的「先文件、后队列行」一致）。
        with conn.cursor() as cur:
            cur.execute(
                "delete from photo_file_deletions where path = %s", (path,)
            )
        deleted += 1
    conn.commit()
    return deleted, failed


__all__ = [
    "DELETION_REASON",
    "GarmentDeletionResult",
    "delete_garment_with_photos",
]
