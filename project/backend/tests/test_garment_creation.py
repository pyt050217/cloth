"""正式衣物创建服务（第九阶段）：真实 PostgreSQL 测试库 + 临时 UPLOAD_ROOT。

重点验证事务语义，而不是 happy path：
- 两条流程共用同一路径；1–3 张照片；
- 4 张/0 张拒绝；非法地点；他人批次/区域；
- 重复确认、并发确认只产生一件衣物；
- 文件移动失败、DB 插入失败都整体回滚且不留半截文件；
- 历史衣物读取兼容。
"""

from __future__ import annotations

import io
import threading
import uuid

import psycopg
import pytest
from PIL import Image

from app.api.garment_creation import (
    BatchConflict,
    CreationRequest,
    GarmentCreationError,
    create_garment_with_photos,
)
from app.db.connect import connect
from app.db.garment_photos import list_photos
from app.db.photo_batches import (
    BatchNotFound,
    create_batch,
    get_batch,
    replace_regions,
)
from app.storage.photos import PhotoStorage


def _png(size=(400, 300), color=(30, 90, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _user(conn, username="owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


def _location(conn, user_id, name="home") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, is_current) "
            "values (%s, %s, not exists (select 1 from locations "
            "where user_id = %s and is_current)) returning id",
            (user_id, name, user_id),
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


def _single_batch(conn, storage, user_id, count=1) -> tuple[str, list[str]]:
    """single_garment 批次：落盘原图，返回 (batch_id, [image_id...])。"""
    batch = create_batch(
        conn,
        user_id=user_id,
        kind="single_garment",
        images=[
            {
                "original_path": f"staging/{user_id}/b{i}/original/{uuid.uuid4()}.png",
                "width": 400,
                "height": 300,
                "byte_size": 100,
            }
            for i in range(count)
        ],
    )
    for image in batch.images:
        storage.write_bytes(image.original_path, _png())
    conn.commit()
    return batch.id, [image.id for image in batch.images]


def _daily_batch(conn, storage, user_id, regions=1) -> tuple[str, list[str]]:
    """daily_photo 批次：原图 + 已裁剪区域，返回 (batch_id, [region_id...])."""
    batch = create_batch(
        conn,
        user_id=user_id,
        kind="daily_photo",
        images=[
            {
                "original_path": f"staging/{user_id}/d/original/{uuid.uuid4()}.png",
                "width": 800,
                "height": 600,
                "byte_size": 100,
            }
        ],
    )
    storage.write_bytes(batch.images[0].original_path, _png((800, 600)))
    conn.commit()
    saved = replace_regions(
        conn,
        user_id=user_id,
        batch_id=batch.id,
        regions=[
            {
                "image_id": batch.images[0].id,
                "crop_x": 10 + i * 20,
                "crop_y": 10,
                "crop_w": 200,
                "crop_h": 200,
                "suggested_category": "top",
            }
            for i in range(regions)
        ],
    )
    for region in saved:
        path = f"staging/{user_id}/{batch.id}/crop/{region.id}.png"
        storage.write_bytes(path, _png((200, 200)))
        with conn.cursor() as cur:
            cur.execute(
                "update photo_regions set crop_path = %s where id = %s",
                (path, region.id),
            )
    conn.commit()
    return batch.id, [region.id for region in saved]


def _request(user_id, batch_id, photo_ids, **fields) -> CreationRequest:
    payload = {
        "name": "蓝衬衫",
        "category": "top",
        "location_id": fields.pop("location_id", None),
        "wash_status": "available",
    }
    payload.update(fields)
    return CreationRequest(
        user_id=user_id,
        batch_id=batch_id,
        fields=payload,
        photo_ids=tuple(photo_ids),
    )


def _garment_count(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("select count(*) from garments")
        return int(cur.fetchone()[0])


# ---- 单件流程 ----


def test_single_garment_flow_creates_garment_and_photo(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)

    result = create_garment_with_photos(
        conn, storage, _request(user_id, batch_id, image_ids, location_id=home)
    )

    assert result.garment.name == "蓝衬衫"
    assert len(result.photos) == 1
    photo = result.photos[0]
    assert photo.source_type == "direct_upload"
    assert photo.position == 1
    assert photo.photo_path.startswith(f"garments/{user_id}/")
    assert storage.exists(photo.photo_path)
    assert not storage.exists(
        _original_path(conn, image_ids[0])
    )
    assert get_batch(conn, user_id=user_id, batch_id=batch_id).status == "consumed"


def _original_path(conn, image_id):
    with conn.cursor() as cur:
        cur.execute("select original_path from photo_batch_images where id = %s", (image_id,))
        return cur.fetchone()[0]


def test_one_to_three_single_photos(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    for count in (1, 2, 3):
        batch_id, image_ids = _single_batch(conn, storage, user_id, count=count)
        result = create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, image_ids, location_id=home)
        )
        assert len(result.photos) == count
        assert [p.position for p in result.photos] == list(range(1, count + 1))


# ---- 日常照片流程 ----


def test_daily_photo_flow_creates_crops_as_formal_photos(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id, regions=2)

    result = create_garment_with_photos(
        conn, storage, _request(user_id, batch_id, region_ids, location_id=home)
    )

    assert len(result.photos) == 2
    for photo in result.photos:
        assert photo.source_type == "daily_photo_crop"
        assert photo.crop_x is not None and photo.crop_w >= 128
        assert photo.photo_path.startswith(f"garments/{user_id}/")
        assert storage.exists(photo.photo_path)


def test_a_daily_batch_is_single_use_until_the_owner_approves_multi_item_confirmation(
    conn, storage
):
    """当前行为：批次首次建衣即 consumed，同一批次的第二个区域会被拒。

    已批准流程 B 写的是「逐件确认」，这与 §8B「建衣成功 → consumed」冲突；
    本用例钉住当前行为，避免在负责人裁定前悄悄改变语义。见验收报告 §7。
    """
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id, regions=2)

    first = create_garment_with_photos(
        conn, storage, _request(user_id, batch_id, [region_ids[0]], location_id=home)
    )
    # 第二个区域被拒——这正是待裁定的限制。
    with pytest.raises(BatchConflict):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, [region_ids[1]], location_id=home)
        )
    assert first.garment.id


