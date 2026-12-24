"""Avatar storage layer (Stage 20C): avatars / versions / photos / assets / fit jobs.

Every query is scoped by `user_id`; callers translate "not found" to 404 so
ownership never leaks.  No filesystem access and no fitting logic here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

import psycopg

from app.core.avatar import (
    CALIBRATION_VERSION,
    MEASUREMENT_CALIBER,
    MODEL_VERSION,
    is_supported_photo_kind,
    is_supported_photo_role,
)

_VERSION_COLUMNS = (
    "id, user_id, avatar_id, version_no, status, is_current, user_confirmed, "
    "model_version, calibration_version, user_inputs, parameter_sources, "
    "fitted_dimensions_cm, fitting_errors_cm, measurement_caliber, anny_parameters, "
    "appearance_config, photo_reference_id, standard_views, confirmed_at, "
    "superseded_at, created_at, updated_at"
)
_PHOTO_COLUMNS = (
    "id, user_id, photo_kind, photo_path, mime_type, width, height, byte_size, "
    "sha256, quality_report, consent_third_party_ai, consent_text_version, "
    "consent_text_sha256, consent_recorded_at, deleted_at, created_at"
)
_ASSET_COLUMNS = (
    "id, user_id, avatar_version_id, asset_kind, storage_path, mime_type, width, "
    "height, byte_size, sha256, view_evidence, model_version, prompt_version, "
    "deleted_at, created_at"
)
_JOB_COLUMNS = (
    "id, user_id, avatar_version_id, idempotency_key, status, input_payload, "
    "result_summary, error_code, attempts, worker_id, model_version, "
    "calibration_version, created_at, started_at, heartbeat_at, finished_at"
)


class AvatarError(Exception):
    """Base error for avatar storage operations."""


class NotFound(AvatarError):
    """Object does not exist, does not belong to this user, or is deleted."""


class StateConflict(AvatarError):
    """The object's current state forbids the requested operation."""


class DuplicateVersion(AvatarError):
    """Concurrent version allocation collision (retryable)."""


@dataclass(frozen=True)
class AvatarVersion:
    id: str
    user_id: str
    avatar_id: str
    version_no: int
    status: str
    is_current: bool
    user_confirmed: bool
    model_version: str
    calibration_version: str
    user_inputs: dict[str, Any]
    parameter_sources: dict[str, Any]
    fitted_dimensions_cm: dict[str, Any]
    fitting_errors_cm: dict[str, Any]
    measurement_caliber: dict[str, Any]
    anny_parameters: dict[str, Any] | None
    appearance_config: dict[str, Any]
    photo_reference_id: str | None
    standard_views: dict[str, Any]
    confirmed_at: datetime | None
    superseded_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AvatarPhoto:
    id: str
    user_id: str
    photo_kind: str
    photo_path: str
    mime_type: str
    width: int
    height: int
    byte_size: int
    sha256: bytes
    quality_report: dict[str, Any]
    consent_third_party_ai: bool
    consent_text_version: str | None
    consent_text_sha256: bytes | None
    consent_recorded_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class AvatarAsset:
    id: str
    user_id: str
    avatar_version_id: str
    asset_kind: str
    storage_path: str
    mime_type: str
    width: int | None
    height: int | None
    byte_size: int
    sha256: bytes
    view_evidence: str | None
    model_version: str | None
    prompt_version: str | None
    deleted_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class FitJob:
    id: str
    user_id: str
    avatar_version_id: str
    idempotency_key: str
    status: str
    input_payload: dict[str, Any]
    result_summary: dict[str, Any]
    error_code: str | None
    attempts: int
    worker_id: str | None
    model_version: str
    calibration_version: str
    created_at: datetime
    started_at: datetime | None
    heartbeat_at: datetime | None
    finished_at: datetime | None


def _version(row) -> AvatarVersion:
    return AvatarVersion(
        id=str(row[0]),
        user_id=str(row[1]),
        avatar_id=str(row[2]),
        version_no=row[3],
        status=row[4],
        is_current=row[5],
        user_confirmed=row[6],
        model_version=row[7],
        calibration_version=row[8],
        user_inputs=row[9] or {},
        parameter_sources=row[10] or {},
        fitted_dimensions_cm=row[11] or {},
        fitting_errors_cm=row[12] or {},
        measurement_caliber=row[13] or {},
        anny_parameters=row[14],
        appearance_config=row[15] or {},
        photo_reference_id=None if row[16] is None else str(row[16]),
        standard_views=row[17] or {},
        confirmed_at=row[18],
        superseded_at=row[19],
        created_at=row[20],
        updated_at=row[21],
    )


