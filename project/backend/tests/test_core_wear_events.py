"""W10 Core 测试：WearEvents（时区归属、确认/撤销决策、计数）。

追溯：``weeks/week09/test-plan.md`` §3.2 与 §2.1.6：

- C-13 ``test_local_date_by_city_timezone``
- C-14 ``test_confirm_sets_needs_wash_and_dedup``
- C-15 ``test_repeat_confirm_idempotent``
- C-16 ``test_daily_cap_rejects_fourth``
- C-17 ``test_revoke_releases_slot``
- C-18 ``test_revoke_restores_when_version_unchanged``
- C-19 ``test_revoke_keeps_user_modified_state``
- C-20 ``test_repeat_revoke_idempotent``
- C-21 ``test_count_dedup_within_and_across``

期望值来自 PRD §6.1–§6.4、D1/D2 与 test-plan 的“精确期望”列，不由被测函数
生成。数据结构按 §2.1.6 定义（纯字典/dataclass）：

- ``WearEvent``: ``event_id, user_id, local_date, timezone, activity_text,
  status, idempotency_key, items[]``
- ``WearEventItem``: ``item_id, wash_status_before, state_version_before,
  state_version_after``
- ``GarmentState``: ``item_id, status, state_version``

**接口灵活度说明：** Q-CORE-09 已按 F-6 关闭，剩余细项（``ConfirmDecision`` /
``RevokeDecision`` 的字段名与 ``outcome`` 字面量、``draft`` 撤销的返回结构）
转登记为 Q-CORE-10。本文件的辅助函数接受“衣物字典列表”或“item_id → 状态”
的映射两种形态，但**断言值本身是精确的**，不放松业务预期。状态转换一律断言
``decision.outcome``，不写 ``pytest.raises``（AGENTS.md Week09 / §2.1.6）。

**明确不测（W11 DB 集成）：** 并发（EVT-04）、事务回滚（EVT-14）、
``(event_id,item_id)`` 唯一约束、锁（test-plan §2.1.6 末段）。不得用 mock
数据库伪装成 Core 单测。

**C-22 已按 F-4 移出 W10 Core**（EVT-08 直接编辑禁止仍有效，测试责任转
W11 Service / W13 API），本文件不包含该用例。

Red 阶段说明：``app.core.wear_events`` 尚未实现。导入写在各测试函数内，
失败应落在 ``ModuleNotFoundError``（结构性 Red）。
"""

from datetime import date, datetime, timezone

import pytest

# --- 固定样本（PRD §6；test-plan §3.1） ----------------------------------


def _event(
    event_id: str,
    *,
    status: str = "draft",
    item_ids: tuple[str, ...] = ("A-TOP-01",),
    wash_status_before: str = "available",
    state_version_before: int = 5,
    state_version_after: int = 6,
    local_date: date = date(2026, 12, 3),
) -> dict:
    """构造一条 ``WearEvent``（§2.1.6 字段）。

    ``items`` 中每件衣物持有所需快照；``item_ids`` 允许重复，用于验证
    Event 内去重（PRD §6.2“同一 Event 内同一衣物只计数一次”）。
    """
    return {
        "event_id": event_id,
        "user_id": "U-A",
        "local_date": local_date,
        "timezone": "Asia/Tokyo",
        "activity_text": "上班",
        "status": status,
        "idempotency_key": f"{event_id}:confirm",
        "items": [
            {
                "item_id": item_id,
                "wash_status_before": wash_status_before,
                "state_version_before": state_version_before,
                "state_version_after": state_version_after,
            }
            for item_id in item_ids
        ],
    }


def _garment_state(item_id: str, status: str, state_version: int) -> dict:
    """构造一件 ``GarmentState``（§2.1.6）。"""
    return {"item_id": item_id, "status": status, "state_version": state_version}


def _garment_states(*states: dict) -> dict:
    """把若干 ``GarmentState`` 组装成 ``item_id → GarmentState`` 映射。"""
    return {state["item_id"]: state for state in states}


def _as_mapping(value) -> dict:
    """把单个 ``GarmentState``/快照归一成字典（dict 或 dataclass 均可）。"""
    if isinstance(value, dict):
        return value
    return {field: getattr(value, field) for field in (
        "item_id",
        "status",
        "state_version",
        "wash_status_before",
        "state_version_before",
        "state_version_after",
    ) if hasattr(value, field)}


