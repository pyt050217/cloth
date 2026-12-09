"""T1.1 衣物校验：最低字段、枚举、候选资格（MVD R1：无照片字段）。

最低必填 = 名称 / 类别 / 地点 / 洗涤状态；缺失要报出具体字段名。
"""

import dataclasses

import pytest

from app.core.garments import (
    is_confirmed_and_owned,
    validate_garment,
)
from app.core.models import (
    Category,
    ConfirmationStatus,
    Garment,
    OwnershipStatus,
    WashStatus,
)


def _payload(**overrides):
    base = {
        "name": "白色T恤",
        "category": "top",
        "location_id": "loc-1",
        "wash_status": "available",
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


# ---- 最低字段 ----


def test_empty_payload_lists_all_four_required_fields():
    result = validate_garment({})

    assert result.is_valid is False
    assert set(result.missing) == {"name", "category", "location_id", "wash_status"}


def test_blank_string_counts_as_missing():
    result = validate_garment(_payload(name="   "))

    assert "name" in result.missing
    assert result.is_valid is False


def test_none_counts_as_missing():
    result = validate_garment(_payload(location_id=None))

    assert "location_id" in result.missing


def test_valid_payload_passes_and_has_no_missing_fields():
    result = validate_garment(_payload())

    assert result.is_valid is True
    assert result.missing == ()
    assert result.invalid == {}


# ---- 枚举校验 ----


def test_unknown_category_is_invalid_and_lists_allowed_values():
    result = validate_garment(_payload(category="帽子"))

    assert result.is_valid is False
    assert "category" in result.invalid
    message = result.invalid["category"]
    for allowed in ("top", "bottom", "dress", "shoes"):
        assert allowed in message


def test_unknown_wash_status_is_invalid():
    result = validate_garment(_payload(wash_status="clean"))

    assert "wash_status" in result.invalid


def test_enum_members_are_accepted_instead_of_strings():
    result = validate_garment(
        _payload(category=Category.DRESS, wash_status=WashStatus.NEEDS_WASH)
    )

    assert result.is_valid is True


def test_unknown_confirmation_status_is_invalid():
    result = validate_garment(_payload(confirmation_status="maybe"))

    assert "confirmation_status" in result.invalid


# ---- 可选字段 ----


def test_price_cents_must_be_non_negative_integer():
    assert validate_garment(_payload(price_cents=12900)).is_valid is True
    assert validate_garment(_payload(price_cents=None)).is_valid is True

    for bad in (-1, 12.5, True, "12900"):
        result = validate_garment(_payload(price_cents=bad))
        assert "price_cents" in result.invalid, bad


def test_style_tags_must_be_a_list_of_strings():
    assert validate_garment(_payload(style_tags=["休闲", "运动"])).is_valid is True

    assert "style_tags" in validate_garment(_payload(style_tags="休闲")).invalid


def test_unknown_field_is_rejected_instead_of_silently_dropped():
    result = validate_garment(_payload(photo_path="x.jpg"))

    assert result.is_valid is False
    assert "photo_path" in result.unknown


# ---- 数据模型 ----


def test_garment_model_has_no_photo_field():
    names = {f.name for f in dataclasses.fields(Garment)}

    assert "photo_path" not in names
    assert "photo" not in names


def test_garment_is_immutable():
    garment = Garment(
        id="g-1",
        user_id="u-1",
        name="白衬衫",
        category=Category.TOP,
        location_id="loc-1",
        wash_status=WashStatus.AVAILABLE,
    )

    with pytest.raises(dataclasses.FrozenInstanceError):
        garment.name = "黑衬衫"  # type: ignore[misc]


# ---- 候选资格（只做 T1.1 负责的那几条） ----


def _garment(**overrides):
    fields = dict(
        id="g-1",
        user_id="u-1",
        name="白衬衫",
        category=Category.TOP,
        location_id="loc-1",
        wash_status=WashStatus.AVAILABLE,
    )
    fields.update(overrides)
    return Garment(**fields)


def test_confirmed_active_garment_passes_gate():
    assert is_confirmed_and_owned(_garment()) is True


def test_pending_garment_is_not_eligible():
    assert (
        is_confirmed_and_owned(
            _garment(confirmation_status=ConfirmationStatus.PENDING)
        )
        is False
    )


@pytest.mark.parametrize(
    "ownership", [OwnershipStatus.DISCARDED, OwnershipStatus.GIFTED]
)
def test_not_owned_garment_is_not_eligible(ownership):
    assert is_confirmed_and_owned(_garment(ownership_status=ownership)) is False


def test_deleted_garment_is_not_eligible():
    from datetime import datetime, timezone

    assert (
        is_confirmed_and_owned(_garment(deleted_at=datetime.now(timezone.utc)))
        is False
    )
