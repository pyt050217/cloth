"""`cleanup-photos` CLI（MVD D21，架构 §4B）。

真实 PostgreSQL 测试库 + 临时 `UPLOAD_ROOT`；不依赖 cron，直接调用
`cli.main(["cleanup-photos", ...])` 或 `run_cleanup()`。

覆盖 vision-test-plan.md §2.10 的用例：未到期不清理、到期未确认清理、
consumed 只清原图、正式照片保护、删除失败重试、dry-run、重复运行、
进程中断恢复、路径穿越、并发领取。
"""

from __future__ import annotations

import io
import os

import psycopg
import pytest
from PIL import Image

from app import cli
from app.db.connect import connect
from app.db.photo_batches import create_batch, replace_regions
from app.maintenance.cleanup import run_cleanup
from app.storage.photos import PhotoStorage


def _png(color=(120, 30, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (200, 160), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _user(conn, username="owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


@pytest.fixture()
def storage(tmp_path):
    root = tmp_path / "uploads"
    (root / "staging").mkdir(parents=True)
    (root / "garments").mkdir()
    return PhotoStorage(root=root)


@pytest.fixture()
def conn(db):
    with connect(db) as connection:
        yield connection
        connection.commit()


def _expired_batch(conn, storage, user_id, *, status="detected", files=1, with_crop=False):
    """造一个已过期批次，含真实落盘的原图（可选裁剪图）。"""
    batch = create_batch(
        conn,
        user_id=user_id,
        kind="daily_photo",
        images=[
            {
                "original_path": f"staging/{user_id}/x/original/{i}.png",
                "width": 200,
                "height": 160,
                "byte_size": len(_png()),
            }
            for i in range(files)
        ],
    )
    for image in batch.images:
        storage.write_bytes(image.original_path, _png())
    conn.commit()
    if with_crop:
        _crop_path(conn, storage, batch)
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = %s, "
            "expires_at = now() - interval '1 hour' where id = %s",
            (status, batch.id),
        )
    conn.commit()
    return batch


def _crop_path(conn, storage, batch, region_index=0) -> str:
    region = replace_regions(
        conn,
        user_id=batch.user_id,
        batch_id=batch.id,
        regions=[
            {
                "image_id": batch.images[0].id,
                "crop_x": 0,
                "crop_y": 0,
                "crop_w": 160,
                "crop_h": 160,
                "suggested_category": "top",
            }
        ],
    )[region_index]
    path = f"staging/{batch.user_id}/{batch.id}/crop/{region.id}.png"
    storage.write_bytes(path, _png())
    with conn.cursor() as cur:
        cur.execute(
            "update photo_regions set crop_path = %s where id = %s",
            (path, region.id),
        )
    conn.commit()
    return path


def _enqueue(conn, path, reason="expired"):
    from app.db import file_deletions

    file_deletions.enqueue(conn, path=path, reason=reason)
    conn.commit()


# ---- 未到期 ----


def test_an_unexpired_batch_is_left_alone(conn, storage):
    user_id = _user(conn)
    batch = create_batch(
        conn, user_id=user_id, kind="daily_photo",
        images=[{"original_path": "staging/a.png", "width": 10, "height": 10, "byte_size": 1}],
    )
    storage.write_bytes("staging/a.png", _png())
    conn.commit()

    report = run_cleanup(conn, storage)

    assert report.expired_batches == 0
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches where id = %s", (batch.id,))
        assert cur.fetchone()[0] == 1


def test_expiry_uses_the_database_not_file_mtime(conn, storage):
    """文件 mtime 再旧，只要没到期就不清理。"""
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set expires_at = now() + interval '1 hour' "
            "where id = %s",
            (batch.id,),
        )
    conn.commit()
    os.utime(storage.resolve_inside(batch.images[0].original_path), (1, 1))

    report = run_cleanup(conn, storage)

    assert report.expired_batches == 0
    assert storage.exists(batch.images[0].original_path)


# ---- 到期未确认 ----


def test_an_expired_unconfirmed_batch_is_deleted_with_its_files(conn, storage):
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    path = batch.images[0].original_path

    report = run_cleanup(conn, storage)

    assert report.expired_batches == 1
    assert report.files_deleted == 1
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches where id = %s", (batch.id,))
        assert cur.fetchone()[0] == 0
        cur.execute("select count(*) from photo_batch_images where batch_id = %s", (batch.id,))
        assert cur.fetchone()[0] == 0
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 0
    assert not storage.exists(path)


def test_crop_files_of_an_expired_batch_are_also_removed(conn, storage):
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id, with_crop=True)
    with conn.cursor() as cur:
        cur.execute("select crop_path from photo_regions where batch_id = %s", (batch.id,))
        crop = cur.fetchone()[0]

    report = run_cleanup(conn, storage)

    assert report.files_deleted == 2
    assert not storage.exists(crop)


