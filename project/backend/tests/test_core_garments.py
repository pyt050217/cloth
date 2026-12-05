"""W10 Core 测试：Garments（衣物最低字段 + 候选资格）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-01～C-05（测试路径名与
用例行一致）。期望值全部来自测试计划与 PRD 原文，不由被测函数生成：

- C-01/C-02：PRD §6.1 ``WardrobeItem`` 必填列逐项（§3.4-①）+ D4（不含 photo）；
- C-03～C-05：PRD §4.2 五条件 + §4.1 待洗单列，样本为 §3.1 固定夹具。

文件放置：测试计划只给 C-01/C-02 的完整路径 ``tests/test_core_garments.py``，
C-04/C-05 只给函数名 ``test_location_filter`` / ``test_needs_wash_separated``。
两者按 §5.4 属 `core/garments.py` 与 `core/candidates.py`，而本批 5 条同属
"Garments 一批"，故合并放入 §3.2 已点名的本文件，不新建未获授权的文件。

Red 阶段说明：``app.core.garments`` 与 ``app.core.candidates`` 尚未实现。
本文件不实现业务代码、不使用 skip/xfail。导入写在各个测试函数内，使每条
测试分别报告自己缺失的模块/符号，而不是整个文件在收集阶段中断——这样
"业务函数未实现" 与 "测试写错导入路径" 在输出里可区分。
"""

# --- 固定样本（test-plan.md §3.1；纯内存，无真实用户） -------------------


def _sample_items() -> list[dict]:
    """返回 §3.1 样本的新副本；字段名取自 PRD §6.1 ``WardrobeItem``（PRD.md:233–249）。

    只填本批用例用到的列。``deleted_at`` 为软删除时间，未删除为 ``None``。
    """

    def item(
        item_id: str,
        *,
        user: str,
        location: str,
        category: str,
        status: str,
        confirmed: bool,
        deleted_at: str | None = None,
    ) -> dict:
        return {
            "item_id": item_id,
            "user_id": user,
            "wardrobe_location_id": location,
            "name": item_id,
            "category": category,
            "status": status,
            "confirmed": confirmed,
            "deleted_at": deleted_at,
        }

    return [
        item("A-TOP-01", user="U-A", location="wardrobe-main", category="top", status="available", confirmed=True),
        item("A-BOT-01", user="U-A", location="wardrobe-main", category="bottom", status="available", confirmed=True),
        item("A-SHOE-01", user="U-A", location="wardrobe-main", category="shoes", status="available", confirmed=True),
        item("A-OUT-01", user="U-A", location="wardrobe-main", category="outerwear", status="available", confirmed=True),
        item("A-WASH-01", user="U-A", location="wardrobe-main", category="outerwear", status="needs_wash", confirmed=True),
        item("A-DRESS-01", user="U-A", location="wardrobe-main", category="dress", status="available", confirmed=True),
        item("A-OTHER-LOC-01", user="U-A", location="travel-box", category="top", status="available", confirmed=True),
        item("B-TOP-01", user="U-B", location="wardrobe-main", category="top", status="available", confirmed=True),
        item("A-UNKNOWN-01", user="U-A", location="wardrobe-main", category="shoes", status="unknown", confirmed=True),
        item("A-DEL-01", user="U-A", location="wardrobe-main", category="top", status="available", confirmed=True, deleted_at="2026-11-30"),
        item("A-UNCONF-01", user="U-A", location="wardrobe-main", category="bottom", status="available", confirmed=False),
    ]


def _item_ids(elements) -> set[str]:
    """把 ``CandidateSets`` 的某一份列表归一成 ``item_id`` 集合。

    test-plan.md 的 Q-CORE-03 只冻结"返回哪些衣物"，未冻结列表元素是衣物
    字典还是 ID 字符串；这里两种都接受，断言依旧精确到 ID 集合。
    """
    ids: set[str] = set()
    for element in elements:
        if isinstance(element, str):
            ids.add(element)
        elif isinstance(element, dict):
            ids.add(element["item_id"])
        else:
            ids.add(element.item_id)
    return ids


# --- C-01：缺必填字段 → 业务拒绝（不是异常） ------------------------------


