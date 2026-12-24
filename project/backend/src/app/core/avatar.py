"""Personal avatar rules (Stage 20C): input ranges, parameter sources, photo quality.

Pure rules only: no web framework, database, network, model or image library.
The worker and API both call these functions so validation is identical on
both sides of the job queue.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping

MODEL_VERSION = "anny-0.6.2"
CALIBRATION_VERSION = "aist1991-92-female-marginal-prior-v0"

#: Engineering support envelope (adult female users, not a population claim).
#: Out-of-range raw input must be rejected explicitly; never silently clipped.
SUPPORTED_RANGE: dict[str, tuple[float, float]] = {
    "height_cm": (140.0, 190.0),
    "bust_cm": (70.0, 125.0),
    "waist_cm": (48.0, 110.0),
    "hip_cm": (75.0, 135.0),
    "shoulder_width_cm": (30.0, 46.0),
    "thigh_cm": (38.0, 70.0),
    "leg_length_cm": (55.0, 110.0),
    "torso_length_cm": (45.0, 85.0),
}

#: Weight is auxiliary only: stored as user information, never fitted or equated
#: with the Anny `weight` phenotype. Range is a sanity check, not a BMI rule.
WEIGHT_RANGE_KG: tuple[float, float] = (30.0, 200.0)

FIELD_LABELS: dict[str, str] = {
    "height_cm": "身高",
    "weight_kg": "体重",
    "bust_cm": "胸围",
    "waist_cm": "腰围",
    "hip_cm": "臀围",
    "shoulder_width_cm": "肩宽",
    "thigh_cm": "大腿围",
    "leg_length_cm": "腿长",
    "torso_length_cm": "躯干长度",
}

FIT_FIELDS: tuple[str, ...] = tuple(SUPPORTED_RANGE.keys())

PHOTO_KINDS: tuple[str, ...] = (
    "face",
    "front_full_body",
    "side_full_body",
    "back_full_body",
)

PHOTO_ROLES: tuple[str, ...] = (
    "face",
    "front_full_body",
    "side_full_body",
    "back_full_body",
    "extra",
)

SOURCE_USER_MEASURED = "user_measured"
SOURCE_MODEL_ESTIMATED = "model_estimated"

#: Third-party AI processing notice shown on the avatar photo upload screen.
#: Kept server-side so the consent record can hash an authoritative text.
CONSENT_NOTICES: dict[str, str] = {
    "avatar-photo-processing-v1": (
        "我同意上传的照片仅用于生成我的个人三维形象与试穿效果参考。"
        "当前阶段照片只保存在应用私有存储中，不公开分享；"
        "如果未来需要把照片发送给第三方 AI 模型处理，将另行单独征求我的同意。"
    ),
}

MEASUREMENT_CALIBER: dict[str, Any] = {
    "primary": "true_section_contour",
    "also_reported": ["convex_hull_envelope"],
    "note": (
        "围度按三维网格水平截面测量：主口径为真实闭合截面折线周长（更接近软尺），"
        "同时保留凸包外轮廓包络值；两种口径的差异会如实保留，不隐藏。"
    ),
}


@dataclass(frozen=True)
class TargetValidation:
    status: str  # 'ok' | 'rejected_out_of_range' | 'invalid'
    targets_cm: dict[str, float]
    weight_kg: float | None
    parameter_sources: dict[str, str]
    errors: list[dict[str, Any]]
    message: str
    raw_inputs: dict[str, Any]


def _label(field: str) -> str:
    return FIELD_LABELS.get(field, field)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_targets(raw: Mapping[str, Any] | None) -> TargetValidation:
    """Validate raw user inputs without modifying them.

    - `height_cm` is required for body fitting.
    - Unknown keys are ignored for fitting but preserved in `raw_inputs`.
    - Values outside `SUPPORTED_RANGE` produce `rejected_out_of_range`; the raw
      values are returned unchanged for storage/audit.
    """
    raw_dict: dict[str, Any] = dict(raw or {})
    errors: list[dict[str, Any]] = []
    targets: dict[str, float] = {}
    weight: float | None = None

    if "height_cm" not in raw_dict or raw_dict.get("height_cm") in (None, ""):
        errors.append(
            {
                "field": "height_cm",
                "label": _label("height_cm"),
                "reason": "required",
                "message": "身高为必填项",
            }
        )

    for field, bounds in SUPPORTED_RANGE.items():
        if field not in raw_dict or raw_dict.get(field) in (None, ""):
            continue
        value = raw_dict.get(field)
        if not _is_number(value):
            errors.append(
                {
                    "field": field,
                    "label": _label(field),
                    "reason": "not_a_number",
                    "message": f"{_label(field)}必须是数字",
                }
            )
            continue
        number = float(value)
        low, high = bounds
        if number < low or number > high:
            errors.append(
                {
                    "field": field,
                    "label": _label(field),
                    "value": number,
                    "min": low,
                    "max": high,
                    "reason": "out_of_range",
                    "message": (
                        f"{_label(field)} {number:g} 超出当前模型支持范围"
                        f"（{low:g}–{high:g}）"
                    ),
                }
            )
            continue
        targets[field] = number

    if raw_dict.get("weight_kg") not in (None, ""):
        value = raw_dict.get("weight_kg")
        if not _is_number(value):
            errors.append(
                {
                    "field": "weight_kg",
                    "label": _label("weight_kg"),
                    "reason": "not_a_number",
                    "message": "体重必须是数字",
                }
            )
        else:
            number = float(value)
            low, high = WEIGHT_RANGE_KG
            if number < low or number > high:
                errors.append(
                    {
                        "field": "weight_kg",
                        "label": _label("weight_kg"),
                        "value": number,
                        "min": low,
                        "max": high,
                        "reason": "out_of_range",
                        "message": (
                            f"体重 {number:g} 超出合理范围（{low:g}–{high:g} kg）"
                        ),
                    }
                )
            else:
                weight = number

    if errors:
        status = (
            "rejected_out_of_range"
            if any(e["reason"] == "out_of_range" for e in errors)
            else "invalid"
        )
        message = (
            "；".join(str(e["message"]) for e in errors)
            + "。未修改你的原始输入，也未发起拟合。"
        )
        return TargetValidation(
            status=status,
            targets_cm={},
            weight_kg=None,
            parameter_sources={},
            errors=errors,
            message=message,
            raw_inputs=raw_dict,
        )

    sources: dict[str, str] = {}
    for field in FIT_FIELDS:
        sources[field] = (
            SOURCE_USER_MEASURED if field in targets else SOURCE_MODEL_ESTIMATED
        )
    if weight is not None:
        sources["weight_kg"] = SOURCE_USER_MEASURED
    return TargetValidation(
        status="ok",
        targets_cm=targets,
        weight_kg=weight,
        parameter_sources=sources,
        errors=[],
        message="",
        raw_inputs=raw_dict,
    )


def consent_text_sha256(version: str) -> bytes | None:
    """SHA-256 of the authoritative notice text for a consent version."""
    text = CONSENT_NOTICES.get(version)
    if text is None:
        return None
    return hashlib.sha256(text.encode("utf-8")).digest()


def current_consent_version() -> str:
    return "avatar-photo-processing-v1"


def is_supported_photo_kind(value: object) -> bool:
    return isinstance(value, str) and value in PHOTO_KINDS


def is_supported_photo_role(value: object) -> bool:
    return isinstance(value, str) and value in PHOTO_ROLES


# ---- Photo quality heuristics (deterministic, no AI model) ----

FACE_MIN_SHORT_SIDE = 120
FULL_BODY_MIN_SHORT_SIDE = 240
BRIGHTNESS_OK = (45.0, 215.0)
BRIGHTNESS_WARN = (25.0, 235.0)
CONTRAST_MIN = 10.0
SHARPNESS_MIN = 12.0
FULL_BODY_ASPECT_MIN = 0.85
FULL_BODY_ASPECT_MAX = 2.4
FACE_ASPECT_RANGE = (0.55, 1.8)

#: Checks that cannot be automated with the current local tools and therefore
#: must stay visible to the user as "please confirm" rather than false claims.
MANUAL_CHECKS: tuple[dict[str, str], ...] = (
    {"id": "single_person", "label": "画面中只有你一人"},
    {"id": "full_body_in_frame", "label": "全身照包含从头到脚的完整身体"},
    {"id": "occlusion", "label": "身体没有明显遮挡"},
    {"id": "camera_angle", "label": "镜头接近正面、无明显俯拍/仰拍"},
    {"id": "pose", "label": "自然站直，双手不遮挡躯干"},
    {"id": "loose_clothing", "label": "衣物不过于宽松（宽松衣物会影响比例判断）"},
    {"id": "perspective", "label": "没有明显广角透视畸变"},
)


def assess_photo_quality(
    photo_kind: str,
    *,
    width: int,
    height: int,
    metrics: Mapping[str, float],
) -> dict[str, Any]:
    """Turn measured image statistics into an honest quality report.

    `metrics` carries brightness_mean / brightness_std (0-255) and
    sharpness (edge-gradient mean). The report never claims automatic face
    visibility or person-count detection.
    """
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    short_side = min(width, height)
    min_side = (
        FACE_MIN_SHORT_SIDE if photo_kind == "face" else FULL_BODY_MIN_SHORT_SIDE
    )
    size_ok = short_side >= min_side
    checks.append(
        {
            "id": "resolution",
            "status": "ok" if size_ok else "warn",
            "detail": f"短边 {short_side} px，建议不少于 {min_side} px",
        }
    )
    if not size_ok:
        warnings.append("图片分辨率偏低，细节参考可能不足")

    aspect = (height / width) if width else 0.0
    if photo_kind == "face":
        aspect_ok = FACE_ASPECT_RANGE[0] <= aspect <= FACE_ASPECT_RANGE[1]
        aspect_detail = f"宽高比 {aspect:.2f}（人脸参考建议接近竖构图）"
    else:
        aspect_ok = FULL_BODY_ASPECT_MIN <= aspect <= FULL_BODY_ASPECT_MAX
        aspect_detail = f"高/宽 {aspect:.2f}（全身照建议明显的竖向构图）"
    checks.append(
        {
            "id": "aspect_ratio",
            "status": "ok" if aspect_ok else "warn",
            "detail": aspect_detail,
        }
    )
    if not aspect_ok:
        warnings.append("构图比例与照片类型不匹配，请确认人物完整入镜")

    brightness = float(metrics.get("brightness_mean", 0.0))
    if BRIGHTNESS_OK[0] <= brightness <= BRIGHTNESS_OK[1]:
        b_status = "ok"
    elif BRIGHTNESS_WARN[0] <= brightness <= BRIGHTNESS_WARN[1]:
        b_status = "warn"
    else:
        b_status = "warn"
    checks.append(
        {
            "id": "brightness",
            "status": b_status,
            "detail": f"平均亮度 {brightness:.1f}/255",
        }
    )
    if b_status != "ok":
        warnings.append("照片偏暗或过亮，可能影响外观参考")

    contrast = float(metrics.get("brightness_std", 0.0))
    contrast_ok = contrast >= CONTRAST_MIN
    checks.append(
        {
            "id": "contrast",
            "status": "ok" if contrast_ok else "warn",
            "detail": f"亮度标准差 {contrast:.1f}",
        }
    )
    if not contrast_ok:
        warnings.append("画面对比度偏低")

    sharpness = float(metrics.get("sharpness", 0.0))
    sharp_ok = sharpness >= SHARPNESS_MIN
    checks.append(
        {
            "id": "sharpness",
            "status": "ok" if sharp_ok else "warn",
            "detail": f"边缘梯度均值 {sharpness:.1f}",
        }
    )
    if not sharp_ok:
        warnings.append("图片可能模糊，建议换一张更清晰的照片")

    ok_count = sum(1 for c in checks if c["status"] == "ok")
    if ok_count == len(checks):
        overall = "ok"
    elif ok_count >= 1 and sharp_ok and b_status == "ok":
        overall = "warn"
    else:
        overall = "poor"

    return {
        "method": "deterministic_image_statistics",
        "photo_kind": photo_kind,
        "overall": overall,
        "checks": checks,
        "warnings": warnings,
        "manual_checks_required": [dict(item) for item in MANUAL_CHECKS],
        "note": (
            "以上为本地图像统计检查（分辨率/构图/亮度/对比度/清晰度）；"
            "单人、全身完整、遮挡、拍摄角度、姿态、宽松衣物与透视畸变"
            "没有本地模型可自动可靠判断，需用户自行确认。"
        ),
    }


__all__ = [
    "CALIBRATION_VERSION",
    "CONSENT_NOTICES",
    "consent_text_sha256",
    "current_consent_version",
    "FIELD_LABELS",
    "FIT_FIELDS",
    "MANUAL_CHECKS",
    "MEASUREMENT_CALIBER",
    "MODEL_VERSION",
    "PHOTO_KINDS",
    "PHOTO_ROLES",
    "SOURCE_MODEL_ESTIMATED",
    "SOURCE_USER_MEASURED",
    "SUPPORTED_RANGE",
    "TargetValidation",
    "WEIGHT_RANGE_KG",
    "assess_photo_quality",
    "is_supported_photo_kind",
    "is_supported_photo_role",
    "validate_targets",
]
