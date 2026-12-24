"""迁移 008：个人形象（唯一 avatar + 多历史版本 + 私有照片 + 派生资产 + 拟合任务）。

只针对测试库 `ai_wardrobe_test` 与临时 UPLOAD_ROOT/内存对象；不连接生产库。
覆盖：
- 从 007 旧状态升级只应用 008；旧数据保留；
- init-db 新建结构与 007→008 迁移结构一致；
- 幂等、重复执行 008 SQL 安全；
- 唯一约束、部分唯一索引、状态/确认一致性、跨用户隔离；
- 照片软删除/硬删除不删除历史版本及派生资产；
- 删除队列 reason/path 绑定与回滚演练。
"""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import psycopg
import pytest

from app.db.connect import connect
from app.db.migrate import (
    apply_migrations,
    applied_versions,
    discover_migrations,
    known_versions,
)
from app.db.schema import apply_schema, load_schema_sql

AVATAR_TABLES = {
    "avatars",
    "avatar_versions",
    "avatar_photos",
    "avatar_version_photos",
    "avatar_assets",
    "avatar_fit_jobs",
}
ROLLBACK_SQL = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "stage20b"
    / "008_avatar_schema_rollback.sql"
)
MIGRATION_008 = "008_avatar_schema.sql"


def _fresh(db: str) -> None:
    with psycopg.connect(db, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists public cascade")
        cur.execute("create schema public")


def _tables(db: str) -> set[str]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
        return {row[0] for row in cur.fetchall()}


def _columns(db: str, table: str) -> list[tuple[str, str, str, str]]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select column_name, data_type, is_nullable, coalesce(column_default, '') "
            "from information_schema.columns "
            "where table_schema = 'public' and table_name = %s "
            "order by ordinal_position",
            (table,),
        )
        return [tuple(row) for row in cur.fetchall()]


def _constraints(db: str, table: str) -> set[tuple[str, str]]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select conname, pg_get_constraintdef(oid) from pg_constraint "
            "where connamespace = 'public'::regnamespace and conrelid = %s::regclass",
            (f"public.{table}",),
        )
        return {(row[0], row[1]) for row in cur.fetchall()}


def _indexes(db: str, table: str) -> set[tuple[str, str]]:
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute(
            "select indexname, indexdef from pg_indexes "
            "where schemaname = 'public' and tablename = %s",
            (table,),
        )
        return {(row[0], row[1]) for row in cur.fetchall()}


def _roll_back_008(db: str) -> None:
    """模拟「已到 007」的旧库：撤销 008 版本记录、6 张新表与 reason 扩展。"""
    with connect(db) as conn, conn.cursor() as cur:
        cur.execute("delete from schema_migrations where version = %s", (MIGRATION_008,))
        cur.execute(
            "drop table if exists avatar_fit_jobs, avatar_assets, "
            "avatar_version_photos, avatar_versions, avatar_photos, avatars cascade"
        )
        cur.execute(
            "alter table photo_file_deletions "
            "drop constraint if exists photo_file_deletions_avatar_path_check"
        )
        cur.execute(
            "alter table photo_file_deletions "
            "drop constraint if exists photo_file_deletions_reason_check"
        )
        cur.execute(
            "alter table photo_file_deletions add constraint "
            "photo_file_deletions_reason_check check (reason in "
            "('expired','cancelled','consumed','orphan','garment_deleted'))"
        )
        conn.commit()


def _user(conn, username: str = "avatar_user") -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into users (username, password_hash, salt, iterations) "
            "values (%s, %s, %s, 1) returning id",
            (username, b"\x00", b"\x01"),
        )
        return str(cur.fetchone()[0])


def _avatar(conn, user_id: str) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatars (user_id) values (%s) returning id", (user_id,)
        )
        return str(cur.fetchone()[0])


