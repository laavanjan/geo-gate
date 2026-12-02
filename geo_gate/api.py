"""The HTTP API, independent of where it runs.

``App.handle(Request) -> Response`` owns the routes, authentication, input validation,
security headers, logging and error handling. It knows nothing about AWS: a ``Backend``
supplies the API token, the stored report and the tracker trigger.

* ``aws_lambda.py`` adapts Lambda function URL events, with S3 and SSM behind it.
* ``server.py`` adapts the standard-library HTTP server, with a local SQLite file.

So the routes are tested once, here, and behave the same in production, in Docker and
on a laptop.
"""

from __future__ import annotations

import hmac
import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import __version__

log = logging.getLogger(__name__)

MAX_BODY = 1_000_000
PUBLIC_MAX_BODY = 200_000
FORMATS = ("markdown", "html")


class HTTPError(Exception):
    """Raised by a route or a backend to answer with a specific status and message."""

    def __init__(self, status: int, message: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = headers or {}


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: Mapping[str, str] = field(default_factory=dict)  # keys lower-cased
    body: bytes = b""
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)


@dataclass
class Response:
    status: int
    body: str
    content_type: str = "application/json"
    headers: dict[str, str] = field(default_factory=dict)

    @classmethod
    def json(cls, status: int, data: Any) -> Response:
        return cls(status, json.dumps(data, default=str))

    @classmethod
    def html(cls, status: int, text: str, csp: str | None = None) -> Response:
        headers = {"content-security-policy": csp} if csp else {}
        return cls(status, text, "text/html; charset=utf-8", headers)


class Backend(Protocol):
    """What the API needs from the place it is deployed."""

    def api_token(self) -> str | None:
        """The bearer token for POST /check and /track, or None to turn those routes off."""

    def report(self) -> dict[str, Any] | None:
        """The latest report data (``report.build_report`` output), or None if none yet."""

    def report_html(self) -> str | None:
        """A stored HTML report, used only when there is no report data."""

    def start_tracker(self) -> None:
        """Start a tracker run in the background; raise HTTPError if it cannot start."""

    def enable_model(self) -> None:
        """Make model credentials available before a claim review."""


def _security_headers(request_id: str) -> dict[str, str]:
    return {
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
        "strict-transport-security": "max-age=31536000; includeSubDomains",
        "cross-origin-opener-policy": "same-origin",
        "permissions-policy": "camera=(), microphone=(), geolocation=()",
        "x-request-id": request_id,
    }


Route = Callable[[Request], Response]