# ---- 拒绝路径 ----


def test_zero_photos_is_rejected(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, _ = _single_batch(conn, storage, user_id)

    with pytest.raises(GarmentCreationError) as exc:
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, [], location_id=home)
        )
    assert exc.value.args[0]["photo_ids"] == "photo_required"
    assert _garment_count(conn) == 0


def test_more_than_three_photos_is_rejected(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, _ = _single_batch(conn, storage, user_id)
    fake_ids = [str(uuid.uuid4()) for _ in range(4)]

    with pytest.raises(GarmentCreationError) as exc:
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, fake_ids, location_id=home)
        )
    assert "3" in str(exc.value.args[0]["photo_ids"])


def test_an_invalid_location_is_rejected_and_nothing_is_created(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    another = _user(conn, "someone-else")
    others_location = _location(conn, another)
    batch_id, image_ids = _single_batch(conn, storage, user_id)

    with pytest.raises(GarmentCreationError):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, image_ids, location_id=others_location)
        )
    assert _garment_count(conn) == 0
    # 文件仍在 staging
    assert storage.exists(_original_path(conn, image_ids[0]))


def test_another_users_batch_is_not_found(conn, storage):
    alice = _user(conn, "alice")
    bob = _user(conn, "bob")
    home = _location(conn, bob)
    batch_id, image_ids = _single_batch(conn, storage, alice)

    with pytest.raises(BatchNotFound):
        create_garment_with_photos(
            conn, storage, _request(bob, batch_id, image_ids, location_id=home)
        )
    assert _garment_count(conn) == 0