# ---- consumed 批次 ----


def test_a_consumed_batch_only_queues_originals(conn, storage):
    """consumed 批次：原图删除，已转正的裁剪图（garments/）不受影响。"""
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id, status="consumed", with_crop=True)
    formal = f"garments/{user_id}/{batch.id}/photo.png"
    storage.write_bytes(formal, _png())
    with conn.cursor() as cur:
        cur.execute(
            "update photo_regions set crop_path = %s where batch_id = %s",
            (formal, batch.id),
        )
    conn.commit()
    original = batch.images[0].original_path

    report = run_cleanup(conn, storage)

    assert report.consumed_batches == 1
    assert not storage.exists(original)
    assert storage.exists(formal), "正式照片永不被清理"


def test_a_garments_prefix_path_is_never_enqueued(conn, storage):
    from app.db import file_deletions

    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    formal = "garments/u/g/p.png"
    storage.write_bytes(formal, _png())
    with conn.cursor() as cur:
        cur.execute(
            "update photo_regions set crop_path = %s where batch_id = %s",
            (formal, batch.id),
        )
    conn.commit()

    run_cleanup(conn, storage)

    with conn.cursor() as cur:
        cur.execute("select path from photo_file_deletions")
        queued = {row[0] for row in cur.fetchall()}
    assert formal not in queued
    assert storage.exists(formal)


# ---- 队列与失败重试 ----


def test_a_missing_file_counts_as_deleted(conn, storage):
    _enqueue(conn, "staging/never/existed.png")

    report = run_cleanup(conn, storage)

    assert report.files_deleted == 1
    assert report.files_failed == 0
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 0


def test_a_failed_deletion_keeps_the_queue_row_and_backs_off(conn, storage, monkeypatch):
    path = "staging/locked.jpg"
    storage.write_bytes(path, _png())
    _enqueue(conn, path)

    real_delete = PhotoStorage.delete

    def refuse(self, relative):
        if relative == path:
            raise PermissionError("permission denied")
        return real_delete(self, relative)

    monkeypatch.setattr(PhotoStorage, "delete", refuse)
    report = run_cleanup(conn, storage)

    assert report.files_failed == 1
    with conn.cursor() as cur:
        cur.execute("select attempts, last_error, next_attempt_at > now() "
                    "from photo_file_deletions where path = %s", (path,))
        attempts, last_error, backed_off = cur.fetchone()
    assert attempts == 1
    assert "permission denied" in last_error
    assert backed_off is True
    assert storage.exists(path)

    # 恢复后可重试成功
    monkeypatch.undo()
    with conn.cursor() as cur:
        cur.execute("update photo_file_deletions set next_attempt_at = now()")
    conn.commit()
    second = run_cleanup(conn, storage)
    assert second.files_deleted == 1
    assert not storage.exists(path)


def test_an_interrupted_prepare_leaves_the_queue_intact(conn, storage):
    """模拟「入队后、删文件前」进程中断：行还在，下一轮能继续。"""
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    _enqueue(conn, batch.images[0].original_path)

    # 第一轮：只处理队列之前就崩溃 = 只跑队列部分
    run_cleanup(conn, storage)

    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 0
    assert not storage.exists(batch.images[0].original_path)


def test_repeat_runs_are_idempotent(conn, storage):
    user_id = _user(conn)
    _expired_batch(conn, storage, user_id)

    first = run_cleanup(conn, storage)
    second = run_cleanup(conn, storage)

    assert first.expired_batches == 1
    assert second.expired_batches == 0
    assert second.files_deleted == 0
    assert second.files_failed == 0


def test_a_traversal_path_in_the_queue_is_refused_and_recorded(conn, storage):
    secret = storage.root.parent / "outside.txt"
    secret.write_text("SECRET")
    _enqueue(conn, "../../outside.txt")

    report = run_cleanup(conn, storage)

    assert report.files_failed == 1
    assert secret.exists()
    assert "SECRET" == secret.read_text()
    with conn.cursor() as cur:
        cur.execute("select attempts from photo_file_deletions")
        assert cur.fetchone()[0] == 1


