"""图片存储层（`storage/photos.py`）：路径安全与原子写入。

全部使用 `tmp_path`，**不碰真实 UPLOAD_ROOT**，也不需要数据库。
"""

from __future__ import annotations

import os

import pytest

from app.storage.photos import PhotoStorage, UnsafePath


@pytest.fixture()
def storage(tmp_path):
    root = tmp_path / "uploads"
    root.mkdir()
    return PhotoStorage(root=root)


# ---- 路径构造 ----


def test_staging_path_is_uuid_based_and_not_a_directory(storage):
    relative = storage.staging_original_path(
        user_id="u1", batch_id="b1", photo_id="p1", extension=".jpg"
    )
    assert relative == "staging/u1/b1/original/p1.jpg"


def test_garment_path_lives_under_the_garments_prefix(storage):
    relative = storage.garment_photo_path(
        user_id="u1", garment_id="g1", photo_id="p1", extension="webp"
    )
    assert relative == "garments/u1/g1/p1.webp"
    assert storage.is_garment_photo(relative)


@pytest.mark.parametrize("extension", [".gif", ".exe", ".svg", ""])
def test_only_whitelisted_extensions_are_accepted(storage, extension):
    with pytest.raises(UnsafePath):
        storage.staging_crop_path(
            user_id="u1", batch_id="b1", photo_id="p1", extension=extension
        )


@pytest.mark.parametrize(
    "segment",
    ["..", ".", "", "a/b", "a\\b", "a\x00b"],
)
def test_unsafe_segments_are_rejected(storage, segment):
    with pytest.raises(UnsafePath):
        storage.staging_original_path(
            user_id=segment, batch_id="b1", photo_id="p1", extension="jpg"
        )


# ---- 边界 ----


@pytest.mark.parametrize(
    "relative",
    ["../etc/passwd", "/etc/passwd", "staging/../../x.jpg", ""],
)
def test_paths_outside_the_root_are_refused(storage, relative):
    with pytest.raises(UnsafePath):
        storage.resolve_inside(relative)


def test_symlink_that_escapes_the_root_is_refused(storage, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (storage.root / "staging").mkdir()
    (storage.root / "staging" / "link").symlink_to(outside)

    with pytest.raises(UnsafePath):
        storage.resolve_inside("staging/link/evil.jpg")


def test_symlink_inside_the_root_is_allowed(storage):
    (storage.root / "staging").mkdir()
    (storage.root / "staging" / "real").mkdir()
    (storage.root / "staging" / "alias").symlink_to(storage.root / "staging" / "real")

    storage.resolve_inside("staging/alias/ok.jpg")  # 不应抛错


# ---- 正式照片永不可清理 ----


def test_garment_photos_can_never_be_deleted_by_the_cleanup_path(storage):
    relative = storage.garment_photo_path(
        user_id="u1", garment_id="g1", photo_id="p1", extension="jpg"
    )
    storage.write_bytes(relative, b"official")

    with pytest.raises(UnsafePath):
        storage.ensure_cleanable(relative)
    with pytest.raises(UnsafePath):
        storage.delete(relative)

    assert storage.exists(relative), "正式照片必须原样保留"


def test_staging_files_can_be_cleaned(storage):
    relative = storage.staging_original_path(
        user_id="u1", batch_id="b1", photo_id="p1", extension="jpg"
    )
    storage.write_bytes(relative, b"scratch")

    assert storage.delete(relative) is True
    assert storage.exists(relative) is False


# ---- 读写 ----


def test_write_is_atomic_and_leaves_no_temp_files(storage):
    relative = storage.staging_original_path(
        user_id="u1", batch_id="b1", photo_id="p1", extension="jpg"
    )
    path = storage.write_bytes(relative, b"payload")

    assert path.read_bytes() == b"payload"
    tmp_dir = storage.root / ".tmp"
    assert list(tmp_dir.iterdir()) == []


def test_failed_write_cleans_up_its_temp_file(storage, monkeypatch):
    relative = storage.staging_original_path(
        user_id="u1", batch_id="b1", photo_id="p1", extension="jpg"
    )

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        storage.write_bytes(relative, b"payload")

    tmp_dir = storage.root / ".tmp"
    assert list(tmp_dir.iterdir()) == [], "失败不得留下半截临时文件"


def test_delete_is_idempotent(storage):
    relative = storage.staging_original_path(
        user_id="u1", batch_id="b1", photo_id="p1", extension="jpg"
    )
    assert storage.delete(relative) is True
    assert storage.delete(relative) is True


def test_move_promotes_a_crop_into_the_garment_directory(storage):
    staged = storage.staging_crop_path(
        user_id="u1", batch_id="b1", photo_id="c1", extension="jpg"
    )
    storage.write_bytes(staged, b"crop")
    official = storage.garment_photo_path(
        user_id="u1", garment_id="g1", photo_id="c1", extension="jpg"
    )

    storage.move(staged, official)

    assert storage.exists(official) is True
    assert storage.exists(staged) is False


# ---- 事务回滚用的反向移动 ----


def test_revert_garment_move_puts_the_file_back_in_staging(storage):
    formal = storage.garment_photo_path(
        user_id="u1", garment_id="g1", photo_id="p1", extension="jpg"
    )
    storage.write_bytes(formal, b"data")

    storage.revert_garment_move(formal, "staging/u1/b1/original/p1.jpg")

    assert not storage.exists(formal)
    assert storage.exists("staging/u1/b1/original/p1.jpg")


def test_revert_refuses_a_non_garment_source(storage):
    storage.write_bytes("staging/u1/b1/original/p1.jpg", b"data")

    with pytest.raises(UnsafePath):
        storage.revert_garment_move(
            "staging/u1/b1/original/p1.jpg", "staging/u1/b1/original/p2.jpg"
        )


def test_revert_refuses_a_garment_target(storage):
    formal = storage.garment_photo_path(
        user_id="u1", garment_id="g1", photo_id="p1", extension="jpg"
    )
    storage.write_bytes(formal, b"data")

    with pytest.raises(UnsafePath):
        storage.revert_garment_move(formal, "garments/u1/g2/p2.jpg")