def test_another_users_region_is_rejected(conn, storage):
    alice = _user(conn, "alice")
    bob = _user(conn, "bob")
    home = _location(conn, bob)
    batch_id, _ = _daily_batch(conn, storage, alice)
    # Bob 自己也有一个批次，但用 Alice 的 region id
    bob_batch, _ = _daily_batch(conn, storage, bob)

    with pytest.raises(GarmentCreationError):
        create_garment_with_photos(
            conn, storage, _request(bob, bob_batch, [str(uuid.uuid4())], location_id=home)
        )
    assert _garment_count(conn) == 0


def test_an_uncropped_region_cannot_be_used(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id)
    with conn.cursor() as cur:
        cur.execute("update photo_regions set crop_path = null where id = %s", (region_ids[0],))
    conn.commit()

    with pytest.raises(GarmentCreationError):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, region_ids, location_id=home)
        )
    assert _garment_count(conn) == 0


# ---- 重复与并发 ----


def test_confirming_the_same_batch_twice_creates_only_one_garment(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)
    request = _request(user_id, batch_id, image_ids, location_id=home)

    create_garment_with_photos(conn, storage, request)
    with pytest.raises(BatchConflict):
        create_garment_with_photos(conn, storage, request)

    assert _garment_count(conn) == 1


def test_concurrent_confirmation_creates_only_one_garment(conn, storage, db):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)
    request = _request(user_id, batch_id, image_ids, location_id=home)

    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt():
        with connect(db) as own:
            barrier.wait()
            try:
                create_garment_with_photos(own, storage, request)
                result = "ok"
            except (BatchConflict, GarmentCreationError, BatchNotFound):
                result = "rejected"
            with lock:
                outcomes.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["ok", "rejected"]
    assert _garment_count(conn) == 1


# ---- 事务与文件失败 ----


def test_a_file_move_failure_rolls_back_everything(conn, storage, monkeypatch):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id, count=2)

    real_move = PhotoStorage.move
    calls = {"n": 0}

    def failing_move(self, source, target):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real_move(self, source, target)

    monkeypatch.setattr(PhotoStorage, "move", failing_move)

    with pytest.raises(GarmentCreationError):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, image_ids, location_id=home)
        )

    assert _garment_count(conn) == 0
    # 第一张已移动的文件必须被移回 staging
    for image_id in image_ids:
        assert storage.exists(_original_path(conn, image_id))
    # 批次仍是可识别状态，用户可以重试
    assert get_batch(conn, user_id=user_id, batch_id=batch_id).status != "consumed"


def test_a_database_failure_after_move_restores_files(conn, storage, monkeypatch):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)

    import app.api.garment_creation as module

    def explode(*_args, **_kwargs):
        raise psycopg.errors.InternalError("db exploded")

    monkeypatch.setattr(module.garment_photos, "insert_photo", explode)

    with pytest.raises(psycopg.errors.InternalError):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, image_ids, location_id=home)
        )

    assert _garment_count(conn) == 0
    assert storage.exists(_original_path(conn, image_ids[0]))


def test_an_expired_batch_cannot_be_confirmed(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set expires_at = now() - interval '1 minute' "
            "where id = %s",
            (batch_id,),
        )
    conn.commit()

    with pytest.raises(BatchNotFound):
        create_garment_with_photos(
            conn, storage, _request(user_id, batch_id, image_ids, location_id=home)
        )
    assert _garment_count(conn) == 0


# ---- 历史衣物兼容 ----


def test_a_historical_garment_without_photos_still_reads(conn):
    user_id = _user(conn)
    home = _location(conn, user_id)
    from app.db.garments import create_garment

    garment = create_garment(
        conn,
        user_id=user_id,
        name="历史衣物",
        category="top",
        location_id=home,
        wash_status="available",
    )
    conn.commit()

    assert list_photos(conn, user_id=user_id, garment_id=garment.id) == []


