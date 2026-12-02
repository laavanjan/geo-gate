"""The weekly tracker Lambda against an in-memory S3 that honours conditional writes."""

from __future__ import annotations

import json
import sqlite3
from io import BytesIO

import pytest

pytest.importorskip("boto3")
from botocore.exceptions import ClientError

GA4_CSV = (
    "Date,Landing page,Session source,Sessions,Engaged sessions,Key events\n"
    "20261120,/blog/a,chatgpt.com,12,8,1\n"
)


class MemoryS3:
    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = dict(objects or {})
        self.versions = dict.fromkeys(self.objects, 1)

    def _etag(self, key: str) -> str:
        return f'"v{self.versions[key]}"'

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.objects[Key]), "ETag": self._etag(Key)}

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **_):
        if IfNoneMatch == "*" and Key in self.objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        if IfMatch is not None and (Key not in self.objects or IfMatch != self._etag(Key)):
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.objects[Key] = Body
        self.versions[Key] = self.versions.get(Key, 0) + 1

    def list_objects_v2(self, Bucket, Prefix):
        return {"Contents": [{"Key": k} for k in sorted(self.objects) if k.startswith(Prefix)]}

    def download_fileobj(self, Bucket, Key, fh):
        fh.write(self.objects[Key])

    def copy_object(self, Bucket, Key, CopySource):
        self.put_object(Bucket, Key, self.objects[CopySource["Key"]])

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key)


@pytest.fixture
def lam(monkeypatch, root):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("GEO_GATE_PROVIDER", "none")
    monkeypatch.setenv("GEO_GATE_CONFIG", str(root / "config" / "tracker.yaml"))
    from geo_gate import aws_lambda

    return aws_lambda


def test_first_run_without_a_model_imports_ga4_and_writes_reports(lam, monkeypatch):
    s3 = MemoryS3({"ga4/week1.csv": GA4_CSV.encode()})
    monkeypatch.setattr(lam, "_s3", s3)

    summary = lam.tracker_handler({}, None)

    assert summary == {"run_id": None, "ga4_rows_imported": 1, "brand_rate": None}
    assert "ga4/week1.csv" not in s3.objects
    assert "ga4/imported/week1.csv" in s3.objects
    for key in ("geo_gate.db", "reports/latest.html", "reports/latest.md", "reports/latest.json"):
        assert key in s3.objects, key
    report = json.loads(s3.objects["reports/latest.json"])
    assert report["traffic"]["current"]["ai_sessions"] == 12


def test_bad_ga4_file_is_left_in_place(lam, monkeypatch):
    s3 = MemoryS3({"ga4/broken.csv": b"Foo,Bar\n1,2\n"})
    monkeypatch.setattr(lam, "_s3", s3)
    assert lam.tracker_handler({}, None)["ga4_rows_imported"] == 0
    assert "ga4/broken.csv" in s3.objects


def test_run_with_a_model_stores_the_run(lam, monkeypatch, tmp_path):
    from geo_gate import visibility

    monkeypatch.setenv("GEO_GATE_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    s3 = MemoryS3()
    monkeypatch.setattr(lam, "_s3", s3)

    def fake_run(config, store, limit=None):
        assert limit == 2
        run_id = store.start_run("claude-opus-5-5", config.brand.name)
        store.finish_run(run_id, prompts=2)
        return run_id

    monkeypatch.setattr(visibility, "run_tracker", fake_run)
    summary = lam.tracker_handler({"limit": 2}, None)
    assert summary["run_id"] == 1
    assert any(k.endswith("-run1.md") for k in s3.objects)

    db = tmp_path / "out.db"
    db.write_bytes(s3.objects["geo_gate.db"])
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT brand, prompts FROM runs").fetchone() == ("H2O.ai", 2)


def test_concurrent_change_is_not_overwritten(lam, monkeypatch):
    s3 = MemoryS3()
    monkeypatch.setattr(lam, "_s3", s3)
    lam.tracker_handler({}, None)  # creates geo_gate.db

    real_get = s3.get_object

    def get_then_someone_else_writes(Bucket, Key):
        result = real_get(Bucket, Key)
        if Key == "geo_gate.db":
            s3.versions[Key] += 1  # another run saved in between
        return result

    monkeypatch.setattr(s3, "get_object", get_then_someone_else_writes)
    with pytest.raises(RuntimeError, match="changed during this run"):
        lam.tracker_handler({}, None)


def test_report_page_renders_from_stored_data(lam, monkeypatch):
    s3 = MemoryS3({"ga4/week1.csv": GA4_CSV.encode()})
    monkeypatch.setattr(lam, "_s3", s3)
    lam.tracker_handler({}, None)
    s3.objects["reports/latest.html"] = b"stale page"  # the stored HTML is no longer used

    resp = lam.api_handler(
        {
            "rawPath": "/report",
            "requestContext": {"http": {"method": "GET"}},
            "headers": {},
            "body": None,
        },
        None,
    )

    assert resp["statusCode"] == 200
    assert "GEO weekly report" in resp["body"] and "stale page" not in resp["body"]
    csp = resp["headers"]["content-security-policy"]
    assert "style-src 'sha256-" in csp and "script-src" not in csp