def _by_item(collection) -> dict:
    """把决策结果中的衣物集合归一成 ``item_id → 字段字典``。

    接受 ``{item_id: state}`` 映射或元素列表；元素可为 dict 或对象。
    只归一“容器形态”，不改变任何被断言的值。
    """
    if collection is None:
        return {}
    if isinstance(collection, dict):
        if "item_id" in collection:
            single = _as_mapping(collection)
            return {single["item_id"]: single}
        return {item_id: _as_mapping(state) for item_id, state in collection.items()}

    result = {}
    for element in collection:
        mapping = _as_mapping(element)
        result[mapping["item_id"]] = mapping
    return result


# --- C-13：按城市时区换算本地日期 ----------------------------------------


def test_local_date_by_city_timezone():
    """C-13：UTC 23:30 在 ``Asia/Tokyo`` 已是次日 ``2026-12-04``。

    独立依据（D1 + PRD §16.4“计划日期按用户选择城市的当地日历日期解释”）：
    Tokyo 为 UTC+9，``2026-12-03 23:30Z`` 对应本地 ``2026-12-04 08:30``。
    手算得出，未调用被测函数。

    未知 IANA 名分支本轮未断言：§2.1.6 允许抛配置错误异常，但未冻结异常
    类型，而 §5.3 禁止 ``pytest.raises(Exception)`` 兜底。见交付说明。
    """
    from app.core.wear_events import effective_local_date

    occurred_at = datetime(2026, 12, 3, 23, 30, tzinfo=timezone.utc)
    result = effective_local_date(occurred_at, "Asia/Tokyo")

    assert result == date(2026, 12, 4)


# --- C-14：确认 → needs_wash、快照、去重计数 -----------------------------


def test_confirm_sets_needs_wash_and_dedup():
    """C-14：确认草稿后衣物置 ``needs_wash``、记录前后版本、只计一次。

    独立依据（PRD §6.1/§6.2/§6.4 + EVT-02/06）：``confirmed`` 计入次数并把
    衣物设为 ``needs_wash``；确认时记录确认前 ``wash_status``/``state_version``；
    同一 Event 内同一衣物只计一次。E1 的 items 故意重复 ``A-TOP-01``，故
    ``count_delta`` 为 1 而非 2，快照 after 版本为 6（v5 的一次写入）。
    """
    from app.core.wear_events import plan_confirm

    event = _event("E1", item_ids=("A-TOP-01", "A-TOP-01"))
    states = _garment_states(_garment_state("A-TOP-01", "available", 5))

    decision = plan_confirm(event, same_date_events=[], garment_states=states)

    assert decision.outcome == "confirmed"
    assert decision.event_status_after == "confirmed"

    updates = _by_item(decision.garment_updates)
    assert set(updates) == {"A-TOP-01"}
    assert updates["A-TOP-01"]["status"] == "needs_wash"
    assert updates["A-TOP-01"]["state_version"] == 6

    snapshots = _by_item(decision.item_snapshots)
    assert set(snapshots) == {"A-TOP-01"}
    assert snapshots["A-TOP-01"]["wash_status_before"] == "available"
    assert snapshots["A-TOP-01"]["state_version_before"] == 5
    assert snapshots["A-TOP-01"]["state_version_after"] == 6

    assert decision.count_delta == 1  # 去重后只计一次


# --- C-15：重复确认幂等 --------------------------------------------------


def test_repeat_confirm_idempotent():
    """C-15：已 confirmed 的同一 event_id 再确认 → ``already_confirmed``。

    独立依据（PRD §6.3“同一 ``event_id`` 已 confirmed 时再次确认，返回原
    结果，不重复增加次数”）。``count_delta`` 必须为空，且不得产生新的衣物
    状态写入。
    """
    from app.core.wear_events import plan_confirm

    event = _event("E1", status="confirmed", item_ids=("A-TOP-01",))
    states = _garment_states(_garment_state("A-TOP-01", "needs_wash", 6))

    decision = plan_confirm(
        event, same_date_events=[event], garment_states=states
    )

    assert decision.outcome == "already_confirmed"
    assert not decision.count_delta
    assert not decision.garment_updates


# --- C-16：每日第 4 条被拒绝（同日上限） ---------------------------------


