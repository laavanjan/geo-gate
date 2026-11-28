import json
from io import BytesIO

import pytest

from geo_gate import cli
from geo_gate.fetch import FetchError, fetch
from geo_gate.service import check_content


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost:8080/", "http://169.254.169.254/latest/meta-data",
    "http://10.0.0.5/", "file:///etc/passwd", "ftp://example.com/",
])
def test_fetch_refuses_non_public(url):
    with pytest.raises(FetchError):
        fetch(url)


def test_check_content_needs_one_input():
    with pytest.raises(ValueError):
        check_content()
    with pytest.raises(ValueError):
        check_content(content="x", url="https://example.com")


def test_llm_failure_keeps_rule_results():
    class Broken:
        model = "m"

        def json(self, *a, **k):
            from geo_gate.llm import LLMError
            raise LLMError("no key")

    result = check_content(content="# Title\n\nBody", use_llm=True, llm=Broken())
    assert result["claim_review"]["error"] == "no key"
    assert result["findings"]


def test_cli_exit_codes(root, capsys):
    assert cli.main(["check", str(root / "content" / "sovereign-ai-guide.md")]) == 0
    assert cli.main(["check", str(root / "examples" / "bad-draft.md")]) == 1
    assert cli.main(["check", "--json", str(root / "content" / "sovereign-ai-guide.md")]) == 0
    out = capsys.readouterr().out
    assert '"passed": true' in out


# --------------------------------------------------------------------------- Lambda API

pytest.importorskip("boto3")


class FakeS3:
    def __init__(self, objects):
        self.objects = objects

    def get_object(self, Bucket, Key):
        from botocore.exceptions import ClientError

        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.objects[Key]), "ETag": '"e1"'}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    from geo_gate import aws_lambda

    monkeypatch.setattr(aws_lambda, "_s3", FakeS3({"reports/latest.html": b"<h1>r</h1>"}))
    monkeypatch.setattr(aws_lambda, "_secret", lambda name: "secret-token")
    return aws_lambda


def event(method, path, body=None, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return {"rawPath": path, "requestContext": {"http": {"method": method}},
            "headers": headers, "body": json.dumps(body) if body is not None else None}


def test_api_public_routes(api):
    assert api.api_handler(event("GET", "/health"), None)["statusCode"] == 200
    page = api.api_handler(event("GET", "/"), None)
    assert page["statusCode"] == 200 and "text/html" in page["headers"]["content-type"]
    assert api.api_handler(event("GET", "/report.json"), None)["statusCode"] == 404
    assert api.api_handler(event("DELETE", "/x"), None)["statusCode"] == 404


def test_api_check_requires_token(api):
    body = {"content": "# Hi\n\ntext"}
    assert api.api_handler(event("POST", "/check", body), None)["statusCode"] == 401
    assert api.api_handler(event("POST", "/check", body, "wrong"), None)["statusCode"] == 401
    ok = api.api_handler(event("POST", "/check", body, "secret-token"), None)
    assert ok["statusCode"] == 200
    assert json.loads(ok["body"])["passed"] is False


def test_api_track_starts_the_tracker_in_the_background(api, monkeypatch):
    calls = []

    class FakeLambda:
        def invoke(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(api, "TRACKER_FUNCTION", "tracker-fn")
    monkeypatch.setattr(api.boto3, "client", lambda name: FakeLambda())
    assert api.api_handler(event("POST", "/track"), None)["statusCode"] == 401
    resp = api.api_handler(event("POST", "/track", token="secret-token"), None)
    assert resp["statusCode"] == 202
    assert calls == [{"FunctionName": "tracker-fn", "InvocationType": "Event", "Payload": b"{}"}]


def test_api_hides_internal_errors(api, monkeypatch):
    def boom(key):
        raise RuntimeError("bucket exploded")

    monkeypatch.setattr(api, "_get_object", boom)
    resp = api.api_handler(event("GET", "/report"), None)
    assert resp["statusCode"] == 500
    assert "exploded" not in resp["body"]


def test_api_accepts_x_api_key_and_base64_bodies(api):
    import base64

    ev = event("POST", "/check")
    ev["headers"] = {"X-Api-Key": "secret-token"}
    ev["body"] = base64.b64encode(json.dumps({"content": "# Hi\n\ntext"}).encode()).decode()
    ev["isBase64Encoded"] = True
    assert api.api_handler(ev, None)["statusCode"] == 200


def test_api_check_bad_input(api):
    bad = event("POST", "/check", None, "secret-token")
    bad["body"] = "not json"
    assert api.api_handler(bad, None)["statusCode"] == 400
    ssrf = api.api_handler(event("POST", "/check", {"url": "http://169.254.169.254/"},
                                 "secret-token"), None)
    assert ssrf["statusCode"] == 422
