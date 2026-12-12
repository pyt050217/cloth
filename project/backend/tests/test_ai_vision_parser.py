"""第六阶段：视觉输出 Parser（`app.ai.vision.parser`）。

只喂 JSON 字符串，不碰网络、不碰数据库。覆盖已批准规则：

- **T1** 单个区域非法（结构 / 图片序号 / 品类 / 坐标）→ 只丢弃该区域 + note；
  **顶层**结构非法 → 整份拒绝（`InvalidVisionResponse`，对应 API 502）。
- **T2** `warmth_level` 非法或缺失 → `null`，**不丢区域**。
- **T3** `regions: []` → 合法空结果 + note（对应 API 200）。
- 同一张图内 IoU > 0.8 视为重复，保留一个 + note。
- 未知字段忽略；模型自带的 `garment_id` 一律不采信。
"""

from __future__ import annotations

import json

import pytest

from app.ai.vision.errors import InvalidVisionResponse
from app.ai.vision.parser import VisionOutputParser
from app.ai.vision.schemas import ImageSize

IMAGES = (ImageSize(width=1200, height=1600),)
TWO_IMAGES = (ImageSize(width=1200, height=1600), ImageSize(width=1600, height=1200))


def _parse(payload, *, images=IMAGES):
    content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return VisionOutputParser().parse(content, images=images)


def _region(**overrides):
    region = {
        "image_index": 0,
        "category": "top",
        "color": "藏青",
        "style_tags": ["针织", "圆领"],
        "warmth_level": 3,
        "confidence": "high",
        "crop": {"x": 120, "y": 340, "w": 480, "h": 620},
    }
    region.update(overrides)
    return region


# ---- 26：正常区域 ----


def test_a_valid_region_is_parsed_with_all_suggested_fields():
    result = _parse({"regions": [_region()]})

    assert len(result.regions) == 1
    region = result.regions[0]
    assert region.image_index == 0
    assert region.category == "top"
    assert region.color == "藏青"
    assert region.style_tags == ("针织", "圆领")
    assert region.warmth_level == 3
    assert region.confidence == "high"
    assert (region.crop_x, region.crop_y, region.crop_w, region.crop_h) == (
        120,
        340,
        480,
        620,
    )
    assert result.notes == ()


def test_regions_keep_the_model_order():
    result = _parse(
        {
            "regions": [
                _region(category="top"),
                _region(category="bottom", crop={"x": 0, "y": 0, "w": 300, "h": 300}),
                _region(category="shoes", crop={"x": 10, "y": 10, "w": 200, "h": 200}),
            ]
        }
    )

    assert [r.category for r in result.regions] == ["top", "bottom", "shoes"]


def test_a_region_on_the_second_image_is_mapped_by_index():
    result = _parse(
        {"regions": [_region(image_index=1)]}, images=TWO_IMAGES
    )

    assert result.regions[0].image_index == 1


# ---- 27/28：T1 品类非法或缺失 ----


@pytest.mark.parametrize("category", ["hat", "TOP", "", None])
def test_an_unknown_category_drops_only_that_region(category):
    result = _parse(
        {
            "regions": [
                _region(category=category),
                _region(category="shoes", crop={"x": 0, "y": 0, "w": 200, "h": 200}),
            ]
        }
    )

    assert [r.category for r in result.regions] == ["shoes"]
    assert len(result.notes) == 1
    assert "品类" in result.notes[0]


def test_a_region_without_category_is_dropped():
    raw = _region()
    del raw["category"]

    result = _parse({"regions": [raw]})

    assert result.regions == ()
    assert any("品类" in note for note in result.notes)


# ---- 30/31/67：坐标规则 ----


