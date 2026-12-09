"""T1.5 撤销决策（MVD R4、§6.3.1、§6.3.2）。

强制四场景：①单事件撤销回到原状态；②多事件撤销—撤第一个不恢复、
撤最后一个回到原状态（不得停在待洗）；③用户手动改状态后撤销不覆盖；
④重复撤销幂等。
"""

from datetime import date

import pytest

from app.core.models import WashStatus, WearEvent, WearEventItem
from app.core.wear import revoke_event

TODAY = date(2026, 12, 10)
AVAILABLE = WashStatus.AVAILABLE
NEEDS_WASH = WashStatus.NEEDS_WASH


def _item(garment_id, before, source_event, baseline):
    return WearEventItem(
        garment_id=garment_id,
        wash_status_before=before,
        wash_status_source_event=source_event,
        chain_version_baseline=baseline,
    )


def _event(event_id, items, status="confirmed"):
    return WearEvent(
        id=event_id,
        user_id="u-1",
        beijing_date=TODAY,
        items=tuple(items),
        status=status,
    )


def _garment(garment_id, status=NEEDS_WASH, version=1):
    from app.core.models import Category, Garment

    return Garment(
        id=garment_id,
        user_id="u-1",
        name=f"衣物-{garment_id}",
        category=Category.TOP,
        location_id="loc-1",
        wash_status=status,
        wash_state_version=version,
    )


def _by_id(changes):
    return {c.garment_id: c for c in changes}


# ---- 场景 1：单事件撤销 ----


def test_single_event_revoke_restores_original_state():
    item = _item("g1", AVAILABLE, "e1", baseline=1)
    event = _event("e1", [item])
    garments = {"g1": _garment("g1", status=NEEDS_WASH, version=1)}

    changes = _by_id(revoke_event(event, [], garments))

    assert changes["g1"].changed is True
    assert changes["g1"].new_status is AVAILABLE
    assert changes["g1"].version_bump == 1


# ---- 场景 2：多事件撤销 ----


def test_revoking_first_of_two_events_keeps_needs_wash():
    """B 仍然有效 → 不得提前恢复，也不改版本。"""
    item_a = _item("g1", AVAILABLE, "e1", baseline=1)
    item_b = _item("g1", AVAILABLE, "e1", baseline=1)
    event_a = _event("e1", [item_a])
    event_b = _event("e2", [item_b])
    garments = {"g1": _garment("g1", status=NEEDS_WASH, version=1)}

    changes = _by_id(revoke_event(event_a, [event_b], garments))

    assert changes["g1"].changed is False
    assert changes["g1"].new_status is NEEDS_WASH
    assert changes["g1"].version_bump == 0


def test_revoking_last_event_returns_to_original_state():
    item_a = _item("g1", AVAILABLE, "e1", baseline=1)
    item_b = _item("g1", AVAILABLE, "e1", baseline=1)
    event_b = _event("e2", [item_b])
    garments = {"g1": _garment("g1", status=NEEDS_WASH, version=1)}

    changes = _by_id(revoke_event(event_b, [], garments))

    assert changes["g1"].changed is True
    assert changes["g1"].new_status is AVAILABLE
    assert changes["g1"].version_bump == 1
    # 不允许停留在待洗（§6.3.2 场景 2）
    assert changes["g1"].new_status is not NEEDS_WASH


def test_revoked_events_do_not_count_as_other_valid_events():
    item = _item("g1", AVAILABLE, "e1", baseline=1)
    event = _event("e1", [item])
    already_revoked = _event("e9", [item], status="revoked")
    garments = {"g1": _garment("g1", status=NEEDS_WASH, version=1)}

    changes = _by_id(revoke_event(event, [already_revoked], garments))

    assert changes["g1"].changed is True


def test_other_events_that_do_not_contain_the_garment_do_not_block():
    item = _item("g1", AVAILABLE, "e1", baseline=1)
    event = _event("e1", [item])
    unrelated = _event("e2", [_item("g2", AVAILABLE, "e2", baseline=1)])
    garments = {
        "g1": _garment("g1", status=NEEDS_WASH, version=1),
        "g2": _garment("g2"),
    }

    changes = _by_id(revoke_event(event, [unrelated], garments))

    assert changes["g1"].changed is True


# ---- 场景 3：用户手动修改后撤销 ----


def test_user_manual_change_is_not_overwritten():
    """版本已偏离链基准 → 保留用户改后的值。"""
    item = _item("g1", AVAILABLE, "e1", baseline=1)
    event = _event("e1", [item])
    garments = {"g1": _garment("g1", status=AVAILABLE, version=2)}

    changes = _by_id(revoke_event(event, [], garments))

    assert changes["g1"].changed is False
    assert changes["g1"].new_status is AVAILABLE
    assert changes["g1"].version_bump == 0


# ---- 场景 4：重复撤销 ----


def test_repeated_revoke_is_idempotent():
    """对已撤销事件再撤销：无变化、版本不再 +1。"""
    item = _item("g1", AVAILABLE, "e1", baseline=1)
    revoked_event = _event("e1", [item], status="revoked")
    garments = {"g1": _garment("g1", status=AVAILABLE, version=2)}

    changes = _by_id(revoke_event(revoked_event, [], garments))

    assert changes["g1"].changed is False
    assert changes["g1"].version_bump == 0


# ---- 其他边界 ----


def test_original_state_was_needs_wash_is_preserved():
    """链起始状态本来就是待洗（更早的手动标记）→ 恢复成待洗。"""
    item = _item("g1", NEEDS_WASH, "e1", baseline=1)
    event = _event("e1", [item])
    garments = {"g1": _garment("g1", status=NEEDS_WASH, version=1)}

    changes = _by_id(revoke_event(event, [], garments))

    assert changes["g1"].changed is True
    assert changes["g1"].new_status is NEEDS_WASH
    assert changes["g1"].version_bump == 1


def test_each_garment_is_decided_independently():
    items = [
        _item("g1", AVAILABLE, "e1", 1),
        _item("g2", AVAILABLE, "e1", 1),
    ]
    event = _event("e1", items)
    other = _event("e2", [_item("g2", AVAILABLE, "e1", 1)])
    garments = {
        "g1": _garment("g1", status=NEEDS_WASH, version=1),
        "g2": _garment("g2", status=NEEDS_WASH, version=1),
    }

    changes = _by_id(revoke_event(event, [other], garments))

    assert changes["g1"].changed is True
    assert changes["g2"].changed is False


def test_garment_not_in_map_is_reported_not_guessed():
    item = _item("missing", AVAILABLE, "e1", 1)
    event = _event("e1", [item])

    changes = _by_id(revoke_event(event, [], {}))

    assert changes["missing"].changed is False
    assert changes["missing"].new_status is None


def test_return_order_matches_event_items():
    items = [_item("g2", AVAILABLE, "e1", 1), _item("g1", AVAILABLE, "e1", 1)]
    event = _event("e1", items)
    garments = {gid: _garment(gid) for gid in ("g1", "g2")}

    changes = revoke_event(event, [], garments)

    assert [c.garment_id for c in changes] == ["g2", "g1"]