def _photo(row) -> AvatarPhoto:
    return AvatarPhoto(
        id=str(row[0]),
        user_id=str(row[1]),
        photo_kind=row[2],
        photo_path=row[3],
        mime_type=row[4],
        width=row[5],
        height=row[6],
        byte_size=row[7],
        sha256=bytes(row[8]),
        quality_report=row[9] or {},
        consent_third_party_ai=bool(row[10]),
        consent_text_version=row[11],
        consent_text_sha256=None if row[12] is None else bytes(row[12]),
        consent_recorded_at=row[13],
        deleted_at=row[14],
        created_at=row[15],
    )


def _asset(row) -> AvatarAsset:
    return AvatarAsset(
        id=str(row[0]),
        user_id=str(row[1]),
        avatar_version_id=str(row[2]),
        asset_kind=row[3],
        storage_path=row[4],
        mime_type=row[5],
        width=row[6],
        height=row[7],
        byte_size=row[8],
        sha256=bytes(row[9]),
        view_evidence=row[10],
        model_version=row[11],
        prompt_version=row[12],
        deleted_at=row[13],
        created_at=row[14],
    )


def _job(row) -> FitJob:
    return FitJob(
        id=str(row[0]),
        user_id=str(row[1]),
        avatar_version_id=str(row[2]),
        idempotency_key=row[3],
        status=row[4],
        input_payload=row[5] or {},
        result_summary=row[6] or {},
        error_code=row[7],
        attempts=row[8],
        worker_id=row[9],
        model_version=row[10],
        calibration_version=row[11],
        created_at=row[12],
        started_at=row[13],
        heartbeat_at=row[14],
        finished_at=row[15],
    )


# ---- avatar + versions ----


def ensure_avatar(conn: psycopg.Connection, *, user_id: str) -> str:
    """Return the single avatar id for this user, creating it if absent."""
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatars (user_id) values (%s) "
            "on conflict (user_id) do update set updated_at = now() returning id",
            (user_id,),
        )
        return str(cur.fetchone()[0])


def get_avatar(conn: psycopg.Connection, *, user_id: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "select id, created_at, updated_at from avatars where user_id = %s",
            (user_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return {"id": str(row[0]), "created_at": row[1], "updated_at": row[2]}


def list_versions(
    conn: psycopg.Connection, *, user_id: str
) -> list[AvatarVersion]:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_VERSION_COLUMNS} from avatar_versions "
            "where user_id = %s order by version_no desc",
            (user_id,),
        )
        return [_version(row) for row in cur.fetchall()]


def get_version(
    conn: psycopg.Connection, *, user_id: str, version_id: str
) -> AvatarVersion | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_VERSION_COLUMNS} from avatar_versions "
            "where user_id = %s and id = %s",
            (user_id, version_id),
        )
        row = cur.fetchone()
    return None if row is None else _version(row)


def get_current_confirmed(
    conn: psycopg.Connection, *, user_id: str
) -> AvatarVersion | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_VERSION_COLUMNS} from avatar_versions "
            "where user_id = %s and is_current = true and status = 'confirmed' "
            "and user_confirmed = true",
            (user_id,),
        )
        row = cur.fetchone()
    return None if row is None else _version(row)


