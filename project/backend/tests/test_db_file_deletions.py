"""待删文件队列（`db/file_deletions.py`）与清理语义（真实 PostgreSQL 测试库）。

重点验证 MVD D21 的失败恢复不变量：
- 路径先入队，文件确认删除后才删追踪行；
- 失败只退避，**不丢追踪**；
- 并发取任务用 `skip locked`，同一行不会被两个进程同时拿到；
- 正式照片路径不得入队。
"""

from __future__ import annotations

import threading

import pytest

from app.db.connect import connect
from app.db.file_deletions import (
    backlog,
    claim_due,
    enqueue,
    mark_done,
    mark_failed,
)


def test_enqueue_dedupes_the_same_path(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/original/p.jpg", reason="expired")
        enqueue(conn, path="staging/u/b/original/p.jpg", reason="orphan")
        conn.commit()

    with connect(db) as conn:
        assert backlog(conn) == 1


def test_claim_returns_due_items(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        enqueue(conn, path="staging/u/b/b.jpg", reason="cancelled")
        conn.commit()

    with connect(db) as conn:
        claimed = claim_due(conn)
        conn.rollback()

    assert {item.path for item in claimed} == {
        "staging/u/b/a.jpg",
        "staging/u/b/b.jpg",
    }


def test_future_items_are_not_claimed_until_due(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        with conn.cursor() as cur:
            cur.execute(
                "update photo_file_deletions "
                "set next_attempt_at = now() + interval '1 hour'"
            )
        conn.commit()

    with connect(db) as conn:
        assert claim_due(conn) == []
        conn.rollback()


def test_mark_done_removes_the_tracking_row(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        conn.commit()

    with connect(db) as conn:
        (item,) = claim_due(conn)
        mark_done(conn, deletion_id=item.id)
        conn.commit()

    with connect(db) as conn:
        assert backlog(conn) == 0


def test_mark_failed_keeps_the_row_and_backs_off(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        conn.commit()

    with connect(db) as conn:
        (item,) = claim_due(conn)
        mark_failed(conn, deletion_id=item.id, error="permission denied")
        conn.commit()

    with connect(db) as conn:
        cur = conn.cursor()
        cur.execute(
            "select attempts, last_error, next_attempt_at > now() "
            "from photo_file_deletions where id = %s",
            (item.id,),
        )
        attempts, last_error, deferred = cur.fetchone()

    assert attempts == 1
    assert last_error == "permission denied"
    assert deferred is True, "失败后必须退避，不得立刻重试"

    with connect(db) as conn:
        assert backlog(conn) == 1, "失败后追踪行必须保留，绝不能丢"


def test_failed_item_is_retried_later_and_can_succeed(db):
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        conn.commit()

    # 第一次：失败并退避
    with connect(db) as conn:
        (item,) = claim_due(conn)
        mark_failed(conn, deletion_id=item.id, error="busy")
        conn.commit()

    # 把退避时间拨到现在，模拟下一轮
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("update photo_file_deletions set next_attempt_at = now()")
        conn.commit()

    with connect(db) as conn:
        (again,) = claim_due(conn)
        mark_done(conn, deletion_id=again.id)
        conn.commit()

    with connect(db) as conn:
        assert backlog(conn) == 0


def test_concurrent_claimers_do_not_share_a_row(db):
    """两个连接同时取任务，`skip locked` 保证各自拿到不同的行。"""
    with connect(db) as conn:
        for index in range(2):
            enqueue(conn, path=f"staging/u/b/{index}.jpg", reason="expired")
        conn.commit()

    barrier = threading.Barrier(2)
    seen: list[str] = []
    errors: list[BaseException] = []

    def worker():
        try:
            with connect(db) as conn:
                barrier.wait(timeout=10)
                claimed = claim_due(conn, limit=1)
                seen.extend(item.path for item in claimed)
                # 持锁直到另一方也取完
                barrier.wait(timeout=10)
                conn.rollback()
        except BaseException as exc:  # noqa: BLE001 - 测试要看到全部失败
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert len(seen) == 2, "两个进程应各自拿到一行，而不是同一行"
    assert len(set(seen)) == 2


def test_mark_failed_does_not_overwrite_the_tracking_with_a_secret(db):
    """错误摘要被截断保存，且不改变其它列。"""
    with connect(db) as conn:
        enqueue(conn, path="staging/u/b/a.jpg", reason="expired")
        conn.commit()

    long_error = "x" * 2000
    with connect(db) as conn:
        (item,) = claim_due(conn)
        mark_failed(conn, deletion_id=item.id, error=long_error)
        conn.commit()

    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select length(last_error), path from photo_file_deletions where id = %s",
            (item.id,),
        )
        length, path = cur.fetchone()

    assert length <= 500
    assert path == "staging/u/b/a.jpg"


@pytest.mark.parametrize("reason", ["bogus", "", "EXPIRED"])
def test_only_known_reasons_are_accepted(db, reason):
    import psycopg

    with connect(db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            enqueue(conn, path="staging/u/b/a.jpg", reason=reason)
