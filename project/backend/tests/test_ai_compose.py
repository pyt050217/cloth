"""T2.5.3：服务端 Look 校验与类型桥接（`app.ai.compose`）。

职责：把 `ParsedOutput` 桥接进 `core.looks.parse_looks()`，由 Core 做业务判定。
本层**不重新实现**任何品类/重复/数量规则，只负责：
- 候选集白名单（整份拒绝，不过滤）；
- 用服务端自己的品类映射补全 `category`（模型只给 ID）；
- 调用 Core；
- 用 Core 计算 `insufficient_note`。

口径依据：
- 越界 ID 整份拒绝：MVD R2。
- 空 looks / 超 3 套 / 品类不全 / 同套重复：一律以 `core.looks` 现有约定为准，
  不在此重新判断（T2.5.3 明确「不新增跨套去重」「不修改 core/looks.py」）。
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from app.ai.compose import (
    CandidateMismatch,
    ComposeResult,
    build_core_candidates,
    compose_looks,
)
from app.ai.parser import OutputFormatError, ParsedLook, ParsedOutput
from app.ai.parser import LookOutputParser
from app.ai.schemas import AiCandidate
from app.core.looks import LookViolation, MAX_LOOKS
from app.core.models import Category

# 一套完整的候选集：分体路线 + 连衣裙路线都可用。
CANDIDATE_CATEGORIES = {
    "top-1": Category.TOP,
    "top-2": Category.TOP,
    "bottom-1": Category.BOTTOM,
    "dress-1": Category.DRESS,
    "shoes-1": Category.SHOES,
    "shoes-2": Category.SHOES,
}


def _ai_candidates(mapping=None) -> tuple[AiCandidate, ...]:
    source = CANDIDATE_CATEGORIES if mapping is None else mapping
    return tuple(
        AiCandidate(garment_id=gid, category=str(category), wash_status="available")
        for gid, category in source.items()
    )


def _parsed(*ids_per_look: tuple[str, ...], reason: str = "理由") -> ParsedOutput:
    return ParsedOutput(
        looks=tuple(
            ParsedLook(garment_ids=ids, reason=reason) for ids in ids_per_look
        )
    )


def _compose(parsed: ParsedOutput, candidates=None) -> ComposeResult:
    return compose_looks(parsed, _ai_candidates(candidates))


# ---- 正常路径 ----


def test_three_looks_pass_through():
    result = _compose(
        _parsed(
            ("top-1", "bottom-1", "shoes-1"),
            ("top-2", "bottom-1", "shoes-2"),
            ("dress-1", "shoes-1"),
        )
    )

    assert len(result.looks) == 3
    assert [i.garment_id for i in result.looks[0].items] == [
        "top-1",
        "bottom-1",
        "shoes-1",
    ]


def test_two_looks_pass_through():
    result = _compose(
        _parsed(
            ("top-1", "bottom-1", "shoes-1"),
            ("dress-1", "shoes-2"),
        )
    )
    assert len(result.looks) == 2


def test_one_look_passes_through():
    assert len(_compose(_parsed(("top-1", "bottom-1", "shoes-1"))).looks) == 1


def test_separates_route_is_valid():
    result = _compose(_parsed(("top-1", "bottom-1", "shoes-1")))
    categories = sorted(str(i.category) for i in result.looks[0].items)
    assert categories == ["bottom", "shoes", "top"]


def test_dress_route_is_valid():
    result = _compose(_parsed(("dress-1", "shoes-1")))
    categories = sorted(str(i.category) for i in result.looks[0].items)
    assert categories == ["dress", "shoes"]


# ---- 空结果语义（T2.5.3-R）----


def test_empty_output_with_insufficient_candidates_is_a_valid_empty_result():
    """候选确实组不出完整穿搭时，空 looks 是**合法结果**，不是错误。

    判据来自 Core：`compute_insufficient_note()` 返回非 None 即表示
    两条路线都不完整。此时把 Core 算出的说明原样返回，调用方可展示
    「候选衣物不足」而不是 502。
    """
    insufficient = {"top-1": Category.TOP, "shoes-1": Category.SHOES}

    result = _compose(_parsed(), candidates=insufficient)

    assert result.looks == ()
    assert result.insufficient_note is not None
    assert "下装" in result.insufficient_note


def test_empty_output_with_an_empty_candidate_set_is_a_valid_empty_result():
    result = compose_looks(_parsed(), _ai_candidates({}))

    assert result.looks == ()
    assert result.insufficient_note is not None
    assert "上衣" in result.insufficient_note


def test_empty_output_with_sufficient_candidates_is_still_rejected():
    """候选够用却返回空数组 = 模型没干活，仍按 `no_looks` 拒绝。"""
    with pytest.raises(LookViolation) as exc:
        _compose(_parsed())

    assert exc.value.reason == "no_looks"


def test_empty_output_with_only_the_dress_route_complete_is_rejected():
    """连衣裙路线完整也算「够用」：返回空数组仍应被拒绝。"""
    only_dress = {"dress-1": Category.DRESS, "shoes-1": Category.SHOES}

    with pytest.raises(LookViolation) as exc:
        _compose(_parsed(), candidates=only_dress)

    assert exc.value.reason == "no_looks"


def test_empty_result_note_comes_from_core_not_from_us():
    """空结果的说明必须与 Core 对同一候选集的判定逐字相同。"""
    from app.core.looks import compute_insufficient_note

    partial = {"top-1": Category.TOP}

    result = _compose(_parsed(), candidates=partial)

    assert result.insufficient_note == compute_insufficient_note(
        build_core_candidates(_ai_candidates(partial))
    )


def test_empty_result_never_returns_a_model_supplied_note():
    content = '{"looks": [], "insufficient_note": "模型瞎编"}'
    parsed = LookOutputParser().parse(content)

    result = compose_looks(parsed, _ai_candidates({"top-1": Category.TOP}))

    assert result.insufficient_note != "模型瞎编"


def test_empty_looks_still_go_through_the_whitelist():
    """空 looks 时没有 ID 可越界，但候选映射自身不一致仍要拒绝。"""
    conflicting = (
        AiCandidate(garment_id="x", category="top", wash_status="available"),
        AiCandidate(garment_id="x", category="bottom", wash_status="available"),
    )

    with pytest.raises(CandidateMismatch):
        compose_looks(_parsed(), conflicting)


# ---- 候选集白名单 ----


def test_a_single_unknown_id_rejects_the_whole_result():
    with pytest.raises(CandidateMismatch) as exc:
        _compose(_parsed(("top-1", "bottom-1", "ghost")))

    assert "ghost" in str(exc.value)


def test_an_unknown_id_in_any_look_rejects_every_look():
    """整份拒绝：不得过滤非法 ID 后继续返回其他 Look（MVD R2）。"""
    with pytest.raises(CandidateMismatch) as exc:
        _compose(
            _parsed(
                ("top-1", "bottom-1", "shoes-1"),
                ("top-2", "ghost", "shoes-2"),
            )
        )

    assert "ghost" in str(exc.value)


def test_no_partial_result_is_returned_on_rejection():
    """拒绝时调用方拿不到任何套；异常而不是空列表。"""
    with pytest.raises(CandidateMismatch):
        _compose(_parsed(("ghost",)))
    # 若实现改成「返回空元组」，上一行会因未抛错而失败。


def test_rejection_happens_before_any_look_is_built():
    """越界检查必须先于 Core 校验，避免 Core 先报别的错掩盖越界。"""
    # 这一套同时「品类不全」且「含越界 ID」，应当报越界。
    with pytest.raises(CandidateMismatch):
        _compose(_parsed(("top-1", "ghost")))


def test_empty_candidate_set_rejects_any_id():
    with pytest.raises(CandidateMismatch):
        _compose(_parsed(("top-1", "bottom-1", "shoes-1")), candidates={})


# ---- 品类结构 ----


def test_incomplete_look_is_rejected_by_core():
    # D23：上衣+下装已合法；只有上衣才是不完整结构。
    with pytest.raises(LookViolation) as exc:
        _compose(_parsed(("top-1",)))

    assert exc.value.reason == "incomplete_look"


def test_dress_with_extra_top_is_rejected_by_core():
    with pytest.raises(LookViolation) as exc:
        _compose(_parsed(("dress-1", "shoes-1", "top-1")))

    assert exc.value.reason == "invalid_structure"


def test_duplicate_garment_within_one_look_is_rejected_by_core():
    with pytest.raises(LookViolation) as exc:
        _compose(_parsed(("top-1", "top-1", "shoes-1")))

    assert exc.value.reason == "duplicate_garment"


def test_more_than_three_looks_is_rejected_by_core():
    with pytest.raises(LookViolation) as exc:
        _compose(
            _parsed(
                ("top-1", "bottom-1", "shoes-1"),
                ("top-2", "bottom-1", "shoes-2"),
                ("dress-1", "shoes-1"),
                ("top-1", "bottom-1", "shoes-2"),
            )
        )

    assert exc.value.reason == "too_many_looks"
    assert MAX_LOOKS == 3


def test_reusing_a_garment_across_looks_is_allowed():
    """产品决策（T2.5.3-R）：不同 Look 之间允许复用同一件衣物。

    三套是供用户选择的替代方案，同一条牛仔裤出现在两套里是合理的。
    """
    result = _compose(
        _parsed(
            ("top-1", "bottom-1", "shoes-1"),
            ("top-1", "bottom-1", "shoes-2"),
        )
    )

    assert len(result.looks) == 2
    assert result.looks[0].items[0].garment_id == "top-1"
    assert result.looks[1].items[0].garment_id == "top-1"


def test_identical_looks_cannot_be_used_to_pad_the_count():
    """产品决策：不允许用完全相同的 Look 凑数。

    三套是替代方案，两套一模一样等于只给了一套。Core 不做跨套去重，
    所以这条只能在 compose 层实现（不改 core/looks.py）。
    """
    with pytest.raises(CandidateMismatch) as exc:
        _compose(
            _parsed(
                ("top-1", "bottom-1", "shoes-1"),
                ("top-1", "bottom-1", "shoes-1"),
            )
        )

    assert "重复" in str(exc.value) or "相同" in str(exc.value)


def test_identical_look_detection_ignores_item_order():
    """同一组衣物的顺序不同仍是同一套，不能借此规避。"""
    with pytest.raises(CandidateMismatch):
        _compose(
            _parsed(
                ("top-1", "bottom-1", "shoes-1"),
                ("shoes-1", "top-1", "bottom-1"),
            )
        )


def test_identical_garment_sets_with_different_reasons_are_still_duplicates():
    """只换理由不换衣物，仍是同一套。"""
    parsed = ParsedOutput(
        looks=(
            ParsedLook(garment_ids=("top-1", "bottom-1", "shoes-1"), reason="甲"),
            ParsedLook(garment_ids=("top-1", "bottom-1", "shoes-1"), reason="乙"),
        )
    )
    with pytest.raises(CandidateMismatch):
        compose_looks(parsed, _ai_candidates())


def test_distinct_looks_are_not_flagged_as_duplicates():
    result = _compose(
        _parsed(
            ("top-1", "bottom-1", "shoes-1"),
            ("top-2", "bottom-1", "shoes-2"),
            ("dress-1", "shoes-1"),
        )
    )
    assert len(result.looks) == 3


# ---- insufficient_note ----


def test_insufficient_note_is_computed_from_the_candidate_set():
    """缺项说明必须来自 Core 的 `compute_insufficient_note`。

    结构性事实：只要有一套 Look 通过 Core 校验，就说明某条路线品类齐全，
    Core 的 note 必然是 `None`。因此这里验证「结果里的 note 恒等于 Core
    独立算出的值」，而不是臆造一个 note 非空的成功场景。
    """
    from app.core.looks import compute_insufficient_note

    partial = {"top-1": Category.TOP, "shoes-1": Category.SHOES}
    # 该组合缺下装，这一套会被 Core 拒绝：
    with pytest.raises(LookViolation):
        compose_looks(
            ParsedOutput(
                looks=(ParsedLook(garment_ids=("top-1", "shoes-1"), reason="x"),)
            ),
            _ai_candidates(partial),
        )
    # 而 Core 对这份候选集确实会给出非空 note —— 说明缺口判断在 Core 里。
    assert compute_insufficient_note(build_core_candidates(_ai_candidates(partial)))


def test_note_matches_core_when_a_valid_look_exists():
    from app.core.looks import compute_insufficient_note

    mapping = build_core_candidates(_ai_candidates())
    result = _compose(_parsed(("top-1", "bottom-1", "shoes-1")))

    assert result.insufficient_note == compute_insufficient_note(mapping)


def test_insufficient_note_is_none_when_a_route_is_complete():
    result = _compose(_parsed(("top-1", "bottom-1", "shoes-1")))

    assert result.insufficient_note is None


def test_note_from_the_model_is_ignored():
    """R3：缺项说明只认服务端计算，模型擅自给的字段不进入结果。"""
    content = (
        '{"looks": [{"garment_ids": ["top-1", "bottom-1", "shoes-1"],'
        ' "reason": "x"}],'
        ' "insufficient_note": "模型自己编的说明"}'
    )
    parsed = LookOutputParser().parse(content)

    result = compose_looks(parsed, _ai_candidates())

    assert result.insufficient_note is None
    assert "模型自己编的说明" not in repr(result)


# ---- reason ----


def test_reason_is_carried_into_the_business_model():
    result = _compose(_parsed(("top-1", "bottom-1", "shoes-1"), reason="天气偏凉"))

    assert result.looks[0].reason == "天气偏凉"


def test_each_look_keeps_its_own_reason():
    parsed = ParsedOutput(
        looks=(
            ParsedLook(garment_ids=("top-1", "bottom-1", "shoes-1"), reason="甲"),
            ParsedLook(garment_ids=("dress-1", "shoes-2"), reason="乙"),
        )
    )
    result = compose_looks(parsed, _ai_candidates())

    assert [look.reason for look in result.looks] == ["甲", "乙"]


# ---- 候选映射 ----


def test_build_core_candidates_maps_ids_to_categories():
    mapping = build_core_candidates(_ai_candidates())

    assert mapping["top-1"] is Category.TOP
    assert mapping["dress-1"] is Category.DRESS
    assert len(mapping) == len(CANDIDATE_CATEGORIES)


def test_build_core_candidates_rejects_conflicting_duplicates():
    """同一 ID 在候选集里出现两次且品类不同 → 数据不一致，fail closed。"""
    conflicting = (
        AiCandidate(garment_id="x", category="top", wash_status="available"),
        AiCandidate(garment_id="x", category="bottom", wash_status="available"),
    )

    with pytest.raises(CandidateMismatch):
        build_core_candidates(conflicting)


def test_build_core_candidates_tolerates_identical_duplicates():
    same = (
        AiCandidate(garment_id="x", category="top", wash_status="available"),
        AiCandidate(garment_id="x", category="top", wash_status="available"),
    )

    assert build_core_candidates(same) == {"x": Category.TOP}


def test_build_core_candidates_rejects_an_unknown_category():
    bad = (AiCandidate(garment_id="x", category="hat", wash_status="available"),)

    with pytest.raises(ValueError):
        build_core_candidates(bad)


def test_compose_uses_the_server_category_not_the_model():
    """模型只给 ID；品类一律取自服务端候选映射。"""
    parsed = ParsedOutput(looks=(ParsedLook(garment_ids=("dress-1", "shoes-1"), reason="x"),))
    result = compose_looks(parsed, _ai_candidates())

    assert {str(i.category) for i in result.looks[0].items} == {"dress", "shoes"}


# ---- 异常分层 ----


def test_candidate_mismatch_is_a_distinct_exception():
    assert issubclass(CandidateMismatch, ValueError)
    assert not issubclass(CandidateMismatch, LookViolation)


def test_format_errors_are_not_converted_to_empty_results():
    with pytest.raises(OutputFormatError):
        LookOutputParser().parse("not json")


def test_look_violation_keeps_the_core_reason_for_api_mapping():
    with pytest.raises(LookViolation) as exc:
        _compose(_parsed(("top-1",)))

    assert exc.value.reason == "incomplete_look"
    assert exc.value.look_index == 0


# ---- 分层 ----


def test_compose_does_not_import_fastapi_db_or_network():
    source = pathlib.Path("src/app/ai/compose.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    forbidden = ("fastapi", "starlette", "psycopg", "app.db", "app.api", "urllib", "http")
    for module in imported:
        assert not module.startswith(forbidden), f"compose 不应依赖 {module}"


def test_compose_reuses_core_rules_instead_of_reimplementing_them():
    """品类/数量/重复判断必须来自 core.looks，而不是在这里再写一遍。"""
    source = pathlib.Path("src/app/ai/compose.py").read_text(encoding="utf-8")

    assert "parse_looks" in source
    assert "compute_insufficient_note" in source
    # 不应出现自己写的品类组合判断
    for leaked in ("Category.TOP", "Category.BOTTOM", "MAX_LOOKS =", "duplicate_garment"):
        assert leaked not in source, f"compose 不应自行实现 {leaked}"


def test_compose_has_no_network_or_database_calls():
    source = pathlib.Path("src/app/ai/compose.py").read_text(encoding="utf-8")
    for forbidden in ("urllib", "socket", "psycopg", "connect(", "requests"):
        assert forbidden not in source