def create_version(
    conn: psycopg.Connection,
    *,
    user_id: str,
    raw_inputs: dict[str, Any],
    parameter_sources: dict[str, Any],
    appearance_config: dict[str, Any],
    photo_links: Iterable[tuple[str, str]],  # (role, photo_id)
    photo_reference_id: str | None,
) -> AvatarVersion:
    """Create a new draft version with the next version_no for this user.

    Locks the user's `avatars` row so concurrent creations get distinct numbers.
    Never modifies an existing version.
    """
    links = list(photo_links)
    for role, _photo_id in links:
        if not is_supported_photo_role(role):
            raise StateConflict(f"unsupported photo role: {role}")

    avatar_id = ensure_avatar(conn, user_id=user_id)
    with conn.cursor() as cur:
        cur.execute("select id from avatars where user_id = %s for update", (user_id,))
        cur.fetchone()
        cur.execute(
            "select coalesce(max(version_no), 0) + 1 from avatar_versions "
            "where avatar_id = %s",
            (avatar_id,),
        )
        version_no = int(cur.fetchone()[0])
        try:
            cur.execute(
                "insert into avatar_versions "
                "(user_id, avatar_id, version_no, status, model_version, "
                " calibration_version, user_inputs, parameter_sources, "
                " measurement_caliber, appearance_config, photo_reference_id, "
                " standard_views) "
                "values (%s, %s, %s, 'draft', %s, %s, %s::jsonb, %s::jsonb, "
                "        %s::jsonb, %s::jsonb, %s, '{}'::jsonb) returning id",
                (
                    user_id,
                    avatar_id,
                    version_no,
                    MODEL_VERSION,
                    CALIBRATION_VERSION,
                    json.dumps(raw_inputs, ensure_ascii=False),
                    json.dumps(parameter_sources, ensure_ascii=False),
                    json.dumps(MEASUREMENT_CALIBER, ensure_ascii=False),
                    json.dumps(appearance_config, ensure_ascii=False),
                    photo_reference_id,
                ),
            )
            version_id = str(cur.fetchone()[0])
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateVersion("version_no allocated concurrently") from exc

        for role, photo_id in links:
            cur.execute(
                "insert into avatar_version_photos "
                "(user_id, avatar_version_id, photo_id, role) "
                "values (%s, %s, %s, %s) "
                "on conflict (avatar_version_id, photo_id) do nothing",
                (user_id, version_id, photo_id, role),
            )

    saved = get_version(conn, user_id=user_id, version_id=version_id)
    assert saved is not None
    return saved


def update_version_draft(
    conn: psycopg.Connection,
    *,
    user_id: str,
    version_id: str,
    raw_inputs: dict[str, Any],
    parameter_sources: dict[str, Any],
    appearance_config: dict[str, Any],
) -> AvatarVersion:
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_versions set user_inputs = %s::jsonb, "
            "parameter_sources = %s::jsonb, appearance_config = %s::jsonb, "
            "updated_at = now() "
            "where user_id = %s and id = %s and status in ('draft', 'fit_failed') "
            "returning id",
            (
                json.dumps(raw_inputs, ensure_ascii=False),
                json.dumps(parameter_sources, ensure_ascii=False),
                json.dumps(appearance_config, ensure_ascii=False),
                user_id,
                version_id,
            ),
        )
        if cur.fetchone() is None:
            raise StateConflict("version cannot be edited in its current state")
    saved = get_version(conn, user_id=user_id, version_id=version_id)
    assert saved is not None
    return saved


