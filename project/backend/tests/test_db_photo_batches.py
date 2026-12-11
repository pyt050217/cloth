"""识别草稿存储层（第七阶段）：真实 PostgreSQL 测试库。

验证：用户隔离、过期即不可见、状态机、区域替换、原图归属，
以及建议属性按 D22 原样存回（非法 warmth 只会存 null，不会撞约束）。
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.connect import connect
from app.db.photo_batches import (
    BatchNotFound,
    BatchStateError,
    claim_for_detection,
    create_batch,
    get_batch,
    get_batch_image,
    get_region,
    list_regions,
    replace_regions,
    set_region_crop_path,
)


def _user(conn, username: str = "owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


def _image(path: str = "staging/u/b/original/p.jpg") -> dict:
    return {"original_path": path, "width": 800, "height": 600, "byte_size": 1234}


def _region(image_id: str, **extra) -> dict:
    payload = {
        "image_id": image_id,
        "crop_x": 10,
        "crop_y": 20,
        "crop_w": 200,
        "crop_h": 300,
        "suggested_category": "top",
        "suggested_color": "藏青",
        "suggested_style_tags": ["针织", "圆领"],
        "suggested_warmth_level": 3,
        "confidence": "high",
    }
    payload.update(extra)
    return payload


@pytest.fixture()
def conn(db):
    with connect(db) as connection:
        yield connection
        connection.commit()


# ---- 创建与读取 ----


def test_create_returns_batch_with_images(conn):
    user_id = _user(conn)

    batch = create_batch(
        conn, user_id=user_id, kind="daily_photo", images=[_image("a.jpg"), _image("b.jpg")]
    )
    conn.commit()

    assert batch.kind == "daily_photo"
    assert batch.status == "uploaded"
    assert batch.image_count == 2
    assert [img.original_path for img in batch.images] == ["a.jpg", "b.jpg"]


def test_get_batch_returns_the_images_in_order(conn):
    user_id = _user(conn)
    batch = create_batch(
        conn, user_id=user_id, kind="daily_photo", images=[_image("a.jpg"), _image("b.jpg")]
    )
    conn.commit()

    fetched = get_batch(conn, user_id=user_id, batch_id=batch.id)

    assert fetched is not None
    assert [img.original_path for img in fetched.images] == ["a.jpg", "b.jpg"]


def test_get_batch_is_scoped_to_the_owner(conn):
    alice = _user(conn, "alice")
    bob = _user(conn, "bob")
    batch = create_batch(conn, user_id=alice, kind="daily_photo", images=[_image()])
    conn.commit()

    assert get_batch(conn, user_id=bob, batch_id=batch.id) is None
    assert get_batch(conn, user_id="not-a-uuid", batch_id=batch.id) is None
    assert get_batch(conn, user_id=alice, batch_id="not-a-uuid") is None


def test_an_expired_batch_is_invisible(conn):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set expires_at = now() - interval '1 minute' "
            "where id = %s",
            (batch.id,),
        )
    conn.commit()

    assert get_batch(conn, user_id=user_id, batch_id=batch.id) is None
    with pytest.raises(BatchNotFound):
        claim_for_detection(conn, user_id=user_id, batch_id=batch.id)


def test_get_batch_image_requires_the_same_batch_and_an_unexpired_one(conn):
    user_id = _user(conn)
    one = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image("a.jpg")])
    two = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image("b.jpg")])
    conn.commit()

    assert get_batch_image(
        conn, user_id=user_id, batch_id=one.id, image_id=one.images[0].id
    ) is not None
    # 拿 A 的批次去取 B 的图：不算数
    assert get_batch_image(
        conn, user_id=user_id, batch_id=two.id, image_id=one.images[0].id
    ) is None


# ---- 状态机 ----


def test_claim_for_detection_allows_uploaded_and_detected(conn):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    conn.commit()

    claimed = claim_for_detection(conn, user_id=user_id, batch_id=batch.id)
    assert claimed.status == "uploaded"

    replace_regions(
        conn, user_id=user_id, batch_id=batch.id,
        regions=[_region(batch.images[0].id)],
    )
    conn.commit()

    again = claim_for_detection(conn, user_id=user_id, batch_id=batch.id)
    assert again.status == "detected"


@pytest.mark.parametrize("status", ["consumed", "cancelled"])
def test_consumed_or_cancelled_batches_cannot_be_detected(conn, status):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = %s where id = %s", (status, batch.id)
        )
    conn.commit()

    with pytest.raises(BatchStateError):
        claim_for_detection(conn, user_id=user_id, batch_id=batch.id)


# ---- 区域 ----


def test_replace_regions_persists_suggestions_and_sets_detected(conn):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    image_id = batch.images[0].id

    created = replace_regions(
        conn, user_id=user_id, batch_id=batch.id, regions=[_region(image_id)]
    )
    conn.commit()

    assert len(created) == 1
    region = created[0]
    assert region.suggested_category == "top"
    assert region.suggested_style_tags == ("针织", "圆领")
    assert region.suggested_warmth_level == 3
    assert list_regions(conn, user_id=user_id, batch_id=batch.id) == created
    assert get_batch(conn, user_id=user_id, batch_id=batch.id).status == "detected"


def test_invalid_suggestions_are_stored_as_null(conn):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])

    created = replace_regions(
        conn,
        user_id=user_id,
        batch_id=batch.id,
        regions=[
            _region(
                batch.images[0].id,
                suggested_category=None,
                suggested_warmth_level=None,
            )
        ],
    )
    conn.commit()

    assert created[0].suggested_category is None
    assert created[0].suggested_warmth_level is None


def test_replace_regions_discards_the_previous_result(conn):
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    image_id = batch.images[0].id
    replace_regions(
        conn, user_id=user_id, batch_id=batch.id,
        regions=[_region(image_id), _region(image_id, crop_x=300)],
    )
    conn.commit()

    replace_regions(
        conn, user_id=user_id, batch_id=batch.id,
        regions=[_region(image_id, crop_x=500)],
    )
    conn.commit()

    regions = list_regions(conn, user_id=user_id, batch_id=batch.id)
    assert len(regions) == 1
    assert regions[0].crop_x == 500


def test_regions_are_isolated_by_user(conn):
    alice = _user(conn, "alice")
    bob = _user(conn, "bob")
    batch = create_batch(conn, user_id=alice, kind="daily_photo", images=[_image()])
    region = replace_regions(
        conn, user_id=alice, batch_id=batch.id,
        regions=[_region(batch.images[0].id)],
    )[0]
    conn.commit()

    assert list_regions(conn, user_id=bob, batch_id=batch.id) == []
    assert get_region(
        conn, user_id=bob, batch_id=batch.id, region_id=region.id
    ) is None
    assert get_region(
        conn, user_id=alice, batch_id=batch.id, region_id=region.id
    ) is not None


def test_set_region_crop_path_writes_only_for_the_owner(conn):
    alice = _user(conn, "alice")
    bob = _user(conn, "bob")
    batch = create_batch(conn, user_id=alice, kind="daily_photo", images=[_image()])
    region = replace_regions(
        conn, user_id=alice, batch_id=batch.id,
        regions=[_region(batch.images[0].id)],
    )[0]
    conn.commit()

    set_region_crop_path(
        conn, user_id=bob, batch_id=batch.id, region_id=region.id,
        crop_path="staging/alice/b/crop/x.jpg",
    )
    conn.commit()
    assert get_region(conn, user_id=alice, batch_id=batch.id, region_id=region.id).crop_path is None

    set_region_crop_path(
        conn, user_id=alice, batch_id=batch.id, region_id=region.id,
        crop_path="staging/alice/b/crop/x.jpg",
    )
    conn.commit()
    assert get_region(
        conn, user_id=alice, batch_id=batch.id, region_id=region.id
    ).crop_path == "staging/alice/b/crop/x.jpg"


def test_replace_regions_refuses_to_overwrite_a_consumed_batch(conn):
    """模型调用期间批次被消费：写入必须失败，不能把 confirmed 草稿改回 detected。"""
    user_id = _user(conn)
    batch = create_batch(conn, user_id=user_id, kind="daily_photo", images=[_image()])
    with conn.cursor() as cur:
        cur.execute(
            "update photo_batches set status = 'consumed' where id = %s", (batch.id,)
        )
    conn.commit()

    with pytest.raises(BatchStateError):
        replace_regions(
            conn, user_id=user_id, batch_id=batch.id,
            regions=[_region(batch.images[0].id)],
        )
    conn.rollback()

    assert _batch_row(conn, batch.id)[0] == "consumed"
    assert list_regions(conn, user_id=user_id, batch_id=batch.id) == []


def _batch_row(conn, batch_id):
    with conn.cursor() as cur:
        cur.execute("select status from photo_batches where id = %s", (batch_id,))
        return cur.fetchone()
