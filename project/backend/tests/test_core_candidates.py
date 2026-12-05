"""W10 Core 测试：Candidates（用户隔离 + 最低字段门槛）。

追溯：``weeks/week09/test-plan.md`` §3.2 的 C-06、C-07（测试路径名与用例行
一致：``tests/test_core_candidates.py::test_user_isolation`` 与
``::test_min_fields_gate``）。期望值全部来自 PRD 原文与 test-plan，不由被测
函数生成，也不复制 C-03 的逐件断言：

- C-06：PRD §4.2 条件 1（``item.user_id`` 必须等于当前用户）+ §4.2 条件 2
  （``confirmed == true``）——两份反例都必须从候选集中消失；
- C-07：PRD §6.1 ``WardrobeItem`` 必填列中用户可提供的 ``name``，缺该字段
  的衣物即使满足 §4.2 五条件也不得进入候选（test-plan §2.1.2 最低字段要求）。

Red 阶段说明：``app.core.candidates`` 尚未实现。导入写在各个测试函数内，
使每条测试分别报告自身缺失的模块，而不是整文件在收集阶段中断——这样
"业务函数未实现（结构性 Red）" 与 "测试写错导入路径（环境性失败）" 在输出
里可区分。本文件不实现业务代码、不使用 skip/xfail、不 mock 被测 Core。
"""

# --- 固定样本（test-plan.md §3.1；纯内存，无真实用户） -------------------


def _item(
    item_id: str,
    *,
    user: str,
    location: str,
    category: str,
    status: str,
    confirmed: bool,
    deleted_at: str | None = None,
    omit_name: bool = False,
) -> dict:
    """按 PRD §6.1 ``WardrobeItem`` 的字段名构造一件衣物。

    默认 ``name`` 取 ``item_id``；``omit_name=True`` 时**不写入** ``name``
    键，用来构造 C-07 的“缺 name”反例；其余样本都带名称，避免 C-06/C-07
    互相混入对方的反例条件。
    """
    item = {
        "item_id": item_id,
        "user_id": user,
        "wardrobe_location_id": location,
        "category": category,
        "status": status,
        "confirmed": confirmed,
        "deleted_at": deleted_at,
    }
    if not omit_name:
        item["name"] = item_id
    return item


def _sample_items() -> list[dict]:
    """返回 §3.1 样本的新副本（字段齐全、无最低字段反例）。"""
    return [
        _item("A-TOP-01", user="U-A", location="wardrobe-main", category="top", status="available", confirmed=True),
        _item("A-BOT-01", user="U-A", location="wardrobe-main", category="bottom", status="available", confirmed=True),
        _item("A-SHOE-01", user="U-A", location="wardrobe-main", category="shoes", status="available", confirmed=True),
        _item("A-OUT-01", user="U-A", location="wardrobe-main", category="outerwear", status="available", confirmed=True),
        _item("A-WASH-01", user="U-A", location="wardrobe-main", category="outerwear", status="needs_wash", confirmed=True),
        _item("A-DRESS-01", user="U-A", location="wardrobe-main", category="dress", status="available", confirmed=True),
        _item("A-OTHER-LOC-01", user="U-A", location="travel-box", category="top", status="available", confirmed=True),
        _item("B-TOP-01", user="U-B", location="wardrobe-main", category="top", status="available", confirmed=True),
        _item("A-UNKNOWN-01", user="U-A", location="wardrobe-main", category="shoes", status="unknown", confirmed=True),
        _item("A-DEL-01", user="U-A", location="wardrobe-main", category="top", status="available", confirmed=True, deleted_at="2026-11-30"),
        _item("A-UNCONF-01", user="U-A", location="wardrobe-main", category="bottom", status="available", confirmed=False),
    ]