def discard_version(
    conn: psycopg.Connection, *, user_id: str, version_id: str
) -> AvatarVersion:
    """Discard an unconfirmed draft/failed version and queue its asset files.

    Never deletes photos, confirmed or superseded history.
    """
    with conn.cursor() as cur:
        cur.execute("select id from avatars where user_id = %s for update", (user_id,))
        cur.row_factory  # no-op attribute access kept out; plain cursor below
        cur.execute(
            "select status from avatar_versions where user_id = %s and id = %s "
            "for update",
            (user_id, version_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("version not found")
        if row[0] in ("confirmed", "superseded"):
            raise StateConflict("confirmed/history versions cannot be discarded")
        if row[0] == "fitting":
            raise StateConflict("version is still fitting")
        cur.execute(
            "select storage_path from avatar_assets "
            "where user_id = %s and avatar_version_id = %s and deleted_at is null",
            (user_id, version_id),
        )
        for (path,) in cur.fetchall():
            cur.execute(
                "insert into photo_file_deletions (path, reason) "
                "values (%s, 'avatar_asset_discarded') "
                "on conflict (path) do nothing",
                (path,),
            )
        cur.execute(
            "update avatar_assets set deleted_at = now() "
            "where user_id = %s and avatar_version_id = %s and deleted_at is null",
            (user_id, version_id),
        )
        cur.execute(
            "update avatar_versions set status = 'discarded', updated_at = now() "
            "where user_id = %s and id = %s",
            (user_id, version_id),
        )
    saved = get_version(conn, user_id=user_id, version_id=version_id)
    assert saved is not None
    return saved


def confirm_version(
    conn: psycopg.Connection, *, user_id: str, version_id: str
) -> AvatarVersion:
    """Confirm a fit_ready version and make it the single current version.

    The previous current version becomes `superseded` (history retained).
    Partial unique index `avatar_versions_one_current_per_user_idx` guarantees
    at most one current row even under concurrency.
    """
    with conn.cursor() as cur:
        cur.execute("select id from avatars where user_id = %s for update", (user_id,))
        if cur.fetchone() is None:
            raise NotFound("avatar not found")
        cur.execute(
            "select status, is_current from avatar_versions "
            "where user_id = %s and id = %s for update",
            (user_id, version_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("version not found")
        status = row[0]
        if status != "fit_ready":
            raise StateConflict(
                f"only fit_ready versions can be confirmed (current: {status})"
            )
        cur.execute(
            "update avatar_versions set is_current = false, status = 'superseded', "
            "superseded_at = now(), updated_at = now() "
            "where user_id = %s and is_current = true",
            (user_id,),
        )
        cur.execute(
            "update avatar_versions set status = 'confirmed', user_confirmed = true, "
            "is_current = true, confirmed_at = now(), updated_at = now() "
            "where user_id = %s and id = %s",
            (user_id, version_id),
        )
    saved = get_version(conn, user_id=user_id, version_id=version_id)
    assert saved is not None
    return saved


# ---- photos ----


def insert_photo(
    conn: psycopg.Connection,
    *,
    user_id: str,
    photo_id: str,
    photo_kind: str,
    photo_path: str,
    mime_type: str,
    width: int,
    height: int,
    byte_size: int,
    sha256: bytes,
    quality_report: dict[str, Any],
    consent_third_party_ai: bool,
    consent_text_version: str | None,
    consent_text_sha256: bytes | None,
) -> AvatarPhoto:
    if not is_supported_photo_kind(photo_kind):
        raise StateConflict("unsupported photo kind")
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_photos "
            "(id, user_id, photo_kind, photo_path, mime_type, width, height, "
            " byte_size, sha256, quality_report, consent_third_party_ai, "
            " consent_text_version, consent_text_sha256, consent_recorded_at) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, "
            "        case when %s then now() else null end) "
            "returning id",
            (
                photo_id,
                user_id,
                photo_kind,
                photo_path,
                mime_type,
                width,
                height,
                byte_size,
                sha256,
                json.dumps(quality_report, ensure_ascii=False),
                consent_third_party_ai,
                consent_text_version if consent_third_party_ai else None,
                consent_text_sha256 if consent_third_party_ai else None,
                consent_third_party_ai,
            ),
        )
    saved = get_photo(conn, user_id=user_id, photo_id=photo_id)
    assert saved is not None
    return saved


def get_photo(
    conn: psycopg.Connection, *, user_id: str, photo_id: str
) -> AvatarPhoto | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_PHOTO_COLUMNS} from avatar_photos "
            "where user_id = %s and id = %s and deleted_at is null",
            (user_id, photo_id),
        )
        row = cur.fetchone()
    return None if row is None else _photo(row)


def list_photos(
    conn: psycopg.Connection, *, user_id: str
) -> list[AvatarPhoto]:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_PHOTO_COLUMNS} from avatar_photos "
            "where user_id = %s and deleted_at is null order by created_at desc",
            (user_id,),
        )
        return [_photo(row) for row in cur.fetchall()]