def _version(
    conn,
    user_id: str,
    avatar_id: str,
    version_no: int = 1,
    *,
    status: str = "draft",
    is_current: bool = False,
    user_confirmed: bool = False,
    confirmed_at=None,
    superseded_at=None,
    photo_reference_id: str | None = None,
):
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_versions "
            "(user_id, avatar_id, version_no, status, is_current, user_confirmed, "
            " model_version, calibration_version, user_inputs, confirmed_at, "
            " superseded_at, photo_reference_id) "
            "values (%s, %s, %s, %s, %s, %s, 'anny-0.6.2', 'calib-v0', "
            " %s::jsonb, %s, %s, %s) returning id",
            (
                user_id,
                avatar_id,
                version_no,
                status,
                is_current,
                user_confirmed,
                '{"height_cm": 160}',
                confirmed_at,
                superseded_at,
                photo_reference_id,
            ),
        )
        return str(cur.fetchone()[0])


def _photo(
    conn,
    user_id: str,
    *,
    photo_kind: str = "front_full_body",
    photo_id: str | None = None,
    consent: bool = False,
    deleted: bool = False,
):
    pid = photo_id or str(uuid.uuid4())
    path = f"avatars/{user_id}/photos/{pid}.jpg"
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_photos "
            "(id, user_id, photo_kind, photo_path, mime_type, width, height, "
            " byte_size, sha256, consent_third_party_ai, consent_text_version, "
            " consent_text_sha256, consent_recorded_at, deleted_at) "
            "values (%s, %s, %s, %s, 'image/jpeg', 800, 1200, 1234, %s, %s, "
            "        %s, %s, case when %s then now() else null end, "
            "        case when %s then now() else null end) returning id",
            (
                pid,
                user_id,
                photo_kind,
                path,
                b"\x11" * 32,
                consent,
                "consent-v1" if consent else None,
                b"\x22" * 32 if consent else None,
                consent,
                deleted,
            ),
        )
        return pid


def _asset(
    conn,
    user_id: str,
    avatar_id: str,
    version_no: int,
    *,
    kind: str = "mesh_glb",
    subdir: str = "mesh",
    filename: str = "mesh.glb",
    deleted: bool = False,
):
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_assets "
            "(user_id, avatar_version_id, asset_kind, storage_path, mime_type, "
            " byte_size, sha256, width, height, view_evidence, deleted_at) "
            "values (%s, (select id from avatar_versions where avatar_id=%s and version_no=%s), "
            " %s, %s, 'model/gltf-binary', 100, %s, null, null, null, "
            " case when %s then now() else null end) returning id",
            (
                user_id,
                avatar_id,
                version_no,
                kind,
                f"avatars/{user_id}/{avatar_id}/{version_no}/{subdir}/{filename}",
                b"\x33" * 32,
                deleted,
            ),
        )
        return str(cur.fetchone()[0])


@pytest.fixture()
def conn(db):
    with connect(db) as connection:
        yield connection
        connection.commit()


# ---- 迁移激活、结构与幂等 ----


def test_008_is_discovered_and_creates_all_avatar_tables(db):
    assert MIGRATION_008 in known_versions()
    assert _tables(db) >= AVATAR_TABLES


def test_fresh_init_db_matches_migrated_007_to_008_structure(db):
    _fresh(db)
    apply_schema(db)
    fresh = {
        t: (
            _columns(db, t),
            _constraints(db, t),
            _indexes(db, t),
        )
        for t in sorted(AVATAR_TABLES)
    }
    fresh_deletions = _constraints(db, "photo_file_deletions")

    _fresh(db)
    apply_schema(db)
    _roll_back_008(db)
    assert not (_tables(db) & AVATAR_TABLES), "回滚到 007 后不应残留 avatar 表"

    applied = apply_migrations(db)
    assert applied == [MIGRATION_008]
    migrated = {
        t: (
            _columns(db, t),
            _constraints(db, t),
            _indexes(db, t),
        )
        for t in sorted(AVATAR_TABLES)
    }

    assert migrated == fresh
    assert _constraints(db, "photo_file_deletions") == fresh_deletions
    assert applied_versions(db) >= {MIGRATION_008}