@pytest.mark.parametrize(
    "crop",
    [
        {"x": 900, "y": 0, "w": 400, "h": 200},  # x+w > 1200
        {"x": 0, "y": 1500, "w": 200, "h": 200},  # y+h > 1600
        {"x": -1, "y": 0, "w": 200, "h": 200},  # 负数
        {"x": 0, "y": 0, "w": 127, "h": 200},  # 短边 127 < 128
        {"x": 0, "y": 0, "w": 200, "h": 127},
        {"x": 0, "y": 0, "w": 0, "h": 200},  # 零宽
        {"x": 0, "y": 0, "w": 200},  # 缺 h
        {"x": 0, "y": 0, "w": "200", "h": 200},  # 字符串
        {"x": 0, "y": 0, "w": True, "h": 200},  # bool 不是数字
        {"x": 0, "y": 0, "w": None, "h": 200},
        "not an object",
        None,
    ],
)
def test_an_illegal_crop_drops_only_that_region(crop):
    result = _parse({"regions": [_region(crop=crop)]})

    assert result.regions == ()
    assert any("坐标" in note for note in result.notes)


def test_a_region_without_crop_is_dropped():
    raw = _region()
    del raw["crop"]

    result = _parse({"regions": [raw]})

    assert result.regions == ()
    assert any("坐标" in note for note in result.notes)


def test_crop_coordinates_are_validated_against_the_server_known_image_size():
    """图片尺寸来自服务端预处理结果，不来自模型或客户端。"""
    result = _parse(
        {"regions": [_region(crop={"x": 1000, "y": 0, "w": 300, "h": 200})]}
    )

    assert result.regions == ()
    assert any("坐标" in note for note in result.notes)


def test_integral_floats_are_accepted_for_coordinates():
    result = _parse(
        {"regions": [_region(crop={"x": 120.0, "y": 340.0, "w": 480.0, "h": 620.0})]}
    )

    assert result.regions[0].crop_w == 480
    assert isinstance(result.regions[0].crop_w, int)


def test_fractional_floats_are_rejected():
    result = _parse(
        {"regions": [_region(crop={"x": 120.5, "y": 340, "w": 480, "h": 620})]}
    )

    assert result.regions == ()


# ---- 图片序号 ----


@pytest.mark.parametrize("index", [1, -1, "0", None, True, 0.5])
def test_an_unknown_image_index_drops_the_region(index):
    result = _parse({"regions": [_region(image_index=index)]})

    assert result.regions == ()
    assert any("图片" in note or "原图" in note for note in result.notes)


def test_an_integral_float_image_index_is_accepted_like_the_coordinates():
    result = _parse({"regions": [_region(image_index=0.0)]})

    assert len(result.regions) == 1
    assert result.regions[0].image_index == 0


def test_the_duplicate_note_counts_regions_without_double_counting():
    first = _region(crop={"x": 100, "y": 100, "w": 400, "h": 400})
    second = _region(crop={"x": 105, "y": 102, "w": 400, "h": 400})

    result = _parse({"regions": [first, second]})

    assert len(result.regions) == 1
    assert len(result.notes) == 1
    assert result.notes[0].count("1") == 1
    assert "已忽略 1 个无法采用的区域" in result.notes[0]


def test_two_duplicates_are_counted_as_two_dropped_regions():
    first = _region(crop={"x": 120, "y": 340, "w": 480, "h": 620})
    second = _region(crop={"x": 122, "y": 341, "w": 480, "h": 620})
    third = _region(crop={"x": 121, "y": 339, "w": 480, "h": 620})

    result = _parse({"regions": [first, second, third]})

    assert len(result.regions) == 1
    assert len(result.notes) == 1
    assert "已忽略 2 个无法采用的区域" in result.notes[0]
    assert "重复" in result.notes[0]


def test_dropped_regions_of_different_reasons_are_counted_separately():
    duplicate_a = _region(crop={"x": 100, "y": 100, "w": 400, "h": 400})
    duplicate_b = _region(crop={"x": 103, "y": 101, "w": 400, "h": 400})
    duplicate_c = _region(crop={"x": 104, "y": 102, "w": 400, "h": 400})

    result = _parse(
        {
            "regions": [
                duplicate_a,
                duplicate_b,
                duplicate_c,
                _region(category="hat"),
            ]
        }
    )

    assert len(result.regions) == 1
    joined = "\n".join(result.notes)
    assert "已忽略 2 个无法采用的区域：重复区域" in joined
    assert "已忽略 1 个无法采用的区域：品类" in joined


