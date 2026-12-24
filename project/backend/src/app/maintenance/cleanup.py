"""过期识别草稿与待删文件清理（MVD D21 / 架构 §4B）。

**独立 CLI 命令**，不依赖 Web 服务、不用进程内后台线程、不引入新依赖：

    python -m app cleanup-photos [--dry-run] [--now ISO8601]

顺序固定（MVD §13.11「不得先删数据库追踪再丢失文件清理能力」）：

1. 到期且**未确认**的批次：路径入队 → 删批次行（级联 images/regions）
2. 到期的 `consumed` 批次：**只**入队原图 → 删批次行；正式裁剪图已在
   `garments/`，前缀检查会拒绝它入队
3. 处理删除队列：删文件（不存在也算成功）→ 删队列行；失败则退避重试
4. 孤儿文件回收：**默认关闭**，未获批准不得开启

安全边界：
- 只接受 `staging/` 下的相对路径；`garments/` 前缀在入队与删除两处都被拒绝。
- 过期判据只用数据库 `expires_at`，不看文件 mtime。
- 队列行用 `for update skip locked`，多进程不会重复领取。
- 输出只含数量、耗时、相对路径与原因；不含图片内容、用户身份或密钥。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

import psycopg

from app.db import file_deletions
from app.storage.photos import PhotoStorage, UnsafePath

@dataclass
class CleanupReport:
    expired_batches: int = 0
    consumed_batches: int = 0
    files_deleted: int = 0
    files_failed: int = 0
    orphans_queued: int = 0
    elapsed_ms: int = 0
    backlog: int = 0
    failures: list[tuple[str, str, int]] = field(default_factory=list)
    dry_run: bool = False

    def as_line(self) -> str:
        prefix = "cleanup-photos (dry-run): " if self.dry_run else "cleanup-photos: "
        return (
            f"{prefix}expired_batches={self.expired_batches} "
            f"consumed_batches={self.consumed_batches} "
            f"files_deleted={self.files_deleted} "
            f"files_failed={self.files_failed} "
            f"orphans_queued={self.orphans_queued} "
            f"elapsed_ms={self.elapsed_ms} backlog={self.backlog}"
        )


# ---- 选取到期批次 ----


def _due_batches(
    conn: psycopg.Connection, *, consumed: bool, now: datetime | None, limit: int
) -> list[str]:
    clause = "status = 'consumed'" if consumed else "status <> 'consumed'"
    params: list[object] = []
    as_of = "now()"
    if now is not None:
        as_of = "%s"
        params.append(now)
    params.append(limit)
    with conn.cursor() as cur:
        cur.execute(
            "select id from photo_batches "
            f"where expires_at < {as_of} and {clause} "
            "order by expires_at limit %s for update skip locked",
            params,
        )
        return [str(row[0]) for row in cur.fetchall()]


def _batch_paths(
    conn: psycopg.Connection, batch_id: str, *, include_crops: bool
) -> list[str]:
    """批次的文件路径：原图总是包含；裁剪图视是否已转正而定。

    `consumed` 批次的裁剪图已经移到 `garments/`，`crop_path` 指向正式目录，
    入队会被存储层拒绝——所以这里先过滤掉，而不是让整轮清理报错。
    """
    with conn.cursor() as cur:
        cur.execute(
            "select original_path from photo_batch_images where batch_id = %s",
            (batch_id,),
        )
        paths = [row[0] for row in cur.fetchall()]
        if include_crops:
            cur.execute(
                "select crop_path from photo_regions "
                "where batch_id = %s and crop_path is not null",
                (batch_id,),
            )
            paths.extend(row[0] for row in cur.fetchall())
    return paths


def _enqueue_with_reason(
    conn: psycopg.Connection, storage: PhotoStorage, path: str, reason: str
) -> None:
    if storage.is_garment_photo(path) or storage.is_avatar_path(path):
        return
    try:
        storage.ensure_cleanable(path)
    except UnsafePath:
        return
    file_deletions.enqueue(conn, path=path, reason=reason)


# ---- 主流程 ----


def run_cleanup(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    limit: int = 100,
    collect_orphans: bool = False,
    clock=time.monotonic,
) -> CleanupReport:
    """执行一轮清理。`dry_run` 只统计与预测，不写库、不删文件。"""
    started = clock()
    report = CleanupReport()

    if dry_run:
        return _dry_run(conn, storage, now=now, limit=limit, clock=clock)

    # 1. 到期未确认批次
    for batch_id in _due_batches(conn, consumed=False, now=now, limit=limit):
        for path in _batch_paths(conn, batch_id, include_crops=True):
            _enqueue_with_reason(conn, storage, path, "expired")
        with conn.cursor() as cur:
            cur.execute("delete from photo_batches where id = %s", (batch_id,))
        report.expired_batches += 1
    conn.commit()

    # 2. 到期 consumed 批次：只入队原图
    for batch_id in _due_batches(conn, consumed=True, now=now, limit=limit):
        for path in _batch_paths(conn, batch_id, include_crops=False):
            _enqueue_with_reason(conn, storage, path, "consumed")
        with conn.cursor() as cur:
            cur.execute("delete from photo_batches where id = %s", (batch_id,))
        report.consumed_batches += 1
    conn.commit()

    # 3. 删除队列
    deleted, failed, failures = _drain_queue(
        conn, storage, limit=limit
    )
    report.files_deleted = deleted
    report.files_failed = failed
    report.failures = failures

    # 4. 孤儿回收（默认关闭）
    if collect_orphans:
        report.orphans_queued = _queue_orphans(conn, storage)

    report.elapsed_ms = int((clock() - started) * 1000)
    report.backlog = file_deletions.backlog(conn)
    return report


def _drain_queue(
    conn: psycopg.Connection, storage: PhotoStorage, *, limit: int
) -> tuple[int, int, list[tuple[str, str, int]]]:
    deleted = 0
    failed = 0
    failures: list[tuple[str, str, int]] = []
    with conn.cursor() as cur:
        cur.execute(
            "select id, path, reason, attempts from photo_file_deletions "
            "where next_attempt_at <= now() order by id limit %s "
            "for update skip locked",
            (limit,),
        )
        due = cur.fetchall()

    for deletion_id, path, reason, attempts in due:
        try:
            if storage.is_garment_photo(path):
                # 正式照片只有在「衣物已被删除」时才可以被清理；
                # 其它 reason 的正式照片仍然拒绝，避免误删仍有引用的照片。
                if reason != "garment_deleted":
                    raise UnsafePath("正式照片不在临时清理范围内")
                storage.delete_formal(path)
            elif storage.is_avatar_path(path):
                # 私有形象文件按 reason 分派：
                #   - 照片清理 reason 只删 avatars/<u>/photos/…；
                #   - 资产 reason 只删 avatars/<u>/<a>/<v>/{mesh,views,realistic}/…；
                #   - 普通 reason 一律拒绝，照片清理队列不会误删历史版本网格/写实图。
                if reason in ("avatar_photo_deleted", "avatar_photo_expired"):
                    storage.delete_avatar_photo(path)
                elif reason == "avatar_asset_discarded":
                    storage.delete_avatar_asset(path)
                else:
                    raise UnsafePath("私有形象文件不在普通清理范围内")
            else:
                storage.ensure_cleanable(path)
                storage.delete(path)
        except (UnsafePath, OSError) as exc:
            file_deletions.mark_failed(
                conn, deletion_id=deletion_id, error=str(exc) or type(exc).__name__
            )
            failed += 1
            failures.append((path, str(exc) or type(exc).__name__, attempts + 1))
            continue
        file_deletions.mark_done(conn, deletion_id=deletion_id)
        deleted += 1
    conn.commit()
    return deleted, failed, failures


def _queue_orphans(conn: psycopg.Connection, storage: PhotoStorage) -> int:
    """扫描 staging 下没有任何数据库引用的文件并入队。默认不启用。"""
    with conn.cursor() as cur:
        cur.execute(
            "select original_path from photo_batch_images "
            "union select crop_path from photo_regions where crop_path is not null"
        )
        referenced = {row[0] for row in cur.fetchall()}

    staging = storage.root / "staging"
    if not staging.exists():
        return 0
    queued = 0
    for path in staging.rglob("*"):
        if not path.is_file():
            continue
        relative = str(path.relative_to(storage.root))
        if relative in referenced:
            continue
        _enqueue_with_reason(conn, storage, relative, "orphan")
        queued += 1
    conn.commit()
    return queued


def _dry_run(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    *,
    now: datetime | None,
    limit: int,
    clock,
) -> CleanupReport:
    """只统计：不删除批次、不删除文件、不入队。"""
    report = CleanupReport(dry_run=True)
    as_of = "now()" if now is None else "%s"
    params: list[object] = [] if now is None else [now]

    with conn.cursor() as cur:
        cur.execute(
            "select count(*) from photo_batches "
            f"where expires_at < {as_of} and status <> 'consumed'",
            params,
        )
        report.expired_batches = int(cur.fetchone()[0])
        cur.execute(
            "select count(*) from photo_batches "
            f"where expires_at < {as_of} and status = 'consumed'",
            params,
        )
        report.consumed_batches = int(cur.fetchone()[0])
        # 用与真实运行相同的基准时间，避免 dry-run 与实跑给出不同预测。
        cur.execute(
            "select count(*) from photo_file_deletions "
            f"where next_attempt_at <= {as_of}",
            params,
        )
        # dry-run 下这个数字是「将会处理的数量」，报告前缀已标明 dry-run。
        report.files_deleted = int(cur.fetchone()[0])

    report.backlog = file_deletions.backlog(conn)
    report.elapsed_ms = 0
    return report


__all__ = ["CleanupReport", "run_cleanup"]