@pytest.mark.parametrize(
    ("same_date_events", "event", "garment_states", "expected_outcome"),
    [
        pytest.param(
            [_event(f"E{i}", status="confirmed") for i in (1, 2, 3)],
            _event("E4", item_ids=("A-TOP-01",)),
            _garment_states(_garment_state("A-TOP-01", "available", 5)),
            "rejected_daily_limit",
            id="same-day-three-confirmed",
        ),
        pytest.param(
            [
                _event("E1", status="confirmed"),
                _event("E2", status="confirmed"),
                _event("E3", status="draft"),
            ],
            _event("E4", item_ids=("A-TOP-01",)),
            _garment_states(_garment_state("A-TOP-01", "available", 5)),
            "confirmed",
            id="mixed-draft",
        ),
        pytest.param(
            [
                _event("E1", status="confirmed"),
                _event("E2", status="confirmed"),
                _event("E3", status="revoked"),
            ],
            _event("E4", item_ids=("A-TOP-01",)),
            _garment_states(_garment_state("A-TOP-01", "available", 5)),
            "confirmed",
            id="mixed-revoked",
        ),
    ],
)
def test_daily_cap_rejects_fourth(
    same_date_events, event, garment_states, expected_outcome
):
    """C-16：同日第 4 条被拒绝；非 confirmed 的 Event 不占名额。

    独立依据（PRD §6.2 + D2）：上限是“每位用户**每个本地日期**最多 3 条
    **有效（``confirmed``）**Event”。由此逐条推出：

    - ``same-day-three-confirmed``：``same_date_events`` 中 3 条 confirmed 与
      E4 同为 2026-12-03 → 已达上限，E4 必须 ``rejected_daily_limit`` 且不
      产生任何衣物写入（否则等于部分执行）。
    - ``mixed-draft`` / ``mixed-revoked``：同日 3 条中只有 2 条 confirmed，
      第 3 条分别是 ``draft`` / ``revoked``。§6.2 只把 ``confirmed`` 计为有效
      Event（§6.3 撤销后该 Event 不再是有效计数），故当日有效数为 2，
      未达 3 → E4 必须 ``confirmed`` 且 A-TOP-01 被置为 ``needs_wash``。
      若实现把 ``draft``/``revoked`` 也算进上限，就会误判为
      ``rejected_daily_limit``，被这两条实例检出。

    **R-2 已裁决删除 ``other-day-three-confirmed``**：``same_date_events`` 由
    调用方按同日预筛提供，不要求 ``plan_confirm`` 再次按 ``local_date`` 分桶，
    故不再构造跨日实例。非 confirmed 状态仍留在同一列表中，用于验证“只按
    有效状态计数”这一已冻结规则。
    """
    from app.core.wear_events import plan_confirm

    decision = plan_confirm(
        event, same_date_events=same_date_events, garment_states=garment_states
    )

    assert decision.outcome == expected_outcome

    if expected_outcome == "rejected_daily_limit":
        assert not decision.garment_updates
    else:
        updates = _by_item(decision.garment_updates)
        assert updates["A-TOP-01"]["status"] == "needs_wash"


# --- C-17：撤销释放名额 --------------------------------------------------


def test_revoke_releases_slot():
    """C-17：同日 3 条撤销 1 条后，第 4 条可确认。

    独立依据（PRD §6.2“撤销 Event 释放一个名额” + EVT-05 + D2）。撤销决策
    必须先返回 ``revoked``；随后在只剩 2 条 confirmed 的当日，E4 可确认。
    """
    from app.core.wear_events import plan_confirm, plan_revoke

    e1 = _event("E1", status="confirmed", item_ids=("A-TOP-01",))
    revoke_states = _garment_states(_garment_state("A-TOP-01", "needs_wash", 6))
    revoked = plan_revoke(e1, garment_states=revoke_states)
    assert revoked.outcome == "revoked"

    e4 = _event("E4", item_ids=("A-BOT-01",))
    remaining = [_event(f"E{i}", status="confirmed") for i in (2, 3)]
    confirm_states = _garment_states(_garment_state("A-BOT-01", "available", 1))

    decision = plan_confirm(
        e4, same_date_events=remaining, garment_states=confirm_states
    )

    assert decision.outcome == "confirmed"


# --- C-18：版本未变 → 恢复确认前状态 -------------------------------------