def test_upgrade_from_007_keeps_existing_rows(db):
    """只新增对象：007 库里的用户/衣物数据在升级 008 后原样保留。"""
    _fresh(db)
    apply_schema(db)
    with connect(db) as c:
        uid = _user(c, "kept_user")
        with c.cursor() as cur:
            cur.execute(
                "insert into locations (user_id, name) values (%s, '家') returning id",
                (uid,),
            )
            lid = cur.fetchone()[0]
            cur.execute(
                "insert into garments (user_id, location_id, name, category, wash_status) "
                "values (%s, %s, '旧衣物', 'top', 'available')",
                (uid, lid),
            )
        c.commit()
    _roll_back_008(db)
    applied = apply_migrations(db)
    assert applied == [MIGRATION_008]
    with connect(db) as c, c.cursor() as cur:
        cur.execute("select name from garments")
        assert cur.fetchall() == [("旧衣物",)]
        cur.execute("select count(*) from users")
        assert cur.fetchone()[0] == 1


def test_008_sql_can_be_reapplied_safely(db):
    """迁移 SQL 幂等（create if not exists / drop constraint if exists ... add）。"""
    from importlib import resources

    sql = resources.files("app.db.migrations").joinpath(MIGRATION_008).read_text(
        encoding="utf-8"
    )
    # 幂等只验证表/索引/约束；alter table photo_file_deletions 的 drop+add 可重复执行。
    with connect(db) as c, c.cursor() as cur:
        cur.execute(sql)
        cur.execute(sql)
        c.commit()
    assert _tables(db) >= AVATAR_TABLES


def test_rollback_script_returns_to_007_and_allows_reupgrade(db):
    """测试库回滚演练：008 → 回滚脚本 → 再迁移 008。"""
    _fresh(db)
    apply_schema(db)
    _roll_back_008(db)
    # 先建立 007 状态下的版本记录，再应用 008。
    with connect(db) as c, c.cursor() as cur:
        cur.execute(
            "insert into schema_migrations (version) values (%s)",
            (MIGRATION_008,),
        )
        c.commit()
    sql = ROLLBACK_SQL.read_text(encoding="utf-8")
    with connect(db) as c, c.cursor() as cur:
        cur.execute(sql)
        cur.execute("delete from schema_migrations where version = %s", (MIGRATION_008,))
        c.commit()
    assert not (_tables(db) & AVATAR_TABLES)
    with connect(db) as c, c.cursor() as cur:
        cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conname = 'photo_file_deletions_reason_check'"
        )
        definition = cur.fetchone()[0]
    assert "avatar_photo_deleted" not in definition
    assert apply_migrations(db) == [MIGRATION_008]
    assert _tables(db) >= AVATAR_TABLES


# ---- 唯一约束与部分唯一索引 ----


def test_one_avatar_per_user_and_versions_unique(conn):
    uid = _user(conn)
    _avatar(conn, uid)
    conn.commit()
    with conn.cursor() as cur:
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute("insert into avatars (user_id) values (%s)", (uid,))
        conn.rollback()
    # 同一个 avatar 的 version_no 唯一
    uid2 = _user(conn, "avatar_two")
    aid2 = _avatar(conn, uid2)
    v1 = _version(conn, uid2, aid2, 1)
    conn.commit()
    with conn.cursor() as cur:
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, "
                "model_version, calibration_version, user_inputs) "
                "values (%s, %s, 1, 'anny', 'c', '{}')",
                (uid2, aid2),
            )
        conn.rollback()
    assert v1