# ---- T2：warmth_level ----


@pytest.mark.parametrize("warmth", [6, 0, -1, "3", 2.5, None, True, [], {}])
def test_an_illegal_warmth_level_becomes_null_without_dropping_the_region(warmth):
    result = _parse({"regions": [_region(warmth_level=warmth)]})

    assert len(result.regions) == 1
    assert result.regions[0].warmth_level is None


def test_a_missing_warmth_level_becomes_null():
    raw = _region()
    del raw["warmth_level"]

    result = _parse({"regions": [raw]})

    assert len(result.regions) == 1
    assert result.regions[0].warmth_level is None


@pytest.mark.parametrize("warmth", [1, 5])
def test_warmth_level_bounds_are_kept(warmth):
    result = _parse({"regions": [_region(warmth_level=warmth)]})

    assert result.regions[0].warmth_level == warmth


# ---- 可选字段 ----


@pytest.mark.parametrize("color", [None, 3, "", "   ", [], {}])
def test_an_optional_color_that_is_not_a_non_empty_string_becomes_null(color):
    result = _parse({"regions": [_region(color=color)]})

    assert len(result.regions) == 1
    assert result.regions[0].color is None


@pytest.mark.parametrize("tags", [None, "针织", 3, ["针织", 3, "", "  ", "针织"]])
def test_style_tags_are_normalised_to_unique_non_empty_strings(tags):
    result = _parse({"regions": [_region(style_tags=tags)]})

    assert len(result.regions) == 1
    assert all(isinstance(tag, str) and tag.strip() for tag in result.regions[0].style_tags)
    assert len(set(result.regions[0].style_tags)) == len(result.regions[0].style_tags)


def test_a_missing_style_tags_becomes_an_empty_tuple():
    raw = _region()
    del raw["style_tags"]

    result = _parse({"regions": [raw]})

    assert result.regions[0].style_tags == ()


@pytest.mark.parametrize("confidence", ["certain", 3, "", None])
def test_an_unknown_confidence_becomes_null(confidence):
    result = _parse({"regions": [_region(confidence=confidence)]})

    assert len(result.regions) == 1
    assert result.regions[0].confidence is None


# ---- 32/68：IoU 去重 ----


def test_duplicate_regions_with_iou_above_the_threshold_keep_one():
    first = _region(crop={"x": 100, "y": 100, "w": 400, "h": 400})
    second = _region(
        category="top",
        color="藏青",
        crop={"x": 110, "y": 105, "w": 400, "h": 400},
    )

    result = _parse({"regions": [first, second]})

    assert len(result.regions) == 1
    assert any("重复" in note for note in result.notes)


def test_regions_below_the_iou_threshold_are_both_kept():
    first = _region(crop={"x": 0, "y": 0, "w": 300, "h": 400})
    second = _region(crop={"x": 600, "y": 0, "w": 300, "h": 400})

    result = _parse({"regions": [first, second]})

    assert len(result.regions) == 2
    assert not any("重复" in note for note in result.notes)


def test_duplicate_detection_only_compares_regions_on_the_same_image():
    first = _region(image_index=0)
    second = _region(image_index=1)

    result = _parse({"regions": [first, second]}, images=TWO_IMAGES)

    assert len(result.regions) == 2


# ---- T3 / 62：空结果 ----


def test_an_empty_region_list_is_a_valid_result_with_a_note():
    result = _parse({"regions": []})

    assert result.regions == ()
    assert len(result.notes) == 1
    assert "未识别到" in result.notes[0]


def test_all_regions_invalid_still_yields_an_empty_valid_result():
    result = _parse(
        {"regions": [_region(category="hat"), _region(crop=None)]}
    )

    assert result.regions == ()
    assert any("品类" in note for note in result.notes)
    assert any("坐标" in note for note in result.notes)
    assert any("未识别到" in note for note in result.notes)