def test_revoke_restores_when_version_unchanged():
    """C-18：衣物仍是本 Event 写入的 ``needs_wash``/v6 → 撤销恢复 available。

    独立依据（PRD §6.4）：撤销时仅当当前 ``state_version`` 等于 Event 记录
    的 after 版本（6）且状态仍为系统设置的 ``needs_wash``，恢复确认前状态
    （``available``）。恢复成功时不得有提示项（``restore_warnings`` 为空）。
    """
    from app.core.wear_events import plan_revoke

    event = _event(
        "E1",
        status="confirmed",
        item_ids=("A-TOP-01",),
        wash_status_before="available",
        state_version_before=5,
        state_version_after=6,
    )
    states = _garment_states(_garment_state("A-TOP-01", "needs_wash", 6))

    decision = plan_revoke(event, garment_states=states)

    assert decision.outcome == "revoked"
    updates = _by_item(decision.garment_updates)
    assert "A-TOP-01" in updates, "版本未变时应恢复该衣物"
    assert updates["A-TOP-01"]["status"] == "available"
    assert not decision.restore_warnings


# --- C-19：用户改过版本 → 保留用户状态并提示 -----------------------------


def test_revoke_keeps_user_modified_state():
    """C-19：衣物已被用户改到 v7 → 撤销不覆盖用户状态，并产生提示。

    独立依据（PRD §6.4“若用户后来手动修改过状态，则保留用户修改并提示
    核对。撤销不得覆盖用户后续操作”）。因此 A-TOP-01 必须出现在
    ``restore_warnings``，且不得被写回 ``available``（无覆盖写入）。
    """
    from app.core.wear_events import plan_revoke

    event = _event(
        "E1",
        status="confirmed",
        item_ids=("A-TOP-01",),
        wash_status_before="available",
        state_version_before=5,
        state_version_after=6,
    )
    states = _garment_states(_garment_state("A-TOP-01", "washing", 7))  # 用户后来改过

    decision = plan_revoke(event, garment_states=states)

    assert decision.outcome == "revoked"
    assert "A-TOP-01" in set(decision.restore_warnings)

    # 不得覆盖用户后来的状态：要么不写这一件，要么写入的仍是用户当前状态
    updates = _by_item(decision.garment_updates)
    if "A-TOP-01" in updates:
        assert updates["A-TOP-01"]["status"] == "washing"


# --- C-20：重复撤销幂等 --------------------------------------------------


def test_repeat_revoke_idempotent():
    """C-20：已 revoked 再撤销 → ``already_revoked``，不重复扣减。

    独立依据（PRD §6.3“同一 ``event_id`` 已 revoked 时再次撤销，返回原
    结果，不重复扣减” + EVT-11）。
    """
    from app.core.wear_events import plan_revoke

    event = _event("E1", status="revoked", item_ids=("A-TOP-01",))
    states = _garment_states(_garment_state("A-TOP-01", "washing", 7))

    decision = plan_revoke(event, garment_states=states)

    assert decision.outcome == "already_revoked"
    assert not decision.count_delta
    assert not decision.garment_updates


# --- C-21：Event 内去重、跨 Event 累加 ------------------------------------


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        pytest.param("single", 1, id="single-event-dedup"),
        pytest.param("two-events", 2, id="two-events-accumulate"),
    ],
)
def test_count_dedup_within_and_across(events, expected):
    """C-21：同 Event 内重复的 A-TOP-01 只计一次，两个 Event 分别计数。

    独立依据（PRD §6.2“同一 Event 内同一衣物只计数一次；同一衣物出现在
    同一天不同的有效 Event 中，每条 Event 分别计数” + EVT-06/07）。
    E1 的 items 为 ``[A-TOP-01, A-TOP-01]``，E2 为 ``[A-TOP-01]``：
    只传 E1 → 1；传 E1+E2 → 2。期望由计数语义手算。
    """
    from app.core.wear_events import count_wear_events

    e1 = _event("E1", status="confirmed", item_ids=("A-TOP-01", "A-TOP-01"))
    e2 = _event("E2", status="confirmed", item_ids=("A-TOP-01",))

    if events == "single":
        result = count_wear_events([e1], item_id="A-TOP-01")
    else:
        result = count_wear_events([e1, e2], item_id="A-TOP-01")

    assert result == expected
