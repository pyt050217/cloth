"""HTTP bridge client for the independent Worker (Stage 20C-2 Phase 1, Option A).

The worker project on appdeploy has its own PostgreSQL and its own `$DATA_DIR`; it
cannot see the Web project's database or private uploads.  This transport calls the
Web app's service-token-protected internal API instead:

    POST {base}/api/internal/worker/jobs/claim?worker_id=...&max_attempts=...&reclaim_stale_seconds=...
    POST {base}/api/internal/worker/jobs/{id}/heartbeat   {"worker_id": ...}
    POST {base}/api/internal/worker/jobs/{id}/glb?worker_id=...   (raw GLB bytes)
    POST {base}/api/internal/worker/jobs/{id}/complete    {...fit result...}
    POST {base}/api/internal/worker/jobs/{id}/fail        {"worker_id": ..., "error_code": ...}

Authentication: `X-Worker-Token: <AVATAR_WORKER_TOKEN>`.  The token is never logged.
The worker never sends arbitrary file paths: the Web side computes the private storage
path from the job's user/avatar/version.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

DEFAULT_TIMEOUT = 30
GLB_TIMEOUT = 60


class BridgeError(RuntimeError):
    """Bridge call failed.  Message contains only a status/code, never the token."""


class HttpBridge:
    def __init__(self, base_url: str, token: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._base = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout

    # ---- low level ----

    def _request(
        self,
        method: str,
        path: str,
        *,
        data: bytes | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> tuple[int, bytes]:
        headers = {"X-Worker-Token": self._token, "Accept": "application/json"}
        body: bytes | None = data
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self._base + path, data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            payload = exc.read()[:300]
            code = ""
            try:
                parsed = json.loads(payload.decode("utf-8"))
                code = str(parsed.get("error", ""))
            except Exception:  # noqa: BLE001
                pass
            raise BridgeError(f"http_{exc.code}:{code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise BridgeError(f"network:{type(exc).__name__}") from None

    def _json(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        status, raw = self._request(method, path, **kwargs)
        if status not in (200, 201, 202):
            raise BridgeError(f"unexpected_status:{status}")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            raise BridgeError("bad_json") from None
        if not isinstance(parsed, dict):
            raise BridgeError("bad_json")
        return parsed

    # ---- API ----

    def health(self) -> dict[str, Any]:
        return self._json("GET", "/api/internal/worker/health")

    def claim(
        self,
        *,
        worker_id: str,
        max_attempts: int,
        reclaim_stale_seconds: int,
    ) -> dict[str, Any] | None:
        from urllib.parse import urlencode

        query = urlencode(
            {
                "worker_id": worker_id,
                "max_attempts": str(max_attempts),
                "reclaim_stale_seconds": str(reclaim_stale_seconds),
            }
        )
        data = self._json("POST", f"/api/internal/worker/jobs/claim?{query}")
        job = data.get("job")
        return job if isinstance(job, dict) else None

    def heartbeat(self, *, job_id: str, worker_id: str) -> bool:
        data = self._json(
            "POST",
            f"/api/internal/worker/jobs/{job_id}/heartbeat",
            json_body={"worker_id": worker_id},
        )
        return bool(data.get("ok"))

    def upload_glb(self, *, job_id: str, worker_id: str, glb: bytes) -> dict[str, Any]:
        from urllib.parse import urlencode

        query = urlencode({"worker_id": worker_id})
        status, raw = self._request(
            "POST",
            f"/api/internal/worker/jobs/{job_id}/glb?{query}",
            data=glb,
            timeout=GLB_TIMEOUT,
        )
        if status not in (200, 201):
            raise BridgeError(f"unexpected_status:{status}")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            raise BridgeError("bad_json") from None
        return parsed

    def complete(self, *, job_id: str, worker_id: str, payload: dict[str, Any]) -> None:
        body = {"worker_id": worker_id, **payload}
        self._json(
            "POST", f"/api/internal/worker/jobs/{job_id}/complete", json_body=body
        )

    def fail(
        self,
        *,
        job_id: str,
        worker_id: str,
        error_code: str,
        result_summary: dict[str, Any] | None = None,
    ) -> None:
        self._json(
            "POST",
            f"/api/internal/worker/jobs/{job_id}/fail",
            json_body={
                "worker_id": worker_id,
                "error_code": error_code,
                "result_summary": result_summary or {},
            },
        )


__all__ = ["BridgeError", "HttpBridge"]
