"""Minimal HTTP health endpoint for the worker project.

The appdeploy platform sends an HTTP healthcheck to `$PORT` within 60 seconds of
startup.  A pure worker has no business HTTP API, so this serves only
`GET /health` (and `/api/health`) with a fixed 200 JSON body, on 0.0.0.0:$PORT.
The worker loop runs in a background thread of the same process.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

ALLOWED_PATHS = ("/health", "/api/health")


class _Handler(BaseHTTPRequestHandler):
    server_version = "avatar-worker"
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] not in ALLOWED_PATHS:
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps({"status": "ok", "role": "avatar-worker"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:  # noqa: N802
        self.send_response(200 if self.path.split("?", 1)[0] in ALLOWED_PATHS else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # do not log request lines (no path/headers in logs)


def start_health_server(port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
    thread = threading.Thread(target=server.serve_forever, name="avatar-worker-health", daemon=True)
    thread.start()
    return server


__all__ = ["start_health_server"]