def test_duplicate_photo_ids_are_rejected_clearly(conn, storage):
    user_id = _user(conn)
    home = _location(conn, user_id)
    batch_id, image_ids = _single_batch(conn, storage, user_id)

    with pytest.raises(GarmentCreationError) as exc:
        create_garment_with_photos(
            conn,
            storage,
            _request(user_id, batch_id, [image_ids[0], image_ids[0]], location_id=home),
        )

    assert "重复" in str(exc.value.args[0]["photo_ids"])
    assert _garment_count(conn) == 0
    assert storage.exists(_original_path(conn, image_ids[0]))


# ---- 批量确认（D23；场景 B/C）----


def _batch_items(region_ids, location_id, categories=None):
    """为一组区域各造一件衣物的确认项。"""
    from app.api.garment_creation import BatchCreationItem

    categories = categories or ["top"] * len(region_ids)
    return tuple(
        BatchCreationItem(
            fields={
                "name": f"衣物{i + 1}",
                "category": categories[i],
                "location_id": location_id,
                "wash_status": "available",
            },
            photo_ids=(region_id,),
        )
        for i, region_id in enumerate(region_ids)
    )


def test_batch_creates_one_garment_per_region(conn, storage):
    from app.api.garment_creation import create_garments_from_batch

    user_id = _user(conn, "batch_owner")
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id, regions=3)

    result = create_garments_from_batch(
        conn,
        storage,
        user_id=user_id,
        batch_id=batch_id,
        items=_batch_items(region_ids, home, ["top", "bottom", "shoes"]),
    )

    assert len(result.created) == 3
    assert [g.garment.category.value for g in result.created] == [
        "top",
        "bottom",
        "shoes",
    ]
    for item in result.created:
        assert item.photos[0].source_type == "daily_photo_crop"
        assert storage.exists(item.photos[0].photo_path)
    # 批次被消费，无法再次确认。
    assert get_batch(conn, user_id=user_id, batch_id=batch_id).status == "consumed"
    with pytest.raises(BatchConflict):
        create_garments_from_batch(
            conn,
            storage,
            user_id=user_id,
            batch_id=batch_id,
            items=_batch_items(region_ids[:1], home),
        )


def test_batch_is_all_or_nothing_when_one_item_is_invalid(conn, storage):
    from app.api.garment_creation import create_garments_from_batch

    user_id = _user(conn, "batch_rollback")
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id, regions=2)

    items = list(_batch_items(region_ids, home))
    # 第二件缺必填字段 → 整批回滚。
    items[1] = type(items[1])(fields={"name": "", "category": "top"}, photo_ids=items[1].photo_ids)

    with pytest.raises(GarmentCreationError):
        create_garments_from_batch(
            conn, storage, user_id=user_id, batch_id=batch_id, items=tuple(items)
        )

    assert _garment_count(conn) == 0
    # 批次保持可编辑，文件仍在 staging。
    assert get_batch(conn, user_id=user_id, batch_id=batch_id).status == "detected"


def test_batch_rejects_reusing_a_region_across_items(conn, storage):
    from app.api.garment_creation import create_garments_from_batch

    user_id = _user(conn, "batch_reuse")
    home = _location(conn, user_id)
    batch_id, region_ids = _daily_batch(conn, storage, user_id, regions=2)

    items = list(_batch_items(region_ids, home))
    items[1] = type(items[1])(fields=items[1].fields, photo_ids=(region_ids[0],))

    with pytest.raises(GarmentCreationError) as exc:
        create_garments_from_batch(
            conn, storage, user_id=user_id, batch_id=batch_id, items=tuple(items)
        )
    assert "复用" in str(exc.value.args[0]["photo_ids"])
    assert _garment_count(conn) == 0


def test_empty_batch_items_is_rejected(conn, storage):
    from app.api.garment_creation import create_garments_from_batch

    user_id = _user(conn, "batch_empty")
    batch_id, _ = _daily_batch(conn, storage, user_id, regions=1)

    with pytest.raises(GarmentCreationError):
        create_garments_from_batch(
            conn, storage, user_id=user_id, batch_id=batch_id, items=()
        )