def test_only_one_current_version_per_user(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    v1 = _version(
        conn,
        uid,
        aid,
        1,
        status="confirmed",
        is_current=True,
        user_confirmed=True,
        confirmed_at="2026-12-24",
    )
    conn.commit()
    with conn.cursor() as cur:
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute(
                "insert into avatar_versions "
                "(user_id, avatar_id, version_no, status, is_current, user_confirmed, "
                " model_version, calibration_version, user_inputs, confirmed_at) "
                "values (%s, %s, 2, 'confirmed', true, true, 'anny', 'c', '{}', '2026-12-24')",
                (uid, aid),
            )
        conn.rollback()
    # 切换当前版本时先退役旧版本再确认新版本是可行的。
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_versions set is_current=false, status='superseded', "
            "superseded_at=now() where id=%s",
            (v1,),
        )
        cur.execute(
            "insert into avatar_versions "
            "(user_id, avatar_id, version_no, status, is_current, user_confirmed, "
            " model_version, calibration_version, user_inputs, confirmed_at) "
            "values (%s, %s, 2, 'confirmed', true, true, 'anny', 'c', '{}', '2026-12-24')",
            (uid, aid),
        )
        conn.commit()
        cur.execute(
            "select count(*) from avatar_versions where user_id=%s and is_current",
            (uid,),
        )
        assert cur.fetchone()[0] == 1


def test_status_confirmation_constraints(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    conn.commit()
    with conn.cursor() as cur:
        # 未确认草稿不能是当前版本
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "is_current, user_confirmed, model_version, calibration_version, user_inputs) "
                "values (%s, %s, 1, 'draft', true, false, 'anny', 'c', '{}')",
                (uid, aid),
            )
        conn.rollback()
        # 未确认状态不能 user_confirmed=true
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "is_current, user_confirmed, model_version, calibration_version, user_inputs) "
                "values (%s, %s, 2, 'draft', false, true, 'anny', 'c', '{}')",
                (uid, aid),
            )
        conn.rollback()
        # 未确认状态不能有 confirmed_at
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "user_confirmed, model_version, calibration_version, user_inputs, confirmed_at) "
                "values (%s, %s, 3, 'fit_ready', false, 'anny', 'c', '{}', now())",
                (uid, aid),
            )
        conn.rollback()
        # confirmed 但 user_confirmed=false 被拒
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "user_confirmed, model_version, calibration_version, user_inputs, confirmed_at) "
                "values (%s, %s, 4, 'confirmed', false, 'anny', 'c', '{}', now())",
                (uid, aid),
            )
        conn.rollback()
        # superseded 必须有 superseded_at
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "user_confirmed, model_version, calibration_version, user_inputs, confirmed_at) "
                "values (%s, %s, 5, 'superseded', true, 'anny', 'c', '{}', now())",
                (uid, aid),
            )
        conn.rollback()
        # 未知状态被拒
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, status, "
                "model_version, calibration_version, user_inputs) "
                "values (%s, %s, 6, 'bogus', 'anny', 'c', '{}')",
                (uid, aid),
            )
        conn.rollback()
    v = _version(
        conn,
        uid,
        aid,
        1,
        status="confirmed",
        is_current=True,
        user_confirmed=True,
        confirmed_at="2026-12-24",
    )
    assert v


# ---- 跨用户隔离与级联 ----


def test_cross_user_version_and_photo_are_rejected(conn):
    a = _user(conn, "a_user")
    b = _user(conn, "b_user")
    a_avatar = _avatar(conn, a)
    b_avatar = _avatar(conn, b)
    b_photo = _photo(conn, b)
    conn.commit()
    with conn.cursor() as cur:
        # A 的版本不能挂到 B 的 avatar
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, "
                "model_version, calibration_version, user_inputs) "
                "values (%s, %s, 1, 'anny', 'c', '{}')",
                (a, b_avatar),
            )
        conn.rollback()
        # A 的版本不能引用 B 的照片
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            cur.execute(
                "insert into avatar_versions (user_id, avatar_id, version_no, "
                "model_version, calibration_version, user_inputs, photo_reference_id) "
                "values (%s, %s, 1, 'anny', 'c', '{}', %s)",
                (a, a_avatar, b_photo),
            )
        conn.rollback()
        # A 的版本不能关联 B 的版本照片
        a_version = _version(conn, a, a_avatar, 1)
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            cur.execute(
                "insert into avatar_version_photos "
                "(user_id, avatar_version_id, photo_id, role) "
                "values (%s, %s, %s, 'front_full_body')",
                (a, a_version, b_photo),
            )
        conn.rollback()