class App:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.routes: dict[str, dict[str, Route]] = {
            "/": {"GET": self._page},
            "/health": {"GET": self._health},
            "/openapi.json": {"GET": self._openapi},
            "/api/try": {"POST": self._try},
            "/report": {"GET": self._report_page},
            "/report.json": {"GET": self._report_json},
            "/check": {"POST": self._check_private},
            "/track": {"POST": self._track},
        }

    # ----------------------------------------------------------------- dispatch

    def handle(self, request: Request) -> Response:
        started = time.perf_counter()
        path = request.path.rstrip("/") or "/"
        method = request.method.upper()
        try:
            methods = self.routes.get(path)
            if methods is None:
                raise HTTPError(404, f"No route for {method} {path}.")
            route = methods.get(method)
            if route is None:
                allow = ", ".join(sorted(methods))
                raise HTTPError(405, f"{path} accepts {allow}.", {"allow": allow})
            response = route(request)
        except HTTPError as exc:
            response = Response.json(exc.status, {"error": exc.message})
            response.headers.update(exc.headers)
        except Exception:
            # Never leak internals to the caller; the request id finds the stack trace.
            log.exception("request failed", extra={"request_id": request.request_id})
            response = Response.json(
                500, {"error": "Internal error.", "request_id": request.request_id}
            )
        response.headers = {
            "content-type": response.content_type,
            **_security_headers(request.request_id),
            **response.headers,
        }
        elapsed = (time.perf_counter() - started) * 1000
        log.info(
            "%s %s -> %d in %.0f ms",
            method,
            path,
            response.status,
            elapsed,
            extra={
                "request_id": request.request_id,
                "method": method,
                "path": path,
                "status": response.status,
                "duration_ms": round(elapsed, 1),
            },
        )
        return response

    # ----------------------------------------------------------------- routes

    def _health(self, request: Request) -> Response:
        return Response.json(200, {"ok": True, "version": __version__})

    def _page(self, request: Request) -> Response:
        from .web import CSP, PAGE

        return Response.html(200, PAGE, CSP)

    def _openapi(self, request: Request) -> Response:
        return Response.json(200, OPENAPI)

    def _report_page(self, request: Request) -> Response:
        data = self.backend.report()
        if data is not None:
            # Render from the data on each request, so a redesign shows up on the next
            # deploy instead of after the next weekly run.
            from .report import REPORT_CSP, to_html

            return Response.html(200, to_html(data), REPORT_CSP)
        stored = self.backend.report_html()
        if stored is None:
            return Response.html(404, "<p>No report yet. The first tracker run creates it.</p>")
        return Response.html(200, stored)

    def _report_json(self, request: Request) -> Response:
        data = self.backend.report()
        if data is None:
            raise HTTPError(404, "No report yet.")
        return Response.json(200, data)

    def _try(self, request: Request) -> Response:
        return self._run_check(request, public=True)

    def _check_private(self, request: Request) -> Response:
        self._authorize(request)
        return self._run_check(request, public=False)

    def _track(self, request: Request) -> Response:
        self._authorize(request)
        self.backend.start_tracker()
        return Response.json(
            202,
            {
                "status": "Tracker run started; the report updates when it finishes "
                "(about 2-5 minutes)."
            },
        )

    # ----------------------------------------------------------------- helpers

    def _authorize(self, request: Request) -> None:
        expected = self.backend.api_token()
        if not expected:
            raise HTTPError(503, "Token routes are off: no API token is configured.")
        supplied = request.headers.get("x-api-key") or ""
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        # Constant-time comparison, so response timing says nothing about the token.
        if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPError(401, "Missing or wrong API token.", {"www-authenticate": "Bearer"})

    def _run_check(self, request: Request, public: bool) -> Response:
        """Run a check. ``public`` is the open demo: rule checks only, smaller bodies."""
        from .fetch import FetchError
        from .service import check_content

        body = _json_body(request, PUBLIC_MAX_BODY if public else MAX_BODY)
        content = _optional_str(body, "content")
        url = _optional_str(body, "url")
        fmt = _optional_str(body, "format")
        if fmt is not None and fmt not in FORMATS:
            raise HTTPError(400, "'format' must be 'markdown' or 'html'.")
        review = body.get("review_claims", False)
        if not isinstance(review, bool):
            raise HTTPError(400, "'review_claims' must be true or false.")
        # The open demo never calls a model, so it cannot run up a bill.
        use_llm = review and not public
        if use_llm:
            self.backend.enable_model()
        try:
            result = check_content(content=content, url=url, fmt=fmt, use_llm=use_llm)
        except FetchError as exc:
            raise HTTPError(422, str(exc)) from exc
        except ValueError as exc:
            raise HTTPError(400, str(exc)) from exc
        return Response.json(200, result)


def _json_body(request: Request, limit: int) -> dict[str, Any]:
    if len(request.body) > limit:
        raise HTTPError(413, f"Body is larger than {limit // 1000} KB.")
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPError(400, "Body must be JSON.") from exc
    if not isinstance(body, dict):
        raise HTTPError(400, "Body must be a JSON object.")
    return body


