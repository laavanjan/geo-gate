"""AWS Lambda entry points.

* ``api_handler``: the Lambda function URL. It turns the event into an ``api.Request``,
  lets ``api.App`` answer it, and turns the ``api.Response`` back into the shape the
  function URL expects. ``S3Backend`` supplies the token (SSM), the report (S3) and the
  tracker trigger (an async Lambda invoke).
* ``tracker_handler``: runs weekly from EventBridge. Imports any GA4 CSVs dropped
  in ``s3://<bucket>/ga4/``, runs the visibility tracker, rebuilds the report and
  writes the SQLite file back to S3 with a conditional put so two runs never
  overwrite each other.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import tempfile
import uuid
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

import boto3
from botocore.exceptions import ClientError

from .api import MAX_BODY, PUBLIC_MAX_BODY, App, Request

if TYPE_CHECKING:
    from .store import Store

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

__all__ = ["MAX_BODY", "PUBLIC_MAX_BODY", "S3Backend", "api_handler", "tracker_handler"]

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


def _get_object(key: str) -> tuple[bytes, str] | None:
    try:
        obj = _s3.get_object(Bucket=BUCKET, Key=key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise
    return obj["Body"].read(), obj["ETag"]


# --------------------------------------------------------------------------- API


class S3Backend:
    """The API's view of the AWS deployment. Looks names up at call time, so tests can
    replace the module-level helpers."""

    def api_token(self) -> str | None:
        return _secret(TOKEN_PARAM)

    def report(self) -> dict[str, Any] | None:
        found = _get_object(REPORT_PREFIX + "latest.json")
        if not found:
            return None
        data: dict[str, Any] = json.loads(found[0])
        return data

    def report_html(self) -> str | None:
        found = _get_object(REPORT_PREFIX + "latest.html")
        return found[0].decode("utf-8") if found else None

    def start_tracker(self) -> None:
        boto3.client("lambda").invoke(
            FunctionName=TRACKER_FUNCTION, InvocationType="Event", Payload=b"{}"
        )

    def enable_model(self) -> None:
        _load_api_key()


def _to_request(event: dict[str, Any], context: Any) -> Request:
    http = event.get("requestContext", {}).get("http", {})
    raw = event.get("body") or ""
    body = raw.encode("utf-8")
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            body = b"\x00"  # not base64: the app answers 400 "Body must be JSON."
    request_id = getattr(context, "aws_request_id", None) or uuid.uuid4().hex
    return Request(
        method=http.get("method", "GET"),
        path=event.get("rawPath") or "/",
        headers={k.lower(): v for k, v in (event.get("headers") or {}).items()},
        body=body,
        request_id=request_id,
    )


def api_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    response = App(S3Backend()).handle(_to_request(event, context))
    return {"statusCode": response.status, "headers": response.headers, "body": response.body}


# --------------------------------------------------------------------------- tracker


def tracker_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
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
            raise RuntimeError("The database changed during this run; not overwriting it.") from exc
        raise

    _s3.put_object(
        Bucket=BUCKET,
        Key=REPORT_PREFIX + "latest.html",
        Body=to_html(data).encode(),
        ContentType="text/html; charset=utf-8",
    )
    _s3.put_object(
        Bucket=BUCKET,
        Key=REPORT_PREFIX + "latest.md",
        Body=to_markdown(data).encode(),
        ContentType="text/markdown; charset=utf-8",
    )
    _s3.put_object(
        Bucket=BUCKET,
        Key=REPORT_PREFIX + "latest.json",
        Body=json.dumps(data, default=str).encode(),
        ContentType="application/json",
    )
    if run_id is not None:
        _s3.put_object(
            Bucket=BUCKET,
            Key=f"{REPORT_PREFIX}{data['generated']}-run{run_id}.md",
            Body=to_markdown(data).encode(),
            ContentType="text/markdown; charset=utf-8",
        )
    summary = {
        "run_id": run_id,
        "ga4_rows_imported": imported,
        "brand_rate": (data["visibility"] or {}).get("brand_rate"),
    }
    log.info("tracker finished: %s", summary)
    _emit_metrics(data)
    return summary


def _emit_metrics(data: dict[str, Any]) -> None:
    """Publish the run's headline numbers as CloudWatch metrics (namespace ``geo-gate``).

    Uses the Embedded Metric Format: one JSON line on stdout, which CloudWatch Logs turns
    into metrics. No SDK call, no extra IAM permission, nothing to batch or retry.
    """
    import time

    v = data.get("visibility")
    if not v:
        return
    run = v["run"]
    values = {
        "BrandMentionRate": (v["brand_rate"], "Percent"),
        "BrandCitations": (v["brand_cited"], "Count"),
        "AnswersCollected": (v["answered"], "Count"),
        "PromptErrors": (run.get("errors") or 0, "Count"),
        "RunCostUSD": (v["cost_usd"], "None"),
    }
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": "geo-gate",
                    "Dimensions": [["Brand"]],
                    "Metrics": [{"Name": k, "Unit": unit} for k, (_, unit) in values.items()],
                }
            ],
        },
        "Brand": v["brand"],
        **{k: value for k, (value, _) in values.items()},
    }
    print(json.dumps(line), flush=True)  # noqa: T201 - EMF is read from stdout


def _import_ga4(store: Store, ga4: ModuleType) -> int:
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
        dest = GA4_PREFIX + "imported/" + key[len(GA4_PREFIX) :]
        _s3.copy_object(Bucket=BUCKET, Key=dest, CopySource={"Bucket": BUCKET, "Key": key})
        _s3.delete_object(Bucket=BUCKET, Key=key)
        log.info("imported %s", key)
    return total
