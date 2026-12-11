"""T5.1-R 并发安全（真实 PostgreSQL 测试库、真实多连接竞争）。

用 `threading.Barrier` 让两个线程在同一时刻进入临界区，制造真实竞争，
不靠 `sleep` 碰运气。所有线程各自开独立连接，遵守项目「每条连接一个事务」
的用法（`with connect(...) as conn: ... conn.commit()`）。

覆盖：
- 并发首次创建 → 只有一个 current；
- 同用户并发切换两个地点 → 两个合法请求都成功、仍只有一个 current；
- 重复切到同一地点 → 幂等且不报错；
- 不同用户并发切换互不干扰；
- 并发创建与主动切换混合；
- 当事人的当前地点不因他人的切换而改变。
"""

from __future__ import annotations

import threading
from typing import Callable

import pytest

from app.db.connect import connect
from app.db.locations import (
    create_location,
    get_current_location,
    list_locations,
    set_current_location,
)


def _user(conn, username: str) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, %s) returning id",
            (username, b"\x00", b"\x01", 1),
        )
        return str(cur.fetchone()[0])


def _current_names(dsn: str, user_id: str) -> list[str]:
    with connect(dsn) as conn:
        return [row.name for row in list_locations(conn, user_id=user_id) if row.is_current]


def _run_together(dsn: str, barrier: threading.Barrier, jobs: list[Callable[[], None]]):
    """在多个独立连接里同时执行 `jobs`；任何异常收集起来交给调用方断言。"""
    errors: list[BaseException] = []

    def _wrap(job):
        def _inner():
            try:
                barrier.wait(timeout=10)
                job()
            except BaseException as exc:  # noqa: BLE001 - 测试需要看到所有失败
                errors.append(exc)

        return _inner

    threads = [threading.Thread(target=_wrap(job)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads), "线程没有在超时内结束"
    return errors


# ---- 并发首次创建 ----


def test_concurrent_first_creation_leaves_exactly_one_current(db):
    with connect(db) as conn:
        owner = _user(conn, "owner")
        conn.commit()

    barrier = threading.Barrier(2)

    def make(name: str):
        def job():
            with connect(db) as conn:
                create_location(conn, user_id=owner, name=name)
                conn.commit()

        return job

    errors = _run_together(db, barrier, [make("家"), make("公司")])

    assert errors == [], f"并发首次创建不应报错：{errors}"
    assert len(_current_names(db, owner)) == 1


# ---- 并发切换 ----


def test_concurrent_switch_between_two_locations_both_requests_succeed(db):
    with connect(db) as conn:
        owner = _user(conn, "owner")
        home = create_location(conn, user_id=owner, name="家")
        office = create_location(conn, user_id=owner, name="公司")
        conn.commit()
    assert home.is_current is True

    barrier = threading.Barrier(2)

    def switch(target: str):
        def job():
            with connect(db) as conn:
                result = set_current_location(conn, user_id=owner, location_id=target)
                assert result is not None
                conn.commit()

        return job

    errors = _run_together(db, barrier, [switch(home.id), switch(office.id)])

    assert errors == [], f"合法并发切换不应出现 UniqueViolation：{errors}"
    assert len(_current_names(db, owner)) == 1


def test_concurrent_switches_to_the_same_location_are_safe(db):
    with connect(db) as conn:
        owner = _user(conn, "owner")
        home = create_location(conn, user_id=owner, name="家")
        office = create_location(conn, user_id=owner, name="公司")
        conn.commit()

    barrier = threading.Barrier(3)

    def switch():
        def job():
            with connect(db) as conn:
                assert set_current_location(
                    conn, user_id=owner, location_id=office.id
                )
                conn.commit()

        return job

    errors = _run_together(db, barrier, [switch(), switch(), switch()])

    assert errors == []
    assert _current_names(db, owner) == ["公司"]


def test_concurrent_switches_for_different_users_do_not_interfere(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        alice_home = create_location(conn, user_id=alice, name="A 家")
        alice_office = create_location(conn, user_id=alice, name="A 公司")
        bob_home = create_location(conn, user_id=bob, name="B 家")
        bob_office = create_location(conn, user_id=bob, name="B 公司")
        conn.commit()

    barrier = threading.Barrier(2)

    def switch(user_id: str, target: str):
        def job():
            with connect(db) as conn:
                assert set_current_location(conn, user_id=user_id, location_id=target)
                conn.commit()

        return job

    errors = _run_together(
        db,
        barrier,
        [switch(alice, alice_office.id), switch(bob, bob_office.id)],
    )

    assert errors == []
    assert _current_names(db, alice) == ["A 公司"]
    assert _current_names(db, bob) == ["B 公司"]
    assert alice_home.id != alice_office.id and bob_home.id != bob_office.id


# ---- 创建与切换混合 ----


def test_concurrent_create_and_switch_keep_a_single_current(db):
    with connect(db) as conn:
        owner = _user(conn, "owner")
        home = create_location(conn, user_id=owner, name="家")
        office = create_location(conn, user_id=owner, name="公司")
        conn.commit()

    barrier = threading.Barrier(2)

    def create_job():
        with connect(db) as conn:
            create_location(conn, user_id=owner, name="健身房")
            conn.commit()

    def switch_job():
        with connect(db) as conn:
            assert set_current_location(conn, user_id=owner, location_id=office.id)
            conn.commit()

    errors = _run_together(db, barrier, [create_job, switch_job])

    assert errors == []
    assert len(_current_names(db, owner)) == 1
    # 新建的地点不会夺走切换后的 current。
    assert _current_names(db, owner) == ["公司"]


# ---- 失败回滚 ----


def test_a_failed_switch_keeps_the_previous_current(db):
    with connect(db) as conn:
        owner = _user(conn, "owner")
        home = create_location(conn, user_id=owner, name="家")
        create_location(conn, user_id=owner, name="公司")
        conn.commit()

    with pytest.raises(RuntimeError):
        with connect(db) as conn:
            assert set_current_location(conn, user_id=owner, location_id=home.id)
            # 模拟路由后续步骤失败：整个事务回滚。
            raise RuntimeError("boom")

    assert _current_names(db, owner) == ["家"]


def test_switching_to_an_unknown_or_foreign_location_returns_none(db):
    with connect(db) as conn:
        alice = _user(conn, "alice")
        bob = _user(conn, "bob")
        bobs = create_location(conn, user_id=bob, name="B 家")
        conn.commit()

    with connect(db) as conn:
        assert set_current_location(
            conn, user_id=alice, location_id=bobs.id
        ) is None
        assert set_current_location(
            conn, user_id=alice, location_id="00000000-0000-0000-0000-000000000000"
        ) is None
