"""衣物删除编排（`app.api.garment_deletion`，第三轮任务 A）。

真实 PostgreSQL 测试库 + 临时 `UPLOAD_ROOT`。重点验证事务与文件语义：

- 删除软删衣物、删照片行、入队路径、提交后删文件；
- 数据库中途失败 → 整体回滚，不删文件、不留队列行；
- 文件删除失败 → 路径留在队列里可重试；
- 重复删除、他人衣物、不存在衣物；
- 不影响其它衣物与用户。
"""

from __future__ import annotations

import io
import uuid

import psycopg
import pytest
from PIL import Image

from app.api.garment_deletion import delete_garment_with_photos
from app.db import file_deletions
from app.db.connect import connect
from app.storage.photos import PhotoStorage


def _png(color=(20, 40, 60)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (160, 120), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _user(conn, username="owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, 1) returning id",
            (username, b"\x00", b"\x01"),
        )
        return str(cur.fetchone()[0])


def _garment_with_photo(conn, storage, user_id, name="衬衫"):
    with conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name) values (%s, '家') returning id",
            (user_id,),
        )
        location = str(cur.fetchone()[0])
        cur.execute(
            "insert into garments (user_id, location_id, name, category, wash_status) "
            "values (%s, %s, %s, 'top', 'available') returning id",
            (user_id, location, name),
        )
        garment = str(cur.fetchone()[0])
        path = f"garments/{user_id}/{garment}/{uuid.uuid4()}.png"
        storage.write_bytes(path, _png())
        cur.execute(
            "insert into garment_photos "
            "(user_id, garment_id, photo_path, source_type, width, height, "
            " byte_size, sha256, position) "
            "values (%s, %s, %s, 'direct_upload', 160, 120, %s, %s, 1)",
            (user_id, garment, path, len(_png()), b"\x00" * 32),
        )
    conn.commit()
    return garment, path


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


def _count(conn, table, **where) -> int:
    clause = " and ".join(f"{key} = %s" for key in where) or "true"
    with conn.cursor() as cur:
        cur.execute(f"select count(*) from {table} where {clause}", tuple(where.values()))
        return int(cur.fetchone()[0])


def test_delete_soft_deletes_and_cleans_photos(conn, storage):
    user = _user(conn)
    garment, path = _garment_with_photo(conn, storage, user)

    result = delete_garment_with_photos(
        conn, storage, user_id=user, garment_id=garment
    )

    assert result is not None
    assert result.photo_paths == (path,)
    assert result.files_deleted == 1 and result.files_failed == 0
    assert _count(conn, "garment_photos", garment_id=garment) == 0
    assert not storage.exists(path)
    assert _count(conn, "photo_file_deletions") == 0
    with conn.cursor() as cur:
        cur.execute("select deleted_at from garments where id = %s", (garment,))
        assert cur.fetchone()[0] is not None


def test_a_database_failure_rolls_back_and_keeps_files(conn, storage, monkeypatch):
    user = _user(conn)
    garment, path = _garment_with_photo(conn, storage, user)

    def _boom(_path):
        raise OSError("delete should not be reached")

    object.__setattr__(storage, "delete_formal", _boom)

    # 让软删除那一步失败：在 delete_formal 之前入队/删照片行都已执行，
    # 这里用一个真实的 DB 错误模拟事务中途失败。
    real_cursor = conn.cursor

    class _FailingCursor:
        def __init__(self, cursor):
            self._cursor = cursor

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._cursor.__exit__(*exc)
            return False

        def execute(self, sql, params=None):
            if isinstance(sql, str) and sql.strip().startswith("update garments"):
                raise psycopg.errors.InFailedSqlTransaction("simulated failure")
            return self._cursor.execute(sql, params)

        def fetchone(self):
            return self._cursor.fetchone()

        def __getattr__(self, name):
            return getattr(self._cursor, name)

    monkeypatch.setattr(conn, "cursor", lambda *a, **k: _FailingCursor(real_cursor(*a, **k)))

    with pytest.raises(psycopg.errors.InFailedSqlTransaction):
        delete_garment_with_photos(conn, storage, user_id=user, garment_id=garment)

    monkeypatch.undo()
    conn.rollback()
    assert _count(conn, "garment_photos", garment_id=garment) == 1
    assert _count(conn, "photo_file_deletions") == 0
    assert storage.exists(path)
    with conn.cursor() as cur:
        cur.execute("select deleted_at from garments where id = %s", (garment,))
        assert cur.fetchone()[0] is None


def test_a_file_failure_keeps_the_path_queued(conn, storage):
    user = _user(conn)
    garment, path = _garment_with_photo(conn, storage, user)

    def _boom(_path):
        raise OSError("disk busy")

    object.__setattr__(storage, "delete_formal", _boom)
    result = delete_garment_with_photos(conn, storage, user_id=user, garment_id=garment)

    assert result is not None and result.files_failed == 1
    assert _count(conn, "garment_photos", garment_id=garment) == 0
    assert storage.exists(path)
    with conn.cursor() as cur:
        cur.execute("select path, reason from photo_file_deletions")
        assert cur.fetchall() == [(path, "garment_deleted")]


def test_repeated_delete_returns_none(conn, storage):
    user = _user(conn)
    garment, _path = _garment_with_photo(conn, storage, user)
    delete_garment_with_photos(conn, storage, user_id=user, garment_id=garment)

    assert delete_garment_with_photos(
        conn, storage, user_id=user, garment_id=garment
    ) is None


def test_another_users_garment_is_not_deleted(conn, storage):
    owner = _user(conn, "owner")
    other = _user(conn, "other")
    garment, path = _garment_with_photo(conn, storage, owner)

    assert delete_garment_with_photos(
        conn, storage, user_id=other, garment_id=garment
    ) is None
    assert _count(conn, "garment_photos", garment_id=garment) == 1
    assert storage.exists(path)


def test_unknown_garment_returns_none(conn, storage):
    user = _user(conn)
    assert delete_garment_with_photos(
        conn, storage, user_id=user, garment_id=str(uuid.uuid4())
    ) is None


def test_deleting_one_garment_leaves_another_intact(conn, storage):
    user = _user(conn)
    gone, gone_path = _garment_with_photo(conn, storage, user, name="删掉")
    keep, keep_path = _garment_with_photo(conn, storage, user, name="留下")

    delete_garment_with_photos(conn, storage, user_id=user, garment_id=gone)

    assert _count(conn, "garment_photos", garment_id=keep) == 1
    assert storage.exists(keep_path)
    assert not storage.exists(gone_path)
