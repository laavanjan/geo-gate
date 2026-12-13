import datetime as dt
import json

from content_loop import aws_lambda, dashboard
from content_loop.dashboard import handle, render, session_value
from tests.test_aws_lambda import OLD, FakeBucket, env

RUN = {
    "date": "2026-06-15",
    "source": "demo",
    "site": "demo",
    "articles": 4,
    "embedded": 4,
    "note": "",
    "error": "",
    "decaying": [
        {
            "url": "/chunking",
            "kind": "staleness",
            "reason": "impressions -55%",
            "current": {"clicks": 40, "impressions": 900, "position": 6.0, "ctr": 0.04},
            "previous": {"clicks": 100, "impressions": 2000, "position": 3.0, "ctr": 0.05},
            "queries": [
                {
                    "query": "<script>alert(1)</script>",
                    "previous": {"clicks": 100, "position": 3.0},
                    "current": {"clicks": 40, "position": 6.0},
                }
            ],
            "missing_subtopics": ["Pricing"],
            "outdated_facts": [{"text": "In 2021, 63%", "reason": "statistic dated 2021"}],
            "format_mismatches": [],
            "edits": [{"kind": "insert_after", "anchor": "", "note": "missing subtopic"}],
            "skipped_edits": 0,
            "diff": "--- a/x\n+++ b/x\n-old <b>\n+new",
            "note": "",
            "merge": "",
        }
    ],
    "links": [
        {
            "direction": "outbound",
            "source": "/a",
            "target": "/b",
            "anchor": "vector database",
            "before": "x",
            "after": "A [vector database](/b) here",
            "score": 0.81,
        }
    ],
}


class NoSuchKey(Exception):
    pass


class Runs:
    def __init__(self, run=RUN):
        self.run = run

    def get(self, name):
        return self.run

    def dates(self):
        return ["2026-06-15"]


def ev(token=None, cookie=None, path="/", method="GET", **q):
    out = {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "queryStringParameters": {**q},
    }
    if token:
        out["queryStringParameters"]["token"] = token
    if cookie:
        out["cookies"] = [f"cl_session={cookie}"]
    return out


def test_requires_token_configured_and_valid():
    assert handle(ev(), None, Runs())["statusCode"] == 503
    assert handle(ev(), "s3cret", Runs())["statusCode"] == 401
    assert handle(ev(cookie="wrong"), "s3cret", Runs())["statusCode"] == 401
    assert handle(ev(method="POST"), "s3cret", Runs())["statusCode"] == 405


def test_token_sets_cookie_and_redirects_without_token():
    r = handle(ev(token="s3cret"), "s3cret", Runs())
    assert r["statusCode"] == 302 and r["headers"]["location"] == "/"
    assert "HttpOnly" in r["cookies"][0] and "s3cret" not in r["cookies"][0]
    assert handle(ev(token="nope"), "s3cret", Runs())["statusCode"] == 401


def test_signed_in_renders_page_with_security_headers():
    r = handle(ev(cookie=session_value("s3cret")), "s3cret", Runs())
    assert r["statusCode"] == 200
    assert "default-src 'none'" in r["headers"]["content-security-policy"]
    assert "Demo data" in r["body"] and "/chunking" in r["body"]
    assert "<mark>vector database</mark>" in r["body"]


def test_untrusted_text_is_escaped():
    body = render(RUN, ["2026-06-15"])
    assert "<script>alert" not in body and "&lt;script&gt;" in body
    assert "-old &lt;b&gt;" in body


def test_bad_run_id_and_empty_state():
    cookie = session_value("t")
    assert handle(ev(cookie=cookie, run="../../etc"), "t", Runs())["statusCode"] == 400
    assert "No runs yet" in handle(ev(cookie=cookie), "t", Runs(None))["body"]
    api = handle(ev(cookie=cookie, path="/api/latest"), "t", Runs())
    assert json.loads(api["body"])["site"] == "demo"


def test_error_and_note_banners():
    body = render({**RUN, "error": "boom", "note": "SITE is not set"}, [])
    assert "Last run failed: boom" in body and "SITE is not set" in body


def test_demo_run_record_round_trips_through_dashboard(tmp_path, monkeypatch):
    env(monkeypatch)
    b = FakeBucket(
        {
            "content/chunking.md": OLD,
            "content/vectors.md": "# Vector database\n\nA vector database stores embeddings for similarity search in retrieval pipelines and makes chunking choices matter a lot.\n",
        }
    )
    rows = {
        "previous": [
            {"keys": ["/chunking", "q"], "clicks": 100, "impressions": 2000, "position": 3.0}
        ],
        "current": [
            {"keys": ["/chunking", "q"], "clicks": 40, "impressions": 900, "position": 6.0}
        ],
    }
    aws_lambda.run(b, tmp_path, {"gsc_rows": rows, "threshold": 0.1}, dt.date(2026, 6, 15))
    record = json.loads(b.uploaded["runs/latest.json"])
    assert record["source"] == "demo" and record["decaying"][0]["url"] == "/chunking"
    assert "runs/2026-06-15.json" in b.uploaded
    page = render(record, ["2026-06-15"])
    assert "Demo data" in page and "statistic dated 2021" in page


def test_s3_runs_reads_and_lists():
    class Body:
        def read(self):
            return json.dumps({"date": "2026-06-15"}).encode()

    class Paginator:
        def paginate(self, **kw):
            return [
                {
                    "Contents": [
                        {"Key": "runs/latest.json"},
                        {"Key": "runs/2026-06-08.json"},
                        {"Key": "runs/2026-06-15.json"},
                    ]
                }
            ]

    class S3:
        class exceptions:
            NoSuchKey = NoSuchKey

        def get_object(self, Bucket, Key):
            if "missing" in Key:
                raise NoSuchKey
            return {"Body": Body()}

        def get_paginator(self, name):
            return Paginator()

    runs = dashboard.S3Runs("b", S3())
    assert runs.get("latest") == {"date": "2026-06-15"}
    assert runs.get("missing") is None
    assert runs.dates() == ["2026-06-15", "2026-06-08"]


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("DASHBOARD_TOKEN", "abc")
    assert dashboard._token() == "abc"