def _optional_str(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise HTTPError(400, f"'{key}' must be a string.")
    return value


# --------------------------------------------------------------------------- OpenAPI

_ERROR = {"$ref": "#/components/schemas/Error"}
_CHECK_REQUEST = {
    "type": "object",
    "description": "Exactly one of content or url.",
    "properties": {
        "content": {"type": "string", "description": "Markdown or HTML draft."},
        "url": {"type": "string", "format": "uri", "description": "A public page to fetch."},
        "format": {"type": "string", "enum": list(FORMATS)},
        "review_claims": {
            "type": "boolean",
            "default": False,
            "description": "Also run the Claude claim review (token route only).",
        },
    },
}


def _json(schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def _errors(*codes: int) -> dict[str, Any]:
    text = {
        400: "Bad input",
        401: "Missing or wrong token",
        404: "Not found",
        413: "Body too large",
        422: "URL could not be fetched or is not allowed",
        503: "Not configured",
    }
    return {str(c): _json(_ERROR, text[c]) for c in codes}


OPENAPI: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {
        "title": "geo-gate API",
        "version": __version__,
        "description": "Pre-publish content checks and the weekly AI-search visibility report.",
    },
    "components": {
        "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
        "schemas": {
            "Error": {
                "type": "object",
                "required": ["error"],
                "properties": {"error": {"type": "string"}, "request_id": {"type": "string"}},
            },
            "Finding": {
                "type": "object",
                "required": ["check", "severity", "message"],
                "properties": {
                    "check": {"type": "string", "examples": ["seo.title_length"]},
                    "severity": {"type": "string", "enum": ["error", "warn", "info"]},
                    "message": {"type": "string"},
                    "fix": {"type": "string"},
                    "line": {"type": ["integer", "null"]},
                },
            },
            "CheckResult": {
                "type": "object",
                "required": ["passed", "score", "findings"],
                "properties": {
                    "title": {"type": "string"},
                    "passed": {"type": "boolean"},
                    "score": {"type": "integer", "minimum": 0, "maximum": 100},
                    "word_count": {"type": "integer"},
                    "errors": {"type": "integer"},
                    "warnings": {"type": "integer"},
                    "suppressed": {"type": "integer"},
                    "source": {"type": "string"},
                    "findings": {
                        "type": "array",
                        "items": {"$ref": "#/components/schemas/Finding"},
                    },
                    "claim_review": {
                        "type": "object",
                        "properties": {
                            "summary": {"type": "string"},
                            "error": {"type": ["string", "null"]},
                        },
                    },
                },
            },
            "CheckRequest": _CHECK_REQUEST,
        },
    },
    "paths": {
        "/": {"get": {"summary": "Try-it page", "responses": {"200": {"description": "HTML"}}}},
        "/health": {
            "get": {
                "summary": "Liveness",
                "responses": {"200": _json({"type": "object"}, "Up, with the version")},
            }
        },
        "/openapi.json": {
            "get": {"summary": "This document", "responses": {"200": {"description": "JSON"}}}
        },
        "/api/try": {
            "post": {
                "summary": "Public check: rule checks only, never calls a model, 200 KB max",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/CheckRequest"}
                        }
                    },
                },
                "responses": {
                    "200": _json({"$ref": "#/components/schemas/CheckResult"}, "Result"),
                    **_errors(400, 413, 422),
                },
            }
        },
        "/report": {
            "get": {
                "summary": "Latest weekly report as HTML",
                "responses": {"200": {"description": "HTML"}, "404": {"description": "None yet"}},
            }
        },
        "/report.json": {
            "get": {
                "summary": "Latest weekly report as JSON",
                "responses": {"200": _json({"type": "object"}, "Report"), **_errors(404)},
            }
        },
        "/check": {
            "post": {
                "summary": "Check a draft or URL, optionally with the Claude claim review",
                "security": [{"bearer": []}],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/CheckRequest"}
                        }
                    },
                },
                "responses": {
                    "200": _json({"$ref": "#/components/schemas/CheckResult"}, "Result"),
                    **_errors(400, 401, 413, 422, 503),
                },
            }
        },
        "/track": {
            "post": {
                "summary": "Start a tracker run in the background",
                "security": [{"bearer": []}],
                "responses": {
                    "202": _json({"type": "object"}, "Started"),
                    "409": _json(_ERROR, "A run is already in progress"),
                    **_errors(401, 503),
                },
            }
        },
    },
}