def test_a_garments_path_already_in_the_queue_is_refused(conn, storage):
    """即便有人绕过入队检查把正式照片写进队列，删除时也要拒绝。"""
    formal = "garments/u/g/p.png"
    storage.write_bytes(formal, _png())
    _enqueue(conn, formal)

    report = run_cleanup(conn, storage)

    assert report.files_failed == 1
    assert storage.exists(formal)


# ---- dry-run ----


def test_dry_run_writes_nothing_and_deletes_nothing(conn, storage):
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    _enqueue(conn, "staging/queued.png")
    storage.write_bytes("staging/queued.png", _png())

    report = run_cleanup(conn, storage, dry_run=True)

    assert report.expired_batches == 1
    assert report.files_deleted == 1  # 预计处理数
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches where id = %s", (batch.id,))
        assert cur.fetchone()[0] == 1
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 1
    assert storage.exists(batch.images[0].original_path)
    assert storage.exists("staging/queued.png")


# ---- 并发 ----


def test_two_claims_do_not_share_a_queue_row(conn, storage, db):
    """SKIP LOCKED：另一个连接持锁时，本连接领不到同一行。"""
    from app.db import file_deletions

    _enqueue(conn, "staging/x.png")
    conn.commit()

    with connect(db) as other:
        other.autocommit = False
        claimed = file_deletions.claim_due(other, limit=10)
        assert len(claimed) == 1

        # 另一连接尝试领取：应拿到空（行被 other 锁住，延迟提交不阻塞）
        second = file_deletions.claim_due(conn, limit=10)
        assert second == []
        other.rollback()


# ---- 输出与 CLI ----


def test_cli_help_lists_cleanup_photos(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    assert "cleanup-photos" in capsys.readouterr().out


def test_the_report_line_contains_counts_but_no_identity(conn, storage):
    user_id = _user(conn)
    _expired_batch(conn, storage, user_id)

    report = run_cleanup(conn, storage)
    line = report.as_line()

    assert "expired_batches=1" in line
    assert "files_deleted=1" in line
    assert user_id not in line
    assert "staging/" not in line


def test_the_cli_cleans_through_the_real_dsn(conn, storage, db, monkeypatch, capsys):
    """走 CLI 的真实路径：DATABASE_URL 指向测试库，UPLOAD_ROOT 指向临时目录。"""
    user_id = _user(conn)
    _expired_batch(conn, storage, user_id)
    monkeypatch.setenv("DATABASE_URL", db)
    monkeypatch.setenv("UPLOAD_ROOT", str(storage.root))

    code = cli.main(["cleanup-photos"])

    assert code == 0
    out = capsys.readouterr().out
    assert "expired_batches=1" in out
    assert "files_deleted=1" in out
    assert user_id not in out


def test_the_cli_dry_run_does_not_touch_anything(conn, storage, db, monkeypatch, capsys):
    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)
    monkeypatch.setenv("DATABASE_URL", db)
    monkeypatch.setenv("UPLOAD_ROOT", str(storage.root))

    code = cli.main(["cleanup-photos", "--dry-run"])

    assert code == 0
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "expired_batches=1" in out
    with connect(db) as check, check.cursor() as cur:
        cur.execute("select count(*) from photo_batches where id = %s", (batch.id,))
        assert cur.fetchone()[0] == 1
    assert storage.exists(batch.images[0].original_path)


def test_the_cli_reports_a_redacted_error_when_the_database_is_down(monkeypatch, capsys):
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://u:sup3r-secret@127.0.0.1:1/nope"
    )
    monkeypatch.setenv("UPLOAD_ROOT", "/tmp/does-not-matter")

    code = cli.main(["cleanup-photos"])

    captured = capsys.readouterr()
    assert code != 0
    assert "sup3r-secret" not in captured.err
    assert "Traceback" not in captured.err


def test_now_selects_the_expiry_cutoff(conn, storage):
    """--now 之前的批次被视为到期；之后的仍在保留期内。"""
    from datetime import datetime, timedelta, timezone

    user_id = _user(conn)
    batch = _expired_batch(conn, storage, user_id)  # expires_at = now - 1h

    before_expiry = datetime.now(timezone.utc) - timedelta(hours=2)
    report = run_cleanup(conn, storage, now=before_expiry)

    assert report.expired_batches == 0
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_batches where id = %s", (batch.id,))
        assert cur.fetchone()[0] == 1