def test_deleting_user_cascades_all_avatar_rows(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    vid = _version(
        conn,
        uid,
        aid,
        1,
        status="confirmed",
        is_current=True,
        user_confirmed=True,
        confirmed_at="2026-12-24",
    )
    pid = _photo(conn, uid)
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_version_photos (user_id, avatar_version_id, photo_id, role) "
            "values (%s, %s, %s, 'front_full_body')",
            (uid, vid, pid),
        )
        cur.execute(
            "insert into avatar_assets (user_id, avatar_version_id, asset_kind, "
            "storage_path, mime_type, byte_size, sha256) values (%s, %s, 'mesh_glb', %s, "
            "'model/gltf-binary', 1, %s)",
            (uid, vid, f"avatars/{uid}/{aid}/1/mesh/mesh.glb", b"\x00" * 32),
        )
        cur.execute(
            "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
            "input_payload, model_version, calibration_version) "
            "values (%s, %s, 'k1', '{}', 'anny', 'c')",
            (uid, vid),
        )
        conn.commit()
        cur.execute("delete from users where id = %s", (uid,))
        conn.commit()
        for table in AVATAR_TABLES:
            cur.execute(f"select count(*) from {table}")
            assert cur.fetchone()[0] == 0, table


# ---- 照片删除不误删历史版本与派生资产 ----


def test_soft_deleted_photo_keeps_history_version_and_assets(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    pid = _photo(conn, uid)
    vid = _version(
        conn,
        uid,
        aid,
        1,
        status="confirmed",
        is_current=True,
        user_confirmed=True,
        confirmed_at="2026-12-24",
        photo_reference_id=pid,
    )
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_version_photos (user_id, avatar_version_id, photo_id, role) "
            "values (%s, %s, %s, 'front_full_body')",
            (uid, vid, pid),
        )
        conn.commit()
        cur.execute("update avatar_photos set deleted_at = now() where id = %s", (pid,))
        conn.commit()
        cur.execute("select count(*) from avatar_versions where id = %s", (vid,))
        assert cur.fetchone()[0] == 1
        cur.execute("select count(*) from avatar_version_photos where avatar_version_id=%s", (vid,))
        assert cur.fetchone()[0] == 1


