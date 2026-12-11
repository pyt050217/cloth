"""待删文件队列（`photo_file_deletions`，MVD D21）。

不变量：
- 路径**先入队**，再删除数据库行；文件确认删除后才删除队列行。
- 同一路径只排一次队（`unique(path)`），重试由 `attempts / next_attempt_at` 表达。
- 取任务用 `for update skip locked`：多个清理进程并发时不会重复处理同一行。
- 只接受相对 `UPLOAD_ROOT` 的路径；正式照片路径在存储层被拒绝入队。
"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg

BACKOFF_BASE_MINUTES = 5
BACKOFF_MAX_MINUTES = 60


@dataclass(frozen=True)
class Deletion:
    id: int
    path: str
    reason: str
    attempts: int


def enqueue(
    conn: psycopg.Connection, *, path: str, reason: str
) -> None:
    """把路径排入删除队列；已存在则忽略（幂等）。"""
    with conn.cursor() as cur:
        cur.execute(
            "insert into photo_file_deletions (path, reason) values (%s, %s) "
            "on conflict (path) do nothing",
            (path, reason),
        )


def claim_due(
    conn: psycopg.Connection, *, limit: int = 100
) -> list[Deletion]:
    """取到期的待删项并加行锁，直到本事务结束。

    调用方须在**同一事务**里完成文件删除与队列行删除；
    未提交即回滚时会自动释放锁并保留队列行（可重试）。
    """
    with conn.cursor() as cur:
        cur.execute(
            "select id, path, reason, attempts from photo_file_deletions "
            "where next_attempt_at <= now() "
            "order by id limit %s for update skip locked",
            (limit,),
        )
        return [
            Deletion(id=row[0], path=row[1], reason=row[2], attempts=row[3])
            for row in cur.fetchall()
        ]


def mark_done(conn: psycopg.Connection, *, deletion_id: int) -> None:
    """文件确认已不存在：删除追踪行。**只能在文件删除成功之后调用。**"""
    with conn.cursor() as cur:
        cur.execute("delete from photo_file_deletions where id = %s", (deletion_id,))


def mark_failed(
    conn: psycopg.Connection, *, deletion_id: int, error: str
) -> None:
    """记录一次失败并退避；**不得删除追踪行**。

    退避：`5min * min(attempts, 12)`，上限 1 小时。只保留错误摘要，
    不写文件内容或密钥。
    """
    with conn.cursor() as cur:
        cur.execute(
            "update photo_file_deletions set "
            "attempts = attempts + 1, "
            "last_error = %s, "
            "next_attempt_at = now() + make_interval(mins => "
            "  least(%s * (attempts + 1), %s)) "
            "where id = %s",
            (error[:500], BACKOFF_BASE_MINUTES, BACKOFF_MAX_MINUTES, deletion_id),
        )


def backlog(conn: psycopg.Connection) -> int:
    """当前积压条数（用于报告）。"""
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_file_deletions")
        return int(cur.fetchone()[0])


__all__ = [
    "BACKOFF_BASE_MINUTES",
    "BACKOFF_MAX_MINUTES",
    "Deletion",
    "backlog",
    "claim_due",
    "enqueue",
    "mark_done",
    "mark_failed",
]
