"""The HTTP app on its own, with an in-memory backend: routes, auth, validation, headers."""

from __future__ import annotations

import json
import logging

import pytest

from geo_gate.api import OPENAPI, PUBLIC_MAX_BODY, App, HTTPError, Request


class MemoryBackend:
    def __init__(self, token="t0ken", report=None, html=None):
        self.token = token
        self.data = report
        self.html = html
        self.tracker_runs = 0
        self.model_enabled = False
        self.busy = False

    def api_token(self):
        return self.token

    def report(self):
        return self.data

    def report_html(self):
        return self.html

    def start_tracker(self):
        if self.busy:
            raise HTTPError(409, "A tracker run is already in progress.")
        self.tracker_runs += 1

    def enable_model(self):
        self.model_enabled = True


def call(app, method, path, body=None, token=None, raw=None, headers=None):
    h = dict(headers or {})
    if token:
        h["authorization"] = f"Bearer {token}"
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
    resp = app.handle(Request(method, path, h, data, request_id="req-1"))
    is_json = resp.content_type == "application/json"
    return resp, (json.loads(resp.body) if is_json else resp.body)


@pytest.fixture
def backend():
    return MemoryBackend()


@pytest.fixture
def app(backend):
    return App(backend)


def test_every_response_has_security_headers_and_a_request_id(app):
    resp, _ = call(app, "GET", "/health")
    h = resp.headers
    assert h["x-request-id"] == "req-1"
    assert h["x-content-type-options"] == "nosniff"
    assert h["cache-control"] == "no-store"
    assert "max-age" in h["strict-transport-security"]
    assert h["content-type"] == "application/json"


def test_health_reports_the_version(app):
    from geo_gate import __version__

    resp, body = call(app, "GET", "/health/")  # trailing slash is the same route
    assert resp.status == 200 and body == {"ok": True, "version": __version__}


def test_unknown_route_and_wrong_method(app):
    resp, body = call(app, "GET", "/nope")
    assert resp.status == 404 and "No route" in body["error"]
    resp, body = call(app, "DELETE", "/health")
    assert resp.status == 405 and resp.headers["allow"] == "GET"


def test_openapi_lists_every_route(app):
    resp, body = call(app, "GET", "/openapi.json")
    assert resp.status == 200 and body["openapi"].startswith("3.1")
    for path, methods in app.routes.items():
        assert path in OPENAPI["paths"], path
        for method in methods:
            assert method.lower() in OPENAPI["paths"][path], (path, method)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"content": 42}, "'content' must be a string"),
        ({"url": ["https://example.com"]}, "'url' must be a string"),
        ({"content": "# Hi", "format": "pdf"}, "'format' must be"),
        ({"content": "# Hi", "review_claims": "yes"}, "'review_claims' must be"),
        ([1, 2], "JSON object"),
        ({}, "exactly one"),
    ],
)
def test_bad_input_is_a_400_not_a_500(app, body, message):
    resp, out = call(app, "POST", "/api/try", body)
    assert resp.status == 400 and message in out["error"]


def test_non_utf8_and_non_json_bodies(app):
    assert call(app, "POST", "/api/try", raw=b"\xff\xfe")[0].status == 400
    assert call(app, "POST", "/api/try", raw=b"{not json")[0].status == 400


def test_public_try_never_enables_the_model(app, backend):
    resp, out = call(app, "POST", "/api/try", {"content": "# Hi\n\nText.", "review_claims": True})
    assert resp.status == 200 and "claim_review" not in out
    assert backend.model_enabled is False


def test_public_try_size_limit(app):
    resp, _ = call(app, "POST", "/api/try", {"content": "x" * PUBLIC_MAX_BODY})
    assert resp.status == 413


def test_token_routes(app, backend):
    body = {"content": "# Hi\n\nText."}
    resp, _ = call(app, "POST", "/check", body)
    assert resp.status == 401 and resp.headers["www-authenticate"] == "Bearer"
    assert call(app, "POST", "/check", body, token="wrong")[0].status == 401
    assert call(app, "POST", "/check", body, token="t0ken")[0].status == 200
    ok = call(app, "POST", "/check", body, headers={"x-api-key": "t0ken"})
    assert ok[0].status == 200


def test_token_routes_are_off_without_a_token():
    app = App(MemoryBackend(token=None))
    resp, out = call(app, "POST", "/check", {"content": "x"}, token="anything")
    assert resp.status == 503 and "no API token" in out["error"]


def test_private_check_can_enable_the_model(app, backend, monkeypatch):
    import geo_gate.service as service

    def fake_check_content(**kwargs):
        return {"use_llm": kwargs["use_llm"]}

    monkeypatch.setattr(service, "check_content", fake_check_content)
    _, out = call(app, "POST", "/check", {"content": "x", "review_claims": True}, "t0ken")
    assert out == {"use_llm": True} and backend.model_enabled


def test_track_starts_once_and_reports_conflicts(app, backend):
    resp, _ = call(app, "POST", "/track", token="t0ken")
    assert resp.status == 202 and backend.tracker_runs == 1
    backend.busy = True
    resp, out = call(app, "POST", "/track", token="t0ken")
    assert resp.status == 409 and "already" in out["error"]


def test_report_routes():
    empty = App(MemoryBackend())
    assert call(empty, "GET", "/report")[0].status == 404
    assert call(empty, "GET", "/report.json")[0].status == 404

    stored = App(MemoryBackend(html="<h1>old report</h1>"))
    resp, page = call(stored, "GET", "/report")
    assert resp.status == 200 and page == "<h1>old report</h1>"

    data = {"generated": "2026-12-01", "visibility": None, "traffic": None, "notice": None}
    live = App(MemoryBackend(report=data))
    resp, page = call(live, "GET", "/report")
    assert resp.status == 200 and "content-security-policy" in resp.headers
    resp, body = call(live, "GET", "/report.json")
    assert body == data


def test_unexpected_errors_are_hidden_and_logged_with_the_request_id(app, backend, caplog):
    def boom():
        raise RuntimeError("database password is hunter2")

    backend.report = boom
    with caplog.at_level(logging.INFO, logger="geo_gate.api"):
        resp, body = call(app, "GET", "/report.json")
    assert resp.status == 500
    assert body == {"error": "Internal error.", "request_id": "req-1"}
    assert "hunter2" not in resp.body
    failure = next(r for r in caplog.records if r.levelno == logging.ERROR)
    assert failure.request_id == "req-1" and failure.exc_info


def test_each_request_is_logged_with_structured_fields(app, caplog):
    with caplog.at_level(logging.INFO, logger="geo_gate.api"):
        call(app, "GET", "/health")
    record = caplog.records[-1]
    assert record.getMessage().startswith("GET /health -> 200")
    assert record.status == 200 and record.path == "/health" and record.request_id == "req-1"
    assert record.duration_ms >= 0