# ---- 33/63：顶层非法 → 整份拒绝 ----


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "not json",
        "[]",
        "null",
        '"string"',
        "42",
        "{}",
        '{"regions": {}}',
        '{"regions": null}',
        '{"regions": "top"}',
    ],
)
def test_invalid_top_level_output_is_rejected_entirely(content):
    with pytest.raises(InvalidVisionResponse):
        VisionOutputParser().parse(content, images=IMAGES)


def test_a_region_that_is_not_an_object_is_dropped_not_fatal():
    result = _parse({"regions": ["a string", 42, None, _region()]})

    assert len(result.regions) == 1
    assert any("结构" in note for note in result.notes)


# ---- 34/35：向前兼容与不信任模型 ----


def test_unknown_fields_are_ignored():
    result = _parse(
        {
            "regions": [_region(extra_field="ignore me", bbox=[1, 2, 3, 4])],
            "model_version": "whatever",
        }
    )

    assert len(result.regions) == 1


def test_a_model_supplied_garment_id_is_not_trusted_or_returned():
    result = _parse(
        {"regions": [_region(garment_id="11111111-1111-1111-1111-111111111111")]}
    )

    region = result.regions[0]
    assert not hasattr(region, "garment_id")


def test_notes_count_the_dropped_regions_by_reason():
    result = _parse(
        {
            "regions": [
                _region(category="hat"),
                _region(category="hat", crop={"x": 0, "y": 0, "w": 200, "h": 200}),
                _region(crop={"x": 0, "y": 0, "w": 10, "h": 200}),
            ]
        }
    )

    joined = "\n".join(result.notes)
    assert "2" in joined and "品类" in joined
    assert "1" in joined and "坐标" in joined


# ---- 第二轮：多衣物识别专项 ----


def test_one_photo_can_hold_multiple_garments():
    """一张日常照片同时检出一整套衣物（上衣/下装/鞋）。"""
    regions = [
        _region(category="top", crop={"x": 0, "y": 0, "w": 500, "h": 500}),
        _region(category="bottom", crop={"x": 620, "y": 0, "w": 500, "h": 700}),
        _region(category="shoes", crop={"x": 300, "y": 800, "w": 300, "h": 300}),
    ]
    result = _parse({"regions": regions})

    assert [r.category for r in result.regions] == ["top", "bottom", "shoes"]


def test_two_tops_on_the_same_photo_are_both_kept():
    """允许同一照片里出现多个 top（不是把整套当一件）。"""
    regions = [
        _region(crop={"x": 0, "y": 0, "w": 400, "h": 400}),
        _region(crop={"x": 600, "y": 0, "w": 400, "h": 400}),
    ]
    result = _parse({"regions": regions})

    assert len(result.regions) == 2
    assert all(r.category == "top" for r in result.regions)


def test_multiple_photos_accumulate_regions():
    """多张照片分别检出的区域会累计，各自保留 image_index。"""
    regions = [
        _region(image_index=0, crop={"x": 0, "y": 0, "w": 400, "h": 400}),
        _region(image_index=1, crop={"x": 0, "y": 0, "w": 400, "h": 400}),
        _region(image_index=1, category="bottom", crop={"x": 600, "y": 0, "w": 400, "h": 400}),
    ]
    result = _parse({"regions": regions}, images=TWO_IMAGES)

    assert len(result.regions) == 3
    assert [r.image_index for r in result.regions] == [0, 1, 1]


def test_a_partially_invalid_region_does_not_poison_the_rest():
    """部分区域非法（越界坐标）只丢弃它自己，其余有效区域照常保留。"""
    regions = [
        _region(crop={"x": 0, "y": 0, "w": 400, "h": 400}),
        _region(crop={"x": 1000, "y": 1400, "w": 900, "h": 900}),  # 越界
        _region(category="bottom", crop={"x": 600, "y": 0, "w": 400, "h": 400}),
    ]
    result = _parse({"regions": regions})

    assert [r.category for r in result.regions] == ["top", "bottom"]
    assert any("已忽略 1 个无法采用的区域" in note for note in result.notes)