def soft_delete_photo(
    conn: psycopg.Connection, *, user_id: str, photo_id: str
) -> AvatarPhoto:
    """Soft-delete a photo and enqueue its file for cleanup (never touches assets)."""
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_photos set deleted_at = now() "
            "where user_id = %s and id = %s and deleted_at is null "
            "returning photo_path",
            (user_id, photo_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("photo not found")
        cur.execute(
            "insert into photo_file_deletions (path, reason) "
            "values (%s, 'avatar_photo_deleted') on conflict (path) do nothing",
            (row[0],),
        )
    # Return row including deleted_at.
    with conn.cursor() as cur:
        cur.execute(
            f"select {_PHOTO_COLUMNS} from avatar_photos "
            "where user_id = %s and id = %s",
            (user_id, photo_id),
        )
        return _photo(cur.fetchone())


# ---- assets ----


def insert_asset(
    conn: psycopg.Connection,
    *,
    user_id: str,
    version_id: str,
    asset_kind: str,
    storage_path: str,
    mime_type: str,
    width: int | None,
    height: int | None,
    byte_size: int,
    sha256: bytes,
    view_evidence: str | None,
    model_version: str | None,
    prompt_version: str | None,
) -> AvatarAsset:
    with conn.cursor() as cur:
        cur.execute(
            "insert into avatar_assets "
            "(user_id, avatar_version_id, asset_kind, storage_path, mime_type, "
            " width, height, byte_size, sha256, view_evidence, model_version, "
            " prompt_version) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "returning id",
            (
                user_id,
                version_id,
                asset_kind,
                storage_path,
                mime_type,
                width,
                height,
                byte_size,
                sha256,
                view_evidence,
                model_version,
                prompt_version,
            ),
        )
        asset_id = str(cur.fetchone()[0])
    saved = get_asset(conn, user_id=user_id, asset_id=asset_id)
    assert saved is not None
    return saved


def list_assets(
    conn: psycopg.Connection, *, user_id: str, version_id: str
) -> list[AvatarAsset]:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_ASSET_COLUMNS} from avatar_assets "
            "where user_id = %s and avatar_version_id = %s and deleted_at is null "
            "order by created_at",
            (user_id, version_id),
        )
        return [_asset(row) for row in cur.fetchall()]


def get_asset(
    conn: psycopg.Connection, *, user_id: str, asset_id: str
) -> AvatarAsset | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_ASSET_COLUMNS} from avatar_assets "
            "where user_id = %s and id = %s and deleted_at is null",
            (user_id, asset_id),
        )
        row = cur.fetchone()
    return None if row is None else _asset(row)


# ---- fit jobs ----


def get_job(
    conn: psycopg.Connection, *, user_id: str, job_id: str
) -> FitJob | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_JOB_COLUMNS} from avatar_fit_jobs "
            "where user_id = %s and id = %s",
            (user_id, job_id),
        )
        row = cur.fetchone()
    return None if row is None else _job(row)


def list_jobs(
    conn: psycopg.Connection, *, user_id: str, version_id: str | None = None
) -> list[FitJob]:
    with conn.cursor() as cur:
        if version_id is None:
            cur.execute(
                f"select {_JOB_COLUMNS} from avatar_fit_jobs "
                "where user_id = %s order by created_at desc limit 50",
                (user_id,),
            )
        else:
            cur.execute(
                f"select {_JOB_COLUMNS} from avatar_fit_jobs "
                "where user_id = %s and avatar_version_id = %s "
                "order by created_at desc",
                (user_id, version_id),
            )
        return [_job(row) for row in cur.fetchall()]


def get_job_by_idempotency(
    conn: psycopg.Connection, *, user_id: str, idempotency_key: str
) -> FitJob | None:
    with conn.cursor() as cur:
        cur.execute(
            f"select {_JOB_COLUMNS} from avatar_fit_jobs "
            "where user_id = %s and idempotency_key = %s",
            (user_id, idempotency_key),
        )
        row = cur.fetchone()
    return None if row is None else _job(row)