def test_missing_required_fields():
    """C-01：缺 category / wardrobe_location_id 时 ``ok=False`` 且 missing 精确。

    依据 PRD §6.1 ``WardrobeItem`` 必填列逐项 + §3.4-① + D4（photo 不在必填集）。
    到达断言即证明未抛异常——业务拒绝必须用 Validation Result 表达。
    """
    from app.core.garments import validate_garment

    result = validate_garment(
        {"name": "白衬衫", "status": "available", "confirmed": True}
    )

    assert result.ok is False
    assert result.missing == {"category", "wardrobe_location_id"}
    assert "photo" not in result.missing


# --- C-02：必填齐全但可选字段缺失 → 通过并标记待补 ------------------------


def test_optional_fields_marked():
    """C-02：必填齐全、缺 color/style_tags/warmth_level 时 ``ok=True`` 并给出待补集。

    依据 PRD §6.1 ``WardrobeItem`` 可空列 + §4.4。补充字段恰为这三项；``deleted_at`` 是系统
    字段，不纳入（test-plan.md §2.1.1）。
    """
    from app.core.garments import validate_garment

    result = validate_garment(
        {
            "name": "白衬衫",
            "category": "top",
            "wardrobe_location_id": "wardrobe-main",
            "status": "available",
            "confirmed": True,
        }
    )

    assert result.ok is True
    assert result.supplement_flags == {"color", "style_tags", "warmth_level"}


# --- C-03：候选资格逐条件 ------------------------------------------------


def test_eligibility_each_condition():
    """C-03：§3.1 样本逐件判定，只有五件 available 衣物合格。

    依据 PRD §4.2 五条件。每件 False 的样本各自违反一条条件，注释标出编号。
    """
    from app.core.garments import is_candidate_eligible

    expected = {
        "A-TOP-01": True,
        "A-BOT-01": True,
        "A-SHOE-01": True,
        "A-OUT-01": True,
        "A-DRESS-01": True,
        "A-WASH-01": False,       # §4.2-4 状态非 available（needs_wash）
        "A-OTHER-LOC-01": False,  # §4.2-3 地点不是本次选择的地点
        "B-TOP-01": False,        # §4.2-1 不属于当前用户
        "A-UNKNOWN-01": False,    # §4.2-4 状态 unknown
        "A-DEL-01": False,        # §4.2-5 已软删除
        "A-UNCONF-01": False,     # §4.2-2 未经用户确认
    }

    items = _sample_items()
    assert {it["item_id"] for it in items} == set(expected), "样本与计划 §3.1 不一致"

    for item in items:
        item_id = item["item_id"]
        eligible = is_candidate_eligible(
            item, user_id="U-A", location_id="wardrobe-main"
        )
        assert eligible is expected[item_id], (
            f"{item_id}: 期望 {expected[item_id]}，实际 {eligible}"
        )


# --- C-04：地点过滤 ------------------------------------------------------


def test_location_filter():
    """C-04：``normal`` 不含其他地点的衣物 A-OTHER-LOC-01。

    依据 PRD §4.2 条件 3。另加正向对照（同地点 A-TOP-01 必须在场），避免
    ``normal`` 意外为空时测试假通过。
    """
    from app.core.candidates import split_candidates

    sets = split_candidates(
        _sample_items(), user_id="U-A", location_id="wardrobe-main"
    )
    normal_ids = _item_ids(sets.normal)

    assert "A-OTHER-LOC-01" not in normal_ids
    assert "A-TOP-01" in normal_ids


# --- C-05：待洗单列 ------------------------------------------------------


def test_needs_wash_separated():
    """C-05：待洗衣物只进 ``needs_wash``，绝不混入正常候选，两份不相交。

    依据 PRD §4.1"needs_wash 必须单独进入特殊备选集"。
    """
    from app.core.candidates import split_candidates

    sets = split_candidates(
        _sample_items(), user_id="U-A", location_id="wardrobe-main"
    )
    normal_ids = _item_ids(sets.normal)
    needs_wash_ids = _item_ids(sets.needs_wash)

    assert "A-WASH-01" not in normal_ids
    assert needs_wash_ids == {"A-WASH-01"}
    assert normal_ids & needs_wash_ids == set()
