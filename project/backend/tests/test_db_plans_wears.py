"""每日计划与实际穿着 DB 层（第三轮）。

真实 PostgreSQL 测试库；不使用网络。覆盖：
- 每日最多 3 套计划（DB 触发器）；
- 计划 ≠ 实际穿着；
- 同一衣物每日只计一次（wear_daily_claims）；
- 并发重复确认；
- 确认后衣物置待洗、版本 +1；撤销按 R4 恢复；
- 事件上限与幂等。
"""

from __future__ import annotations

import threading
from datetime import date

import psycopg
import pytest

from app.core.cpw import compute_cpw
from app.core.wear import count_wear_days
from app.db.connect import connect
from app.db.plans import (
    PlanLimitReached,
    create_plan,
    delete_plan,
    get_plan,
    list_plans,
    replace_plan_items,
)
from app.db.stats import garment_stats
from app.db.wears import (
    DailyLimitReached,
    confirm_wear,
    list_events,
    revoke_event,
)

DAY = date(2026, 12, 12)


def _user(conn, username="owner") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, 1) returning id",
            (username, b"\x00", b"\x01"),
        )
        return str(cur.fetchone()[0])


def _location(conn, user_id) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into locations (user_id, name, is_current) values (%s, '家', true) "
            "returning id",
            (user_id,),
        )
        return str(cur.fetchone()[0])


def _garment(conn, user_id, location_id, name="衬衫", price_cents=None) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into garments "
            "(user_id, location_id, name, category, wash_status, price_cents) "
            "values (%s, %s, %s, 'top', 'available', %s) returning id",
            (user_id, location_id, name, price_cents),
        )
        return str(cur.fetchone()[0])


@pytest.fixture()
def conn(db):
    with connect(db) as connection:
        yield connection
        connection.commit()