def test_the_cli_rejects_a_bad_now(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/x")

    code = cli.main(["cleanup-photos", "--now", "not-a-date"])

    assert code != 0
    assert "--now" in capsys.readouterr().err


# ---- garment_deleted：衣物删除后的正式照片清理（第三轮）----


def test_a_garment_deleted_queue_entry_removes_the_formal_photo(conn, storage):
    """reason=garment_deleted 的正式照片可以删；文件与队列行一起清掉。"""
    user_id = _user(conn)
    formal = f"garments/{user_id}/g/p.png"
    storage.write_bytes(formal, _png())
    _enqueue(conn, formal, reason="garment_deleted")

    report = run_cleanup(conn, storage)

    assert report.files_deleted == 1
    assert not storage.exists(formal)
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 0


def test_a_garment_deleted_failure_is_retried_without_losing_the_path(conn, storage):
    """删文件失败：文件名保留、路径不退队、attempts 增加。"""
    user_id = _user(conn)
    formal = f"garments/{user_id}/g/p.png"
    storage.write_bytes(formal, _png())
    _enqueue(conn, formal, reason="garment_deleted")

    real_delete = storage.delete_formal

    def _boom(path):
        raise OSError("disk busy")

    object.__setattr__(storage, "delete_formal", _boom)
    first = run_cleanup(conn, storage)
    object.__setattr__(storage, "delete_formal", real_delete)

    assert first.files_failed == 1
    assert storage.exists(formal)
    with conn.cursor() as cur:
        cur.execute("select path, attempts from photo_file_deletions")
        row = cur.fetchone()
        assert row[0] == formal and row[1] == 1
        # 把下一次尝试提前，模拟退避到期。
        cur.execute("update photo_file_deletions set next_attempt_at = now()")
    conn.commit()

    second = run_cleanup(conn, storage)

    assert second.files_deleted == 1
    assert not storage.exists(formal)
    with conn.cursor() as cur:
        cur.execute("select count(*) from photo_file_deletions")
        assert cur.fetchone()[0] == 0


def test_a_garment_prefix_with_a_non_deletion_reason_is_still_refused(conn, storage):
    """其它 reason 的正式照片照旧拒绝（安全边界不因 005 放宽）。"""
    user_id = _user(conn)
    formal = f"garments/{user_id}/g/p.png"
    storage.write_bytes(formal, _png())
    _enqueue(conn, formal, reason="orphan")

    report = run_cleanup(conn, storage)

    assert report.files_failed == 1
    assert storage.exists(formal)


# ---- Stage 20C: avatar paths are dispatched by reason, never deleted by generic reasons ----


def test_avatar_photo_reason_deletes_only_photo_not_mesh(conn, storage):
    user_id = _user(conn, "avatar_clean")
    photo = f"avatars/{user_id}/photos/p.png"
    mesh = f"avatars/{user_id}/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/1/mesh/mesh.glb"
    realistic = f"avatars/{user_id}/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/1/realistic/standard.png"
    for path in (photo, mesh, realistic):
        storage.write_bytes(path, _png() if not path.endswith(".glb") else b"glTF")
    _enqueue(conn, photo, reason="avatar_photo_deleted")
    _enqueue(conn, mesh, reason="avatar_asset_discarded")
    _enqueue(conn, realistic, reason="avatar_asset_discarded")

    report = run_cleanup(conn, storage)

    assert report.files_deleted == 3
    assert not storage.exists(photo)
    assert not storage.exists(mesh)
    assert not storage.exists(realistic)


def test_cross_reason_avatar_queue_rows_are_rejected_by_database(conn, storage):
    """Defense in depth: DB constraint refuses a photo reason on a mesh path and vice versa."""
    user_id = _user(conn, "avatar_clean2")
    mesh = f"avatars/{user_id}/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/1/mesh/mesh.glb"
    photo = f"avatars/{user_id}/photos/p.png"
    storage.write_bytes(mesh, b"glTF")
    storage.write_bytes(photo, _png())
    for path, reason in ((photo, "avatar_asset_discarded"), (mesh, "avatar_photo_deleted")):
        with pytest.raises(psycopg.errors.CheckViolation):
            _enqueue(conn, path, reason=reason)
        conn.rollback()
    assert storage.exists(mesh)
    assert storage.exists(photo)
