"""`geo-gate serve`: the same app over a real local socket, backed by a SQLite file."""

from __future__ import annotations

import json
import threading
import urllib.request
from urllib.error import HTTPError

import pytest

from geo_gate.server import LocalBackend, make_server
from geo_gate.store import Store


@pytest.fixture
def serve(tmp_path, root):
    servers = []

    def start(token=None, db=None):
        server = make_server(
            "127.0.0.1", 0, db or tmp_path / "geo.db", root / "config" / "tracker.yaml", token
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def request(url, method="GET", body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read().decode()
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode()


def test_page_health_and_public_check(serve):
    base = serve()
    status, headers, page = request(base + "/")
    assert status == 200 and "Is this draft ready to publish" in page
    assert "content-security-policy" in {k.lower() for k in headers}
    status, _, body = request(base + "/health")
    assert status == 200 and json.loads(body)["ok"] is True
    status, headers, body = request(base + "/api/try", "POST", {"content": "# Hi\n\nShort."})
    assert status == 200 and json.loads(body)["passed"] is False
    assert headers.get("x-request-id")


def test_report_comes_from_the_local_database(serve, tmp_path):
    base = serve()
    assert request(base + "/report.json")[0] == 404  # no database yet: nothing to show

    store = Store(tmp_path / "geo.db")
    store.upsert_ga4(
        [{"date": "2026-11-20", "page_path": "/a", "source": "chatgpt.com", "sessions": 7}]
    )
    store.close()
    status, _, body = request(base + "/report.json")
    assert status == 200 and json.loads(body)["traffic"]["pages"][0]["page_path"] == "/a"


def test_token_routes_follow_the_environment_token(serve):
    off = serve()
    assert request(off + "/check", "POST", {"content": "x"})[0] == 503
    on = serve(token="s3cret")
    assert request(on + "/check", "POST", {"content": "x"})[0] == 401
    auth = {"Authorization": "Bearer s3cret"}
    assert request(on + "/check", "POST", {"content": "# Hi\n\nx"}, auth)[0] == 200


def test_oversized_and_malformed_requests(serve, monkeypatch):
    import geo_gate.server as server_module

    monkeypatch.setattr(server_module, "MAX_BODY", 10)
    base = serve()
    status, _, _ = request(base + "/api/try", "POST", {"content": "x" * 100})
    assert status == 413


def test_tracker_needs_a_model_and_runs_one_at_a_time(tmp_path, root, monkeypatch):
    backend = LocalBackend(tmp_path / "geo.db", root / "config" / "tracker.yaml", "t")
    monkeypatch.setenv("GEO_GATE_PROVIDER", "none")
    from geo_gate.api import HTTPError as AppError

    with pytest.raises(AppError) as no_model:
        backend.start_tracker()
    assert no_model.value.status == 503

    monkeypatch.setenv("GEO_GATE_PROVIDER", "anthropic")
    release = threading.Event()
    ran = []

    def slow_run(self):
        ran.append(1)
        release.wait(5)
        self._tracker.release()

    monkeypatch.setattr(LocalBackend, "_run_tracker", slow_run)
    backend.start_tracker()
    with pytest.raises(AppError) as busy:
        backend.start_tracker()
    assert busy.value.status == 409
    release.set()


def test_tracker_thread_records_a_run(tmp_path, root, monkeypatch):
    import geo_gate.visibility as visibility

    calls = []
    monkeypatch.setattr(visibility, "run_tracker", lambda cfg, store: calls.append(cfg) or 1)
    backend = LocalBackend(tmp_path / "geo.db", root / "config" / "tracker.yaml")
    backend._tracker.acquire()
    backend._run_tracker()
    assert len(calls) == 1 and backend._tracker.acquire(blocking=False)


def test_tracker_thread_survives_failures(tmp_path, monkeypatch, caplog):
    backend = LocalBackend(tmp_path / "geo.db", tmp_path / "missing.yaml")
    backend._tracker.acquire()
    backend._run_tracker()  # the config file is missing: logged, lock released
    assert "tracker run failed" in caplog.text
    assert backend._tracker.acquire(blocking=False)
