"""Stage 20C: private avatar storage guards and cleanup reason dispatch (no DB needed for guards)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.storage.photos import PhotoStorage, UnsafePath


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), (120, 60, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def storage(tmp_path):
    return PhotoStorage(root=tmp_path / "uploads")


def test_avatar_paths_are_well_formed(storage):
    photo = storage.avatar_photo_path(user_id="u1", photo_id="p1", extension="jpg")
    assert photo == "avatars/u1/photos/p1.jpg"
    asset = storage.avatar_asset_path(
        user_id="u1", avatar_id="a1", version_no=2, subdir="mesh", filename="mesh.glb"
    )
    assert asset == "avatars/u1/a1/2/mesh/mesh.glb"
    with pytest.raises(UnsafePath):
        storage.avatar_asset_path(
            user_id="u1", avatar_id="a1", version_no=2, subdir="photos", filename="x.glb"
        )
    with pytest.raises(UnsafePath):
        storage.avatar_asset_path(
            user_id="u1", avatar_id="a1", version_no=0, subdir="mesh", filename="x.glb"
        )
    with pytest.raises(UnsafePath):
        storage.avatar_asset_path(
            user_id="u1", avatar_id="a1", version_no=1, subdir="mesh", filename="../x.glb"
        )


def test_private_avatar_paths_are_never_temporary_cleanable(storage):
    photo = storage.avatar_photo_path(user_id="u1", photo_id="p1", extension="jpg")
    asset = storage.avatar_asset_path(
        user_id="u1", avatar_id="a1", version_no=1, subdir="realistic", filename="standard.png"
    )
    for path in (photo, asset):
        assert storage.is_avatar_path(path)
        with pytest.raises(UnsafePath):
            storage.ensure_cleanable(path)
        with pytest.raises(UnsafePath):
            storage.delete(path)
    assert storage.is_avatar_photo(photo) and not storage.is_avatar_asset(photo)
    assert storage.is_avatar_asset(asset) and not storage.is_avatar_photo(asset)


def test_avatar_deleters_only_accept_their_own_kind(storage):
    photo = storage.avatar_photo_path(user_id="u1", photo_id="p1", extension="jpg")
    asset = storage.avatar_asset_path(
        user_id="u1", avatar_id="a1", version_no=1, subdir="mesh", filename="mesh.glb"
    )
    storage.write_bytes(photo, _png())
    storage.write_bytes(asset, b"glTF")
    with pytest.raises(UnsafePath):
        storage.delete_avatar_photo(asset)  # photo deleter cannot delete a mesh
    with pytest.raises(UnsafePath):
        storage.delete_avatar_asset(photo)  # asset deleter cannot delete a photo
    assert storage.delete_avatar_photo(photo) is True
    assert storage.delete_avatar_asset(asset) is True
    assert not storage.exists(photo)
    assert not storage.exists(asset)
    # idempotent
    assert storage.delete_avatar_photo(photo) is True
    assert storage.delete_avatar_asset(asset) is True


def test_symlink_escape_is_rejected(storage, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    link_dir = storage.root / "avatars" / "u1"
    link_dir.mkdir(parents=True)
    (link_dir / "photos").symlink_to(tmp_path)
    with pytest.raises(UnsafePath):
        storage.delete_avatar_photo("avatars/u1/photos/secret.txt")
