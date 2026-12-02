"""Serve the API locally: ``geo-gate serve`` (also what the Docker image runs).

Same routes as the AWS deployment (see ``api.py``), backed by local files instead of
S3 and SSM:

* the report is built from the SQLite database on every request;
* the token for POST /check and /track comes from ``GEO_GATE_API_TOKEN`` (unset turns
  those routes off);
* POST /track runs the tracker in a background thread, one run at a time.

Uses only the standard library's threaded HTTP server: fine for a team tool or a demo.
Put a reverse proxy in front of it for anything public.
"""

from __future__ import annotations

import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import __version__
from .api import MAX_BODY, App, HTTPError, Request, Response

log = logging.getLogger(__name__)
DRAIN_LIMIT = 4  # read and drop bodies up to 4x MAX_BODY before refusing them


class LocalBackend:
    def __init__(self, db: str | Path, config: str | Path, token: str | None = None) -> None:
        self.db = Path(db)
        self.config = Path(config)
        self.token = token
        self._tracker = threading.Lock()

    def api_token(self) -> str | None:
        return self.token

    def report(self) -> dict[str, Any] | None:
        if not self.db.exists():
            return None
        from .report import build_report
        from .store import Store

        store = Store(self.db)
        try:
            data = build_report(store, notice=os.environ.get("REPORT_NOTICE"))
        finally:
            store.close()
        data["home"] = "./"
        return data

    def report_html(self) -> str | None:
        return None

    def start_tracker(self) -> None:
        from .llm import model_enabled

        if not model_enabled():
            raise HTTPError(503, "No model is configured (GEO_GATE_PROVIDER=none).")
        if not self._tracker.acquire(blocking=False):
            raise HTTPError(409, "A tracker run is already in progress.")
        threading.Thread(target=self._run_tracker, name="tracker", daemon=True).start()

    def _run_tracker(self) -> None:
        from .store import Store
        from .visibility import load_config, run_tracker

        try:
            store = Store(self.db)
            try:
                run_id = run_tracker(load_config(self.config), store)
                log.info("tracker run %s finished", run_id)
            finally:
                store.close()
        except Exception:
            log.exception("tracker run failed")
        finally:
            self._tracker.release()

    def enable_model(self) -> None:
        """Credentials come from the environment (ANTHROPIC_API_KEY or AWS)."""


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"geo-gate/{__version__}"
        protocol_version = "HTTP/1.1"

        def version_string(self) -> str:
            return self.server_version  # no Python version in the Server header

        def _dispatch(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length < 0:
                    raise ValueError
            except ValueError:
                self.close_connection = True
                self._send(Response.json(400, {"error": "Bad Content-Length."}))
                return
            if length > MAX_BODY:
                # Read and drop a moderately large body so the client gets the 413 instead
                # of a connection reset; for a huge one, just answer and hang up.
                remaining = length if length <= DRAIN_LIMIT * MAX_BODY else 0
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                self.close_connection = True
                self._send(Response.json(413, {"error": "Body too large."}))
                return
            body = self.rfile.read(length) if length else b""
            request = Request(
                method=self.command,
                path=urlsplit(self.path).path,
                headers={k.lower(): v for k, v in self.headers.items()},
                body=body,
            )
            self._send(app.handle(request))

        def _send(self, response: Response) -> None:
            data = response.body.encode("utf-8")
            self.send_response(response.status)
            headers = {"content-type": response.content_type, **response.headers}
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _dispatch

        def log_message(self, format: str, *args: Any) -> None:
            """The app logs every request with its id; skip the stdlib access log."""

    return Handler


def make_server(
    host: str, port: int, db: str | Path, config: str | Path, token: str | None = None
) -> ThreadingHTTPServer:
    app = App(LocalBackend(db, config, token))
    server = ThreadingHTTPServer((host, port), make_handler(app))
    server.daemon_threads = True
    return server


def serve(host: str, port: int, db: str | Path, config: str | Path) -> None:
    token = os.environ.get("GEO_GATE_API_TOKEN") or None
    server = make_server(host, port, db, config, token)
    shown = "localhost" if host in ("0.0.0.0", "::", "") else host  # noqa: S104 - display only
    log.warning(
        "geo-gate %s serving on http://%s:%d/ (token routes %s)",
        __version__,
        shown,
        server.server_address[1],
        "on" if token else "off: set GEO_GATE_API_TOKEN",
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