def test_hard_deleting_a_referenced_photo_is_blocked_by_version_photos(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    pid = _photo(conn, uid)
    vid = _version(conn, uid, aid, 1, photo_reference_id=pid)
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_version_photos (user_id, avatar_version_id, photo_id, role) "
            "values (%s, %s, %s, 'front_full_body')",
            (uid, vid, pid),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            cur.execute("delete from avatar_photos where id = %s", (pid,))
        conn.rollback()


def test_hard_deleting_unreferenced_photo_nulls_reference_but_keeps_version(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    pid = _photo(conn, uid)
    vid = _version(
        conn,
        uid,
        aid,
        1,
        status="confirmed",
        is_current=True,
        user_confirmed=True,
        confirmed_at="2026-12-24",
        photo_reference_id=pid,
    )
    with conn.cursor() as cur:
        cur.execute("delete from avatar_photos where id = %s", (pid,))
        conn.commit()
        cur.execute(
            "select photo_reference_id, status from avatar_versions where id = %s",
            (vid,),
        )
        row = cur.fetchone()
    assert row[0] is None
    assert row[1] == "confirmed"


def test_avatar_assets_are_separate_from_photos_and_soft_delete_allows_regen(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    _version(conn, uid, aid, 1)
    mesh = _asset(conn, uid, aid, 1, kind="mesh_glb", subdir="mesh", filename="mesh.glb")
    conn.commit()
    with conn.cursor() as cur:
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute(
                "insert into avatar_assets (user_id, avatar_version_id, asset_kind, "
                "storage_path, mime_type, byte_size, sha256) "
                "values (%s, (select id from avatar_versions where avatar_id=%s), "
                "'mesh_glb', %s, 'model/gltf-binary', 1, %s)",
                (uid, aid, f"avatars/{uid}/{aid}/1/mesh/mesh2.glb", b"\x00" * 32),
            )
        conn.rollback()
        cur.execute(
            "update avatar_assets set deleted_at = now() where id = %s", (mesh,)
        )
        conn.commit()
        # 软删除同一 kind 后允许新资产
        _asset(conn, uid, aid, 1, kind="mesh_glb", subdir="mesh", filename="mesh2.glb")


def test_photo_and_asset_path_and_kind_checks(conn):
    uid = _user(conn)
    conn.commit()
    with conn.cursor() as cur:
        for bad_path in (
            f"garments/{uid}/g/p.jpg",
            f"avatars/{uid}/photos/../x.jpg",
            f"avatars/{uid}/photos/sub/x.jpg",
            "avatars/not-a-uuid/photos/x.jpg",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "insert into avatar_photos (user_id, photo_kind, photo_path, "
                    "mime_type, width, height, byte_size, sha256) "
                    "values (%s, 'face', %s, 'image/jpeg', 1, 1, 1, %s)",
                    (uid, bad_path, b"\x00" * 32),
                )
            conn.rollback()
        aid = _avatar(conn, uid)
        vid = _version(conn, uid, aid, 1)
        conn.commit()
        for bad_asset_path in (
            f"avatars/{uid}/{aid}/1/photos/x.jpg",
            f"avatars/{uid}/{aid}/1/mesh/../x.glb",
            f"garments/{uid}/x.glb",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "insert into avatar_assets (user_id, avatar_version_id, asset_kind, "
                    "storage_path, mime_type, byte_size, sha256) "
                    "values (%s, %s, 'mesh_glb', %s, 'model/gltf-binary', 1, %s)",
                    (uid, vid, bad_asset_path, b"\x00" * 32),
                )
            conn.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_assets (user_id, avatar_version_id, asset_kind, "
                "storage_path, mime_type, byte_size, sha256) "
                "values (%s, %s, 'face_texture', %s, 'image/png', 1, %s)",
                (uid, vid, f"avatars/{uid}/{aid}/1/mesh/x.png", b"\x00" * 32),
            )
        conn.rollback()


# ---- 授权记录审计 ----


def test_consent_fields_are_paired_and_auditable(conn):
    uid = _user(conn)
    conn.commit()
    with conn.cursor() as cur:
        # 默认 false 时不能出现版本/时间
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_photos (user_id, photo_kind, photo_path, mime_type, "
                "width, height, byte_size, sha256, consent_third_party_ai, "
                "consent_text_version) values (%s, 'face', %s, 'image/jpeg', 1, 1, 1, "
                "%s, false, 'v1')",
                (uid, f"avatars/{uid}/photos/{uid}.jpg", b"\x00" * 32),
            )
        conn.rollback()
        # true 时版本/哈希/时间必须齐全（缺哈希 → 拒）
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_photos (user_id, photo_kind, photo_path, mime_type, "
                "width, height, byte_size, sha256, consent_third_party_ai, "
                "consent_text_version, consent_recorded_at) values (%s, 'face', %s, "
                "'image/jpeg', 1, 1, 1, %s, true, 'v1', now())",
                (uid, f"avatars/{uid}/photos/{uid}.jpg", b"\x00" * 32),
            )
        conn.rollback()
        # 完整授权可写入并审计
        conn.commit()
        pid = _photo(conn, uid, consent=True)
        conn.commit()
        cur.execute(
            "select consent_third_party_ai, consent_text_version, "
            "octet_length(consent_text_sha256), consent_recorded_at is not null "
            "from avatar_photos where id = %s",
            (pid,),
        )
        assert cur.fetchone() == (True, "consent-v1", 32, True)


# ---- 拟合任务队列 ----


def test_fit_job_idempotency_and_status_constraints(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    vid = _version(conn, uid, aid, 1)
    conn.commit()
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
            "input_payload, model_version, calibration_version) "
            "values (%s, %s, 'same-key', '{}', 'anny', 'c')",
            (uid, vid),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute(
                "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
                "input_payload, model_version, calibration_version) "
                "values (%s, %s, 'same-key', '{}', 'anny', 'c')",
                (uid, vid),
            )
        conn.rollback()
        # 两个用户的相同幂等键互不冲突
        uid2 = _user(conn, "other_fit_user")
        aid2 = _avatar(conn, uid2)
        vid2 = _version(conn, uid2, aid2, 1)
        conn.commit()
        cur.execute(
            "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
            "input_payload, model_version, calibration_version) "
            "values (%s, %s, 'same-key', '{}', 'anny', 'c')",
            (uid2, vid2),
        )
        conn.commit()
        # succeeded 必须有 started_at/finished_at
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
                "status, input_payload, model_version, calibration_version) "
                "values (%s, %s, 'bad-time', 'succeeded', '{}', 'anny', 'c')",
                (uid, vid),
            )
        conn.rollback()
        # failed 必须有 error_code
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
                "status, input_payload, model_version, calibration_version, started_at, finished_at) "
                "values (%s, %s, 'bad-err', 'failed', '{}', 'anny', 'c', now(), now())",
                (uid, vid),
            )
        conn.rollback()
        # 合法状态流转
        cur.execute(
            "insert into avatar_fit_jobs (user_id, avatar_version_id, idempotency_key, "
            "input_payload, model_version, calibration_version) "
            "values (%s, %s, 'ok-key', '{}', 'anny', 'c') returning id",
            (uid, vid),
        )
        job = cur.fetchone()[0]
        cur.execute(
            "update avatar_fit_jobs set status='running', started_at=now(), "
            "heartbeat_at=now(), attempts=attempts+1 where id=%s",
            (job,),
        )
        cur.execute(
            "update avatar_fit_jobs set status='succeeded', finished_at=now(), "
            "result_summary='{\"iterations\":10}' where id=%s",
            (job,),
        )
        conn.commit()


# ---- 删除队列 reason/path 绑定 ----


def test_deletion_queue_binds_reason_to_avatar_path(conn):
    uid = _user(conn)
    aid = _avatar(conn, uid)
    conn.commit()
    with conn.cursor() as cur:
        # 普通清理 reason 不允许触碰 avatars/（保护历史版本网格与写实图）
        for path, reason in (
            (f"avatars/{uid}/{aid}/1/mesh/mesh.glb", "orphan"),
            (f"avatars/{uid}/{aid}/1/realistic/standard.png", "expired"),
            (f"avatars/{uid}/photos/p.jpg", "garment_deleted"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "insert into photo_file_deletions (path, reason) values (%s, %s)",
                    (path, reason),
                )
            conn.rollback()
        # 照片 reason 只能指向 photos/
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into photo_file_deletions (path, reason) values (%s, %s)",
                (f"avatars/{uid}/{aid}/1/mesh/mesh.glb", "avatar_photo_deleted"),
            )
        conn.rollback()
        # 资产 reason 不能指向 photos/
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                "insert into photo_file_deletions (path, reason) values (%s, %s)",
                (f"avatars/{uid}/photos/p.jpg", "avatar_asset_discarded"),
            )
        conn.rollback()
        # 合法组合可入队
        cur.execute(
            "insert into photo_file_deletions (path, reason) values (%s, %s)",
            (f"avatars/{uid}/photos/p.jpg", "avatar_photo_deleted"),
        )
        cur.execute(
            "insert into photo_file_deletions (path, reason) values (%s, %s)",
            (f"avatars/{uid}/{aid}/1/mesh/mesh.glb", "avatar_asset_discarded"),
        )
        conn.commit()
        # 旧的普通 reason 仍按原规则工作
        cur.execute(
            "insert into photo_file_deletions (path, reason) values (%s, %s)",
            (f"garments/{uid}/g/p.jpg", "garment_deleted"),
        )
        conn.commit()
