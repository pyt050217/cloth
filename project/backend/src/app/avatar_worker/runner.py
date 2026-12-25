"""Worker loop: claim a job, heartbeat, fit, store mesh asset, update status."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.avatar_worker import engine
from app.avatar_worker.settings import WorkerSettings, load_worker_settings
from app.core.avatar import MEASUREMENT_CALIBER, validate_targets
from app.db import avatar as repo
from app.db.connect import connect
from app.logging_setup import get_logger
from app.storage.photos import PhotoStorage
from app.settings import load_upload_root

_log = get_logger()

MAX_REPORTED_SUMMARY_BYTES = 16 * 1024


@dataclass
class FitOutcome:
    job_id: str
    version_id: str
    status: str  # succeeded | failed | input_rejected | error
    error_code: str | None = None
    elapsed_s: float | None = None


def _storage(settings: WorkerSettings) -> PhotoStorage:
    if settings.upload_root:
        root = Path(settings.upload_root)
    else:
        root = load_upload_root()
    return PhotoStorage(root=root)


def _require_upload_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


class Heartbeat:
    """Background heartbeat thread for one running job."""

    def __init__(self, dsn: str, job_id: str, worker_id: str, interval: float) -> None:
        self._dsn = dsn
        self._job_id = job_id
        self._worker_id = worker_id
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.failed = False

    def __enter__(self) -> "Heartbeat":
        self._thread = threading.Thread(target=self._run, name="avatar-heartbeat", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                with connect(self._dsn) as conn:
                    ok = repo.heartbeat_job(
                        conn, job_id=self._job_id, worker_id=self._worker_id
                    )
                if not ok:
                    # Job no longer running under this worker (e.g. reclaimed).
                    self.failed = True
                    return
            except Exception:  # noqa: BLE001 - a transient DB error should not kill the fit
                self.failed = True
                continue


def run_one_job(
    conn,
    *,
    dsn: str,
    settings: WorkerSettings,
    storage: PhotoStorage,
) -> FitOutcome | None:
    """Claim and execute one queued job. Returns None when the queue is empty."""
    job = repo.claim_next_job(
        conn,
        worker_id=settings.worker_id,
        max_attempts=settings.max_attempts,
        reclaim_stale_seconds=settings.reclaim_stale_seconds,
    )
    if job is None:
        return None
    _log.info(
        "avatar fit claimed job=%s version=%s attempt=%s worker=%s",
        job.id,
        job.avatar_version_id,
        job.attempts,
        settings.worker_id,
    )
    started = time.monotonic()

    payload = job.input_payload or {}
    validation = validate_targets(payload.get("targets"))
    if validation.status != "ok":
        repo.fail_job(
            conn,
            job=job,
            error_code="out_of_range",
            result_summary={
                "validation_status": validation.status,
                "errors": validation.errors,
            },
        )
        return FitOutcome(
            job_id=job.id,
            version_id=job.avatar_version_id,
            status="input_rejected",
            error_code="out_of_range",
            elapsed_s=round(time.monotonic() - started, 2),
        )

    try:
        with Heartbeat(dsn, job.id, settings.worker_id, settings.heartbeat_seconds):
            result, vertices, ph, lc, _out = engine.fit(
                validation.targets_cm,
                staged=True,
                max_stage_iters=(25, 25, 20, 25),
            )

            version = repo.job_input_version(conn, job=job)
            if version is None:
                repo.fail_job(conn, job=job, error_code="version_missing")
                return FitOutcome(
                    job_id=job.id,
                    version_id=job.avatar_version_id,
                    status="failed",
                    error_code="version_missing",
                )

            # Write the real fitted mesh as a GLB asset before committing status.
            storage_relative = storage.avatar_asset_path(
                user_id=job.user_id,
                avatar_id=version.avatar_id,
                version_no=version.version_no,
                subdir="mesh",
                filename="mesh.glb",
            )
            target = storage.resolve_inside(storage_relative)
            _require_upload_dir(target)
            tmp = target.with_name(target.stem + ".part.glb")
            try:
                engine.export_glb(vertices, str(tmp))
                os.replace(tmp, target)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            data = target.read_bytes()
            digest = hashlib.sha256(data).digest()

            fitted = dict(result["exact_measurements_cm"])
            happened_at = time.time()
            # Existing (deleted) assets for this kind, if any, are left untouched;
            # the partial unique index only covers active rows.
            with conn.cursor() as cur:
                cur.execute(
                    "select id from avatar_assets where user_id = %s and "
                    "avatar_version_id = %s and asset_kind = 'mesh_glb' "
                    "and deleted_at is null",
                    (job.user_id, job.avatar_version_id),
                )
                existing_asset = cur.fetchone()
            if existing_asset is not None:
                with conn.cursor() as cur:
                    cur.execute(
                        "update avatar_assets set storage_path = %s, mime_type = %s, "
                        "byte_size = %s, sha256 = %s where id = %s and user_id = %s",
                        (
                            storage_relative,
                            "model/gltf-binary",
                            len(data),
                            digest,
                            existing_asset[0],
                            job.user_id,
                        ),
                    )
                conn.commit()
            else:
                repo.insert_asset(
                    conn,
                    user_id=job.user_id,
                    version_id=job.avatar_version_id,
                    asset_kind="mesh_glb",
                    storage_path=storage_relative,
                    mime_type="model/gltf-binary",
                    width=None,
                    height=None,
                    byte_size=len(data),
                    sha256=digest,
                    view_evidence=None,
                    model_version=engine.MODEL_VERSION,
                    prompt_version=None,
                )

            anny_parameters = {
                "topology": "makehuman",
                "skinning_method": "lbs",
                "method": "C_staged",
                "phenotypes": result["final_params"]["phenotypes"],
                "local_changes": result["final_params"]["local_changes"],
                "final_x": result["final_x"],
                "seed": 0,
                "note": "deterministic Anny parameter vector; re-run engine.fit with same targets",
            }
            summary = {
                "method": "C_staged",
                "iterations": result["iterations"],
                "all_pass": result["all_pass"],
                "passed": result["passed"],
                "errors_cm": result["errors_cm"],
                "elapsed_s": result["elapsed_s"],
                "geometry": result["geometry"],
                "contour_measurements_cm": result["contour_measurements_cm"],
                "finished_unix": happened_at,
            }
            repo.complete_job(
                conn,
                job=job,
                fitted_dimensions_cm=fitted,
                fitting_errors_cm=result["errors_cm"],
                anny_parameters=anny_parameters,
                result_summary=summary,
            )
            elapsed = round(time.monotonic() - started, 2)
            _log.info(
                "avatar fit succeeded job=%s version=%s elapsed_s=%s attempts=%s",
                job.id,
                job.avatar_version_id,
                elapsed,
                job.attempts,
            )
            return FitOutcome(
                job_id=job.id,
                version_id=job.avatar_version_id,
                status="succeeded",
                elapsed_s=elapsed,
            )
    except Exception as exc:  # noqa: BLE001 - persist a fixed error code, never the traceback detail
        if os.environ.get("AVATAR_WORKER_DEBUG"):
            import traceback

            traceback.print_exc()
        # Do not put exception text (may contain paths) into the DB; log class name only.
        _log.error(
            "avatar fit failed job=%s error_class=%s",
            job.id,
            type(exc).__name__,
        )
        try:
            repo.fail_job(conn, job=job, error_code="internal_error")
        except Exception:  # noqa: BLE001
            _log.error("avatar fit job=%s could not be marked failed", job.id)
        return FitOutcome(
            job_id=job.id,
            version_id=job.avatar_version_id,
            status="failed",
            error_code="internal_error",
            elapsed_s=round(time.monotonic() - started, 2),
        )


# ---- Stage 20C-2 Phase 1: HTTP bridge mode (Option A) ----
# The appdeploy worker project does not receive the Web project's DATABASE_URL and
# cannot read its $DATA_DIR.  In bridge mode the worker talks only to the Web app's
# service-token-protected internal API: claim, heartbeat, upload GLB, complete/fail.


class _HttpHeartbeat:
    def __init__(self, bridge, job_id: str, worker_id: str, interval: float) -> None:
        self._bridge = bridge
        self._job_id = job_id
        self._worker_id = worker_id
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.failed = False

    def __enter__(self) -> "_HttpHeartbeat":
        self._thread = threading.Thread(target=self._run, name="avatar-http-heartbeat", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                ok = self._bridge.heartbeat(job_id=self._job_id, worker_id=self._worker_id)
                if not ok:
                    self.failed = True
                    return
            except Exception:  # noqa: BLE001
                self.failed = True
                continue


def run_one_job_http(bridge, *, settings: WorkerSettings) -> FitOutcome | None:
    """Claim and run one job through the Web bridge (no local DB/file access)."""
    job = bridge.claim(
        worker_id=settings.worker_id,
        max_attempts=settings.max_attempts,
        reclaim_stale_seconds=settings.reclaim_stale_seconds,
    )
    if job is None:
        return None
    job_id = str(job["id"])
    version = job.get("version") or {}
    version_id = str(job.get("avatar_version_id") or version.get("id") or "")
    _log.info(
        "avatar fit claimed (http) job=%s version=%s attempt=%s worker=%s",
        job_id,
        version_id,
        job.get("attempts"),
        settings.worker_id,
    )
    started = time.monotonic()

    payload = job.get("input_payload") or {}
    validation = validate_targets(payload.get("targets"))
    if validation.status != "ok":
        try:
            bridge.fail(
                job_id=job_id,
                worker_id=settings.worker_id,
                error_code="out_of_range",
                result_summary={"validation_status": validation.status, "errors": validation.errors},
            )
        except Exception:  # noqa: BLE001
            pass
        return FitOutcome(
            job_id=job_id,
            version_id=version_id,
            status="input_rejected",
            error_code="out_of_range",
            elapsed_s=round(time.monotonic() - started, 2),
        )

    try:
        with _HttpHeartbeat(bridge, job_id, settings.worker_id, settings.heartbeat_seconds):
            result, vertices, ph, lc, _out = engine.fit(
                validation.targets_cm,
                staged=True,
                max_stage_iters=(25, 25, 20, 25),
            )
            glb, _mesh_info = engine.export_glb_bytes(vertices)
            bridge.upload_glb(job_id=job_id, worker_id=settings.worker_id, glb=glb)

            anny_parameters = {
                "topology": "makehuman",
                "skinning_method": "lbs",
                "method": "C_staged",
                "phenotypes": result["final_params"]["phenotypes"],
                "local_changes": result["final_params"]["local_changes"],
                "final_x": result["final_x"],
                "seed": 0,
                "note": "deterministic Anny parameter vector; re-run engine.fit with same targets",
            }
            summary = {
                "method": "C_staged",
                "iterations": result["iterations"],
                "all_pass": result["all_pass"],
                "passed": result["passed"],
                "errors_cm": result["errors_cm"],
                "elapsed_s": result["elapsed_s"],
                "geometry": result["geometry"],
                "contour_measurements_cm": result["contour_measurements_cm"],
                "finished_unix": time.time(),
            }
            bridge.complete(
                job_id=job_id,
                worker_id=settings.worker_id,
                payload={
                    "fitted_dimensions_cm": result["exact_measurements_cm"],
                    "fitting_errors_cm": result["errors_cm"],
                    "anny_parameters": anny_parameters,
                    "result_summary": summary,
                },
            )
            elapsed = round(time.monotonic() - started, 2)
            _log.info(
                "avatar fit succeeded (http) job=%s version=%s elapsed_s=%s",
                job_id,
                version_id,
                elapsed,
            )
            return FitOutcome(
                job_id=job_id, version_id=version_id, status="succeeded", elapsed_s=elapsed
            )
    except Exception as exc:  # noqa: BLE001 - fixed error code only
        if os.environ.get("AVATAR_WORKER_DEBUG"):
            import traceback

            traceback.print_exc()
        _log.error("avatar fit failed (http) job=%s error_class=%s", job_id, type(exc).__name__)
        try:
            bridge.fail(job_id=job_id, worker_id=settings.worker_id, error_code="internal_error")
        except Exception:  # noqa: BLE001
            _log.error("avatar fit job=%s could not be marked failed (http)", job_id)
        return FitOutcome(
            job_id=job_id,
            version_id=version_id,
            status="failed",
            error_code="internal_error",
            elapsed_s=round(time.monotonic() - started, 2),
        )


def run_worker(
    settings: WorkerSettings,
    *,
    once: bool = False,
    stop_event: threading.Event | None = None,
    bridge=None,
) -> list[FitOutcome]:
    """Run the claim→fit loop until stopped (or one job when `once`)."""
    engine.configure_runtime(torch_threads=settings.torch_threads)
    outcomes: list[FitOutcome] = []
    stop = stop_event or threading.Event()

    def _request_stop(signum, _frame) -> None:  # pragma: no cover - signal path
        stop.set()

    if threading.current_thread() is threading.main_thread():
        try:
            signal.signal(signal.SIGTERM, _request_stop)
            signal.signal(signal.SIGINT, _request_stop)
        except (ValueError, OSError):  # pragma: no cover
            pass

    if settings.transport == "http":
        if bridge is None:
            from app.avatar_worker.http_transport import HttpBridge

            assert settings.web_base_url and settings.worker_token
            bridge = HttpBridge(settings.web_base_url, settings.worker_token)
        while not stop.is_set():
            try:
                outcome = run_one_job_http(bridge, settings=settings)
            except Exception as exc:  # noqa: BLE001 - transient bridge outage should not crash loop
                _log.error("worker bridge loop error class=%s", type(exc).__name__)
                if once:
                    break
                stop.wait(settings.poll_interval_seconds)
                continue
            if outcome is not None:
                outcomes.append(outcome)
                if once:
                    break
                continue
            if once:
                break
            stop.wait(settings.poll_interval_seconds)
        return outcomes

    storage = _storage(settings)
    with connect(settings.database_url) as conn:
        while not stop.is_set():
            outcome = run_one_job(
                conn, dsn=settings.database_url, settings=settings, storage=storage
            )
            if outcome is not None:
                outcomes.append(outcome)
                if once:
                    break
                continue
            if once:
                break
            stop.wait(settings.poll_interval_seconds)
    return outcomes


def cli_settings_from_env() -> WorkerSettings:
    return load_worker_settings()


__all__ = ["FitOutcome", "Heartbeat", "run_one_job", "run_one_job_http", "run_worker"]
