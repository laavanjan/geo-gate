"""AWS Lambda entry points.

* ``api_handler``: Lambda function URL. Public ``GET /``, ``/report``, ``/report.json``
  and ``/health``; token-protected ``POST /check`` and ``POST /track``.
* ``tracker_handler``: runs weekly from EventBridge. Imports any GA4 CSVs dropped
  in ``s3://<bucket>/ga4/``, runs the visibility tracker, rebuilds the report and
  writes the SQLite file back to S3 with a conditional put so two runs never
  overwrite each other.
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

log = logging.getLogger()
log.setLevel(logging.INFO)

BUCKET = os.environ.get("DATA_BUCKET", "")
DB_KEY = os.environ.get("DB_KEY", "geo_gate.db")
CONFIG_KEY = os.environ.get("CONFIG_KEY", "config/tracker.yaml")
REPORT_PREFIX = os.environ.get("REPORT_PREFIX", "reports/")
GA4_PREFIX = os.environ.get("GA4_PREFIX", "ga4/")
KEY_PARAM = os.environ.get("ANTHROPIC_KEY_PARAM", "/geo-gate/anthropic-api-key")
TOKEN_PARAM = os.environ.get("API_TOKEN_PARAM", "/geo-gate/api-token")
TRACKER_FUNCTION = os.environ.get("TRACKER_FUNCTION", "")
MAX_BODY = 1_000_000
PUBLIC_MAX_BODY = 200_000

_s3 = boto3.client("s3")
_secrets: dict[str, str] = {}


# --------------------------------------------------------------------------- helpers


def _secret(name: str) -> str:
    if name not in _secrets:
        ssm = boto3.client("ssm")
        try:
            value = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
        except ClientError as exc:
            raise RuntimeError(f"SSM parameter {name} is missing or unreadable.") from exc
        _secrets[name] = value
    return _secrets[name]


def _load_api_key() -> None:
    """Load an Anthropic API key only when not using Claude Platform on AWS.

    On Claude Platform on AWS the Lambda role signs requests itself, so no key exists.
    """
    from .llm import provider

    if provider() == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ["ANTHROPIC_API_KEY"] = _secret(KEY_PARAM)


def _response(
    status: int, body: Any, content_type: str = "application/json", csp: str | None = None
) -> dict:
    text = body if isinstance(body, str) else json.dumps(body, default=str)
    headers = {
        "content-type": content_type,
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
    }
    if csp:
        headers["content-security-policy"] = csp
    return {"statusCode": status, "headers": headers, "body": text}


def _authorized(headers: dict[str, str]) -> bool:
    supplied = headers.get("x-api-key") or ""
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    if not supplied:
        return False
    return hmac.compare_digest(supplied.encode(), _secret(TOKEN_PARAM).encode())


def _get_object(key: str) -> tuple[bytes, str] | None:
    try:
        obj = _s3.get_object(Bucket=BUCKET, Key=key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise
    return obj["Body"].read(), obj["ETag"]


# --------------------------------------------------------------------------- API


def api_handler(event: dict, context: Any) -> dict:
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET").upper()
    path = (event.get("rawPath") or "/").rstrip("/") or "/"
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        if method == "GET" and path == "/health":
            return _response(200, {"ok": True})
        if method == "GET" and path == "/":
            from .web import CSP, PAGE

            return _response(200, PAGE, "text/html; charset=utf-8", csp=CSP)
        if method == "POST" and path == "/api/try":
            return _check(event, public=True)
        if method == "GET" and path == "/report":
            # Render from the stored data, so a redesign shows up on the next deploy
            # instead of after the next weekly run.
            data = _get_object(REPORT_PREFIX + "latest.json")
            if data:
                from .report import REPORT_CSP, to_html

                page = to_html(json.loads(data[0]))
                return _response(200, page, "text/html; charset=utf-8", csp=REPORT_CSP)
            found = _get_object(REPORT_PREFIX + "latest.html")
            if not found:
                return _response(404, "<p>No report yet. The first weekly run creates it.</p>",
                                 "text/html; charset=utf-8")
            return _response(200, found[0].decode("utf-8"), "text/html; charset=utf-8")
        if method == "GET" and path == "/report.json":
            found = _get_object(REPORT_PREFIX + "latest.json")
            return _response(200, found[0].decode("utf-8")) if found else \
                _response(404, {"error": "No report yet."})
        if method == "POST" and path in ("/check", "/track"):
            if not _authorized(headers):
                return _response(401, {"error": "Missing or wrong API token."})
            if path == "/track":
                boto3.client("lambda").invoke(FunctionName=TRACKER_FUNCTION,
                                              InvocationType="Event", Payload=b"{}")
                return _response(202, {"status": "Tracker run started; the report updates "
                                                 "when it finishes (about 2-5 minutes)."})
            return _check(event)
        return _response(404, {"error": f"No route for {method} {path}."})
    except Exception:  # noqa: BLE001 - never leak internals to the caller
        log.exception("request failed")
        return _response(500, {"error": "Internal error; see CloudWatch logs."})


def _check(event: dict, public: bool = False) -> dict:
    """Run a check. ``public`` is the open demo: rule checks only, smaller bodies."""
    from .fetch import FetchError
    from .service import check_content

    limit = PUBLIC_MAX_BODY if public else MAX_BODY
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8", errors="replace")
    if len(raw) > limit:
        return _response(413, {"error": f"Body is larger than {limit // 1000} KB."})
    try:
        body = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "Body must be JSON."})
    if not isinstance(body, dict):
        return _response(400, {"error": "Body must be a JSON object."})
    # The open demo never calls a model, so it cannot run up a bill.
    use_llm = bool(body.get("review_claims")) and not public
    if use_llm:
        _load_api_key()
    try:
        result = check_content(content=body.get("content"), url=body.get("url"),
                               fmt=body.get("format"), use_llm=use_llm)
    except FetchError as exc:
        return _response(422, {"error": str(exc)})
    except ValueError as exc:
        return _response(400, {"error": str(exc)})
    return _response(200, result)


# --------------------------------------------------------------------------- tracker


def tracker_handler(event: dict, context: Any) -> dict:
    from . import ga4
    from .llm import model_enabled
    from .report import build_report, to_html, to_markdown
    from .store import Store
    from .visibility import load_config, run_tracker

    _load_api_key()
    workdir = Path(tempfile.mkdtemp())
    db_path = workdir / "geo_gate.db"
    existing = _get_object(DB_KEY)
    etag = None
    if existing:
        db_path.write_bytes(existing[0])
        etag = existing[1]

    config_path = workdir / "tracker.yaml"
    override = _get_object(CONFIG_KEY)
    if override:
        config_path.write_bytes(override[0])
        log.info("using tracker config from s3://%s/%s", BUCKET, CONFIG_KEY)
    else:
        config_path = Path(os.environ.get("GEO_GATE_CONFIG", "config/tracker.yaml"))

    store = Store(db_path)
    run_id = None
    try:
        imported = _import_ga4(store, ga4)
        if model_enabled():
            limit = event.get("limit") if isinstance(event, dict) else None
            run_id = run_tracker(load_config(config_path), store, limit=limit)
        else:
            log.info("no model configured; skipping the tracker and rebuilding the report")
        data = build_report(store, notice=os.environ.get("REPORT_NOTICE"))
        data["home"] = "./"  # the report is served at /report, next to the Try-it page
    finally:
        store.close()

    put = {"Bucket": BUCKET, "Key": DB_KEY, "Body": db_path.read_bytes()}
    put.update({"IfMatch": etag} if etag else {"IfNoneMatch": "*"})
    try:
        _s3.put_object(**put)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("PreconditionFailed", "ConditionalRequestConflict"):
            raise RuntimeError("The database changed during this run; not overwriting it.") \
                from exc
        raise

    _s3.put_object(Bucket=BUCKET, Key=REPORT_PREFIX + "latest.html", Body=to_html(data).encode(),
                   ContentType="text/html; charset=utf-8")
    _s3.put_object(Bucket=BUCKET, Key=REPORT_PREFIX + "latest.md",
                   Body=to_markdown(data).encode(), ContentType="text/markdown; charset=utf-8")
    _s3.put_object(Bucket=BUCKET, Key=REPORT_PREFIX + "latest.json",
                   Body=json.dumps(data, default=str).encode(), ContentType="application/json")
    if run_id is not None:
        _s3.put_object(Bucket=BUCKET, Key=f"{REPORT_PREFIX}{data['generated']}-run{run_id}.md",
                       Body=to_markdown(data).encode(),
                       ContentType="text/markdown; charset=utf-8")
    summary = {"run_id": run_id, "ga4_rows_imported": imported,
               "brand_rate": (data["visibility"] or {}).get("brand_rate")}
    log.info("tracker finished: %s", summary)
    return summary


def _import_ga4(store, ga4) -> int:
    """Load GA4 CSVs uploaded to ga4/ and move them to ga4/imported/."""
    total = 0
    listing = _s3.list_objects_v2(Bucket=BUCKET, Prefix=GA4_PREFIX)
    for obj in listing.get("Contents", []):
        key = obj["Key"]
        if not key.lower().endswith(".csv") or key.startswith(GA4_PREFIX + "imported/"):
            continue
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
            _s3.download_fileobj(BUCKET, key, tmp)
        try:
            total += store.upsert_ga4(ga4.read_csv(tmp.name))
        except ValueError:
            log.exception("could not import %s; leaving it in place", key)
            continue
        finally:
            os.unlink(tmp.name)
        dest = GA4_PREFIX + "imported/" + key[len(GA4_PREFIX):]
        _s3.copy_object(Bucket=BUCKET, Key=dest, CopySource={"Bucket": BUCKET, "Key": key})
        _s3.delete_object(Bucket=BUCKET, Key=key)
        log.info("imported %s", key)
    return total