def _min_fields_sample_items() -> list[dict]:
    """C-07 专用样本：§3.1 全部样本 + 两件“仅缺最低字段”的衣物。

    这两件**只**违反最低字段要求，其余条件与正常衣物一致（同用户、同地点、
    available、已确认、未删除），所以它们被排除只能由“最低字段门槛”解释，
    不会和用户隔离/确认/删除/地点/状态过滤混淆。
    """
    items = _sample_items()
    items.append(
        _item("A-NONAME-01", user="U-A", location="wardrobe-main", category="top", status="available", confirmed=True, omit_name=True)
    )
    items.append(
        _item("A-NONAME-02", user="U-A", location="wardrobe-main", category="bottom", status="available", confirmed=True, omit_name=True)
    )
    return items


def _item_ids(elements) -> set[str]:
    """把 ``CandidateSets`` 的某一份列表归一成 ``item_id`` 集合。

    与 ``test_core_garments.py`` 同一处理：test-plan（Q-CORE-03）只冻结
    “返回哪些衣物”，未冻结列表元素是衣物字典还是 ID 字符串；两种都接受，
    断言依旧精确到 ID 集合。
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


# --- C-06：用户归属隔离 --------------------------------------------------


def test_user_isolation():
    """C-06：他人衣物与未确认衣物都不进入当前用户的正常候选。

    独立依据（PRD §4.2）：
    - 条件 1 ``item.user_id`` 必须等于当前用户 → ``B-TOP-01``（U-B）排除；
    - 条件 2 ``item.confirmed == true`` → ``A-UNCONF-01`` 排除。
    这两件在其余条件上都合法（同地点 ``wardrobe-main``、``available``、带
    name、未删除），因此它们的缺席不是地点/状态过滤的副作用。

    期望由过滤条件逐条推出：§3.1 样本里同时满足五条件的衣物恰为 5 件
    （A-TOP-01、A-BOT-01、A-SHOE-01、A-OUT-01、A-DRESS-01）。本用例只用
    字段齐全的 §3.1 样本，不含 C-07 的“缺 name”反例，两条用例各证一条规则。
    该精确集合同时给出正向对照，避免 ``normal`` 意外为空时测试假通过。
    """
    from app.core.candidates import split_candidates

    sets = split_candidates(
        _sample_items(), user_id="U-A", location_id="wardrobe-main"
    )
    normal_ids = _item_ids(sets.normal)

    # 反例：跨用户、未确认
    assert "B-TOP-01" not in normal_ids
    assert "A-UNCONF-01" not in normal_ids

    # 精确结果：两名反例缺席，5 件合法衣物在场
    assert normal_ids == {
        "A-TOP-01",
        "A-BOT-01",
        "A-SHOE-01",
        "A-OUT-01",
        "A-DRESS-01",
    }


# --- C-07：最低字段门槛 --------------------------------------------------


def test_min_fields_gate():
    """C-07：满足 §4.2 全部过滤条件但缺必填 ``name`` 的衣物被排除。

    独立依据（PRD §6.1 ``WardrobeItem`` 表）：``name`` 必填 = 是，且是用户
    可填写的字段；test-plan §2.1.2 规定 ``normal`` 仅包含“满足 §4.2 五条件
    **+ 最低字段**”的衣物。故 A-NONAME-01/02（同用户、同地点、available、
    已确认、未删除，仅无 name）必须从 ``normal`` 消失。

    反例隔离：同一批样本里 A-TOP-01 与两件缺名字衣物仅在 name 上有差别，
    所以前者必须在场、后者必须缺席，二者共同证明排除原因是最低字段而非
    其他过滤条件。字段齐全的正常衣物仍应保留，防止“一律排除”假通过。
    """
    from app.core.candidates import split_candidates

    sets = split_candidates(
        _min_fields_sample_items(), user_id="U-A", location_id="wardrobe-main"
    )
    normal_ids = _item_ids(sets.normal)

    assert "A-NONAME-01" not in normal_ids
    assert "A-NONAME-02" not in normal_ids
    # 仅 name 不同的对照件仍在场
    assert "A-TOP-01" in normal_ids

    assert normal_ids == {
        "A-TOP-01",
        "A-BOT-01",
        "A-SHOE-01",
        "A-OUT-01",
        "A-DRESS-01",
    }