def test_plans_do_not_create_wear_events_or_change_wash_state(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    create_plan(
        conn, user_id=user, day=DAY, location_id=loc, activity_tag="通勤",
        garment_ids=[g],
    )

    assert list_events(conn, user_id=user) == []
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id = %s", (g,))
        assert cur.fetchone()[0] == "available"


def test_daily_plan_limit_is_three(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    for _ in range(3):
        create_plan(
            conn, user_id=user, day=DAY, location_id=loc,
            activity_tag="通勤", garment_ids=[g],
        )
    with pytest.raises(PlanLimitReached):
        create_plan(
            conn, user_id=user, day=DAY, location_id=loc,
            activity_tag="通勤", garment_ids=[g],
        )
    assert len(list_plans(conn, user_id=user, day=DAY)) == 3


def test_plan_edit_replaces_items_and_leaves_wear_events_alone(conn):
    user = _user(conn)
    loc = _location(conn, user)
    a = _garment(conn, user, loc, "A")
    b = _garment(conn, user, loc, "B")
    plan = create_plan(
        conn, user_id=user, day=DAY, location_id=loc, activity_tag="通勤",
        garment_ids=[a],
    )
    confirm_wear(
        conn, user_id=user, day=DAY, activity_tag="通勤", garment_ids=[a],
        idempotency_key="k1",
    )

    updated = replace_plan_items(
        conn, user_id=user, plan_id=plan.id, garment_ids=[a, b]
    )

    assert {item.garment_id for item in updated.items} == {a, b}
    # 计划编辑不新增/修改实际穿着。
    events = list_events(conn, user_id=user)
    assert len(events) == 1
    assert {item.garment_id for item in events[0].items} == {a}


def test_delete_plan_keeps_wear_history(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    plan = create_plan(
        conn, user_id=user, day=DAY, location_id=loc, activity_tag="通勤",
        garment_ids=[g],
    )
    confirm_wear(
        conn, user_id=user, day=DAY, activity_tag="通勤", garment_ids=[g],
        idempotency_key="k1",
    )

    assert delete_plan(conn, user_id=user, plan_id=plan.id) is True
    assert get_plan(conn, user_id=user, plan_id=plan.id) is None
    assert count_wear_days(g, list_events(conn, user_id=user)) == 1


def test_confirm_counts_one_day_without_touching_wash_status(conn):
    """D28：确认穿着只计数，不改洗涤状态（状态完全由用户管理）。"""
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc, price_cents=10000)

    result = confirm_wear(
        conn, user_id=user, day=DAY, activity_tag="通勤", garment_ids=[g],
        idempotency_key="k1",
    )

    assert result.already_existed is False
    with conn.cursor() as cur:
        cur.execute("select wash_status, wash_state_version from garments where id=%s", (g,))
        status, version = cur.fetchone()
    assert status == "available" and version == 0
    events = list_events(conn, user_id=user)
    assert count_wear_days(g, events) == 1
    assert compute_cpw(10000, 1).as_display() == "100.00"


def test_same_garment_in_two_confirmed_events_counts_once(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k1")
    confirm_wear(conn, user_id=user, day=DAY, activity_tag="b", garment_ids=[g], idempotency_key="k2")

    events = list_events(conn, user_id=user)
    assert len([e for e in events if e.status == "confirmed"]) == 2
    assert count_wear_days(g, events) == 1


def test_confirm_is_idempotent_by_key(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    first = confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k")
    second = confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k")

    assert second.already_existed is True
    assert first.event.id == second.event.id
    assert len(list_events(conn, user_id=user)) == 1


def test_daily_event_limit_is_three(conn):
    user = _user(conn)
    loc = _location(conn, user)
    gs = [_garment(conn, user, loc, f"G{i}") for i in range(4)]

    for i in range(3):
        confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[gs[i]], idempotency_key=f"k{i}")
    with pytest.raises(DailyLimitReached):
        confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[gs[3]], idempotency_key="k3")


def test_revoke_recomputes_cpw_without_touching_wash_status(conn):
    """D28：撤销只重算次数，不恢复/覆盖用户手动状态。"""
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc, price_cents=10000)
    created = confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k")

    revoke_event(conn, user_id=user, event_id=created.event.id)

    with conn.cursor() as cur:
        cur.execute("select wash_status, wash_state_version from garments where id=%s", (g,))
        status, version = cur.fetchone()
    assert status == "available" and version == 0
    assert count_wear_days(g, list_events(conn, user_id=user)) == 0


def test_two_events_revoke_leaves_manual_wash_status_alone(conn):
    """D28：无论撤哪一个事件，用户手动设置的洗涤状态都不被改写。"""
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    # 用户手动设为待洗。
    with conn.cursor() as cur:
        cur.execute("update garments set wash_status='needs_wash' where id=%s", (g,))
    a = confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k1")
    b = confirm_wear(conn, user_id=user, day=DAY, activity_tag="b", garment_ids=[g], idempotency_key="k2")

    revoke_event(conn, user_id=user, event_id=a.event.id)
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id=%s", (g,))
        assert cur.fetchone()[0] == "needs_wash"

    revoke_event(conn, user_id=user, event_id=b.event.id)
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id=%s", (g,))
        assert cur.fetchone()[0] == "needs_wash"  # 保持用户设置


def test_repeated_revoke_is_idempotent(conn):
    user = _user(conn)
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    created = confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k")

    revoke_event(conn, user_id=user, event_id=created.event.id)
    with conn.cursor() as cur:
        cur.execute("select wash_state_version from garments where id=%s", (g,))
        version = cur.fetchone()[0]
    again = revoke_event(conn, user_id=user, event_id=created.event.id)

    assert again.status == "revoked"
    with conn.cursor() as cur:
        cur.execute("select wash_state_version from garments where id=%s", (g,))
        assert cur.fetchone()[0] == version  # 版本不再变化


def test_summary_reports_wear_days_price_and_cpw(conn):
    user = _user(conn)
    loc = _location(conn, user)
    priced = _garment(conn, user, loc, "有价", price_cents=9999)
    unpaid = _garment(conn, user, loc, "无价", price_cents=None)
    confirm_wear(conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[priced], idempotency_key="k")

    stats = {item.garment.id: item for item in garment_stats(conn, user_id=user)}

    assert stats[priced].wear_days == 1
    assert stats[priced].cpw.as_display() == "99.99"
    assert stats[priced].last_worn == DAY
    assert stats[unpaid].cpw.status == "unavailable"
    assert stats[unpaid].cpw.reason in {"no_price", "no_wear"}


def test_concurrent_confirm_with_same_key_creates_one_event(db):
    """多线程用同一 idempotency_key 并发确认，只应产生 1 条事件。"""
    with connect(db) as conn:
        user = _user(conn)
        loc = _location(conn, user)
        g = _garment(conn, user, loc)
        conn.commit()

    results = []
    errors = []

    def worker():
        try:
            with connect(db) as c:
                r = confirm_wear(c, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="same")
                c.commit()
                results.append(r.already_existed)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with connect(db) as c:
        events = list_events(c, user_id=user)
    assert errors == []
    assert len(events) == 1
    assert sorted(results) == [False, True, True, True]


def test_another_user_cannot_see_another_users_plans_or_events(conn):
    a = _user(conn, "alice")
    b = _user(conn, "bob")
    loc_a = _location(conn, a)
    loc_b = _location(conn, b)
    g_a = _garment(conn, a, loc_a)
    create_plan(conn, user_id=a, day=DAY, location_id=loc_a, activity_tag="x", garment_ids=[g_a])
    confirm_wear(conn, user_id=a, day=DAY, activity_tag="x", garment_ids=[g_a], idempotency_key="k")

    assert list_plans(conn, user_id=b, day=DAY) == []
    assert list_events(conn, user_id=b) == []
    # bob 无法用 alice 的衣物确认穿着。
    from app.db.wears import UnknownGarment

    with pytest.raises(UnknownGarment):
        confirm_wear(conn, user_id=b, day=DAY, activity_tag="x", garment_ids=[g_a], idempotency_key="kb")


# ---- Phase 1（D28）：洗涤状态完全由用户手动管理 ----


def test_user_can_mark_clean_as_needs_wash(conn):
    from app.db.garments import update_garment

    user = _user(conn, "wash1")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    updated = update_garment(
        conn, user_id=user, garment_id=g, changes={"wash_status": "needs_wash"}
    )

    assert updated is not None
    assert updated.wash_status == "needs_wash"
    assert updated.wash_state_version == 1


def test_user_can_mark_needs_wash_as_clean(conn):
    from app.db.garments import update_garment

    user = _user(conn, "wash2")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    update_garment(conn, user_id=user, garment_id=g, changes={"wash_status": "needs_wash"})

    updated = update_garment(
        conn, user_id=user, garment_id=g, changes={"wash_status": "available"}
    )

    assert updated is not None and updated.wash_status == "available"
    assert updated.wash_state_version == 2


def test_setting_the_same_status_does_not_bump_the_version(conn):
    from app.db.garments import update_garment

    user = _user(conn, "wash3")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    updated = update_garment(
        conn, user_id=user, garment_id=g, changes={"wash_status": "available"}
    )
    assert updated is not None and updated.wash_state_version == 0


def test_wash_update_is_scoped_to_the_owner(conn):
    from app.db.garments import update_garment

    owner = _user(conn, "owner-w")
    other = _user(conn, "other-w")
    loc = _location(conn, owner)
    g = _garment(conn, owner, loc)

    result = update_garment(
        conn, user_id=other, garment_id=g, changes={"wash_status": "needs_wash"}
    )

    assert result is None  # 他人的衣物不可改
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id=%s", (g,))
        assert cur.fetchone()[0] == "available"


def test_stale_wash_version_is_rejected_and_state_is_kept(conn):
    """用户 A 读到版本 0，用户 B 已改成待洗（版本 1）；A 用旧版本提交必须失败且不覆盖。"""
    from app.db.garments import StaleWashVersion, update_garment

    user = _user(conn, "race")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    # B 的修改：干净 → 待洗（版本 1）。
    update_garment(conn, user_id=user, garment_id=g, changes={"wash_status": "needs_wash"})

    with pytest.raises(StaleWashVersion):
        update_garment(
            conn,
            user_id=user,
            garment_id=g,
            changes={"wash_status": "available"},
            expected_wash_version=0,
        )

    with conn.cursor() as cur:
        cur.execute("select wash_status, wash_state_version from garments where id=%s", (g,))
        status, version = cur.fetchone()
    assert status == "needs_wash" and version == 1  # 用户最新选择未被覆盖


def test_current_wash_version_is_accepted(conn):
    from app.db.garments import update_garment

    user = _user(conn, "race2")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)

    updated = update_garment(
        conn,
        user_id=user,
        garment_id=g,
        changes={"wash_status": "needs_wash"},
        expected_wash_version=0,
    )
    assert updated is not None and updated.wash_status == "needs_wash"


def test_confirm_and_revoke_leave_a_user_manually_marked_clean_garment_clean(conn):
    """用户设为干净后，确认与撤销穿着都不得把它改成待洗。"""
    user = _user(conn, "keepclean")
    loc = _location(conn, user)
    g = _garment(conn, user, loc)
    created = confirm_wear(
        conn, user_id=user, day=DAY, activity_tag="a", garment_ids=[g], idempotency_key="k"
    )
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id=%s", (g,))
        assert cur.fetchone()[0] == "available"

    revoke_event(conn, user_id=user, event_id=created.event.id)
    with conn.cursor() as cur:
        cur.execute("select wash_status from garments where id=%s", (g,))
        assert cur.fetchone()[0] == "available"