def create_fit_job(
    conn: psycopg.Connection,
    *,
    user_id: str,
    version_id: str,
    idempotency_key: str,
    input_payload: dict[str, Any],
) -> tuple[FitJob, bool]:
    """Create a fit job idempotently; returns (job, created).

    A duplicate `(user_id, idempotency_key)` returns the existing job without
    creating another computation.  Also refuses to start a second active job
    for the same version.
    """
    existing = get_job_by_idempotency(
        conn, user_id=user_id, idempotency_key=idempotency_key
    )
    if existing is not None:
        return existing, False

    with conn.cursor() as cur:
        cur.execute(
            "select status from avatar_versions "
            "where user_id = %s and id = %s for update",
            (user_id, version_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("version not found")
        if row[0] not in ("draft", "fit_failed"):
            raise StateConflict(
                f"version is not fit-ready for a new fit job (status: {row[0]})"
            )
        cur.execute(
            "select id from avatar_fit_jobs where user_id = %s and "
            "avatar_version_id = %s and status in ('queued', 'running')",
            (user_id, version_id),
        )
        if cur.fetchone() is not None:
            raise StateConflict("a fit job is already active for this version")
        try:
            cur.execute(
                "insert into avatar_fit_jobs "
                "(user_id, avatar_version_id, idempotency_key, status, "
                " input_payload, model_version, calibration_version) "
                "values (%s, %s, %s, 'queued', %s::jsonb, %s, %s) returning id",
                (
                    user_id,
                    version_id,
                    idempotency_key,
                    json.dumps(input_payload, ensure_ascii=False),
                    MODEL_VERSION,
                    CALIBRATION_VERSION,
                ),
            )
            job_id = str(cur.fetchone()[0])
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            existing = get_job_by_idempotency(
                conn, user_id=user_id, idempotency_key=idempotency_key
            )
            if existing is None:
                raise
            return existing, False
        cur.execute(
            "update avatar_versions set status = 'fitting', updated_at = now() "
            "where user_id = %s and id = %s",
            (user_id, version_id),
        )
    saved = get_job(conn, user_id=user_id, job_id=job_id)
    assert saved is not None
    return saved, True


# ---- worker queue operations ----


def claim_next_job(
    conn: psycopg.Connection,
    *,
    worker_id: str,
    max_attempts: int,
    reclaim_stale_seconds: int,
) -> FitJob | None:
    """Recover stale jobs then claim one queued job with FOR UPDATE SKIP LOCKED.

    - Running jobs whose heartbeat is older than `reclaim_stale_seconds` are
      requeued if attempts < max_attempts; otherwise marked failed with
      `worker_timeout` and their version marked fit_failed.
    - `attempts` is incremented on claim; claims stop at `max_attempts`.
    """
    with conn.cursor() as cur:
        # 1. stale running jobs
        cur.execute(
            "select id, user_id, avatar_version_id, attempts from avatar_fit_jobs "
            "where status = 'running' and heartbeat_at is not null "
            "and heartbeat_at < now() - (%s * interval '1 second') "
            "for update skip locked",
            (reclaim_stale_seconds,),
        )
        stale = cur.fetchall()
        for job_id, user_id, version_id, attempts in stale:
            if attempts >= max_attempts:
                cur.execute(
                    "update avatar_fit_jobs set status = 'failed', "
                    "error_code = 'worker_timeout', "
                    "started_at = coalesce(started_at, now()), finished_at = now() "
                    "where id = %s",
                    (job_id,),
                )
                cur.execute(
                    "update avatar_versions set status = 'fit_failed', "
                    "updated_at = now() where user_id = %s and id = %s "
                    "and status = 'fitting'",
                    (user_id, version_id),
                )
            else:
                cur.execute(
                    "update avatar_fit_jobs set status = 'queued', started_at = null, "
                    "heartbeat_at = null, worker_id = null where id = %s",
                    (job_id,),
                )

        # 2. queued jobs that already exhausted the attempt budget fail instead
        #    of staying queued forever.
        cur.execute(
            "select id, user_id, avatar_version_id from avatar_fit_jobs "
            "where status = 'queued' and attempts >= %s "
            "for update skip locked",
            (max_attempts,),
        )
        for job_id, user_id, version_id in cur.fetchall():
            cur.execute(
                "update avatar_fit_jobs set status = 'failed', "
                "error_code = 'worker_timeout', "
                "started_at = coalesce(started_at, now()), finished_at = now() "
                "where id = %s",
                (job_id,),
            )
            cur.execute(
                "update avatar_versions set status = 'fit_failed', "
                "updated_at = now() where user_id = %s and id = %s "
                "and status = 'fitting'",
                (user_id, version_id),
            )

        # 3. claim one queued job within attempts budget
        cur.execute(
            f"select {_JOB_COLUMNS} from avatar_fit_jobs "
            "where status = 'queued' and attempts < %s "
            "order by created_at, id limit 1 for update skip locked",
            (max_attempts,),
        )
        row = cur.fetchone()
        if row is None:
            conn.commit()
            return None
        job = _job(row)
        cur.execute(
            "update avatar_fit_jobs set status = 'running', started_at = now(), "
            "heartbeat_at = now(), worker_id = %s, attempts = attempts + 1 "
            "where id = %s returning attempts",
            (worker_id, job.id),
        )
        attempts = int(cur.fetchone()[0])
    conn.commit()
    claimed = get_job(conn, user_id=job.user_id, job_id=job.id)
    if claimed is None:
        return None
    return FitJob(
        **{**claimed.__dict__, "attempts": attempts, "status": "running"}
    )


def heartbeat_job(
    conn: psycopg.Connection, *, job_id: str, worker_id: str
) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set heartbeat_at = now() "
            "where id = %s and status = 'running' and worker_id = %s",
            (job_id, worker_id),
        )
        updated = cur.rowcount == 1
    conn.commit()
    return updated


def complete_job(
    conn: psycopg.Connection,
    *,
    job: FitJob,
    fitted_dimensions_cm: dict[str, Any],
    fitting_errors_cm: dict[str, Any],
    anny_parameters: dict[str, Any],
    result_summary: dict[str, Any],
) -> None:
    """Mark job succeeded and version fit_ready; only touches this job's rows."""
    with conn.cursor() as cur:
        cur.execute(
            "select id from avatar_fit_jobs where id = %s and user_id = %s "
            "and avatar_version_id = %s and status = 'running' for update",
            (job.id, job.user_id, job.avatar_version_id),
        )
        if cur.fetchone() is None:
            raise StateConflict("job is not running for this worker")
        cur.execute(
            "update avatar_versions set status = 'fit_ready', "
            "fitted_dimensions_cm = %s::jsonb, fitting_errors_cm = %s::jsonb, "
            "anny_parameters = %s::jsonb, updated_at = now() "
            "where user_id = %s and id = %s and status = 'fitting'",
            (
                json.dumps(fitted_dimensions_cm, ensure_ascii=False),
                json.dumps(fitting_errors_cm, ensure_ascii=False),
                json.dumps(anny_parameters, ensure_ascii=False),
                job.user_id,
                job.avatar_version_id,
            ),
        )
        cur.execute(
            "update avatar_fit_jobs set status = 'succeeded', finished_at = now(), "
            "heartbeat_at = now(), error_code = null, result_summary = %s::jsonb "
            "where id = %s and user_id = %s",
            (
                json.dumps(result_summary, ensure_ascii=False),
                job.id,
                job.user_id,
            ),
        )
    conn.commit()


def fail_job(
    conn: psycopg.Connection,
    *,
    job: FitJob,
    error_code: str,
    result_summary: dict[str, Any] | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update avatar_fit_jobs set status = 'failed', error_code = %s, "
            "finished_at = now(), heartbeat_at = now(), "
            "result_summary = %s::jsonb "
            "where id = %s and user_id = %s and status = 'running'",
            (
                error_code[:80],
                json.dumps(result_summary or {}, ensure_ascii=False),
                job.id,
                job.user_id,
            ),
        )
        cur.execute(
            "update avatar_versions set status = 'fit_failed', updated_at = now() "
            "where user_id = %s and id = %s and status = 'fitting'",
            (job.user_id, job.avatar_version_id),
        )
    conn.commit()


def job_input_version(conn: psycopg.Connection, *, job: FitJob) -> AvatarVersion | None:
    return get_version(conn, user_id=job.user_id, version_id=job.avatar_version_id)


__all__ = [
    "AvatarAsset",
    "AvatarError",
    "AvatarPhoto",
    "AvatarVersion",
    "DuplicateVersion",
    "FitJob",
    "NotFound",
    "StateConflict",
    "claim_next_job",
    "complete_job",
    "confirm_version",
    "create_fit_job",
    "create_version",
    "discard_version",
    "ensure_avatar",
    "fail_job",
    "get_asset",
    "get_avatar",
    "get_current_confirmed",
    "get_job",
    "get_job_by_idempotency",
    "get_photo",
    "get_version",
    "heartbeat_job",
    "insert_asset",
    "insert_photo",
    "job_input_version",
    "list_assets",
    "list_jobs",
    "list_photos",
    "list_versions",
    "soft_delete_photo",
    "update_version_draft",
]
