import datetime as dt
from pathlib import Path

from content_loop import aws_lambda
from content_loop.gsc import parse_rows

OLD = "# Chunking\n\nChunking splits documents so retrieval can find the right context for a question every time. In 2021, 63% of teams used it.\n"


class FakeBucket:
    def __init__(self, files):
        self.files, self.uploaded = files, {}

    def list_keys(self, prefix):
        return [k for k in {**self.files, **self.uploaded} if k.startswith(prefix)]

    def download(self, key, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text({**self.files, **self.uploaded}[key], "utf-8")

    def upload(self, key, src):
        self.uploaded[key] = Path(src).read_text("utf-8")

    def exists(self, key):
        return bool(self.list_keys(key))


class FakeGsc:
    def query(self, site, window):
        clicks, imps, pos = (100, 2000, 3.0) if window.end < dt.date(2026, 6, 1) else (40, 900, 6.0)
        return parse_rows(
            [{"keys": ["/chunking", "q"], "clicks": clicks, "impressions": imps, "position": pos}]
        )


def env(monkeypatch, **kw):
    for k in ("SITE", "SERPER_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EMBEDDER", "hashing")
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


def test_index_only_when_site_unset(tmp_path, monkeypatch):
    env(monkeypatch)
    b = FakeBucket({"content/chunking.md": OLD, "content/readme.txt": "x"})
    out = aws_lambda.run(b, tmp_path, {}, dt.date(2026, 6, 15))
    assert out["articles"] == 1 and out["embedded"] == 1 and "SITE" in out["note"]
    assert "state/store.json" in b.uploaded


def test_weekly_run_writes_reviews_and_reuses_store(tmp_path, monkeypatch):
    env(monkeypatch, SITE="sc-domain:x.com")
    b = FakeBucket({"content/chunking.md": OLD})
    out = aws_lambda.run(b, tmp_path / "a", {}, dt.date(2026, 6, 15), FakeGsc())
    assert out["reviews"][0]["url"] == "/chunking"
    assert any(k.startswith("review/2026-06-15/") and k.endswith(".review.md") for k in b.uploaded)
    again = aws_lambda.run(b, tmp_path / "b", {"mode": "index"}, dt.date(2026, 6, 22))
    assert again["embedded"] == 0  # store came back from the bucket


def test_load_secrets_maps_names(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)

    class Ssm:
        def get_parameters_by_path(self, **kw):
            assert kw["Path"] == "/content-loop" and kw["WithDecryption"]
            return {
                "Parameters": [
                    {"Name": "/content-loop/serper-api-key", "Value": "k"},
                    {"Name": "/content-loop/other", "Value": "no"},
                ]
            }

    aws_lambda.load_secrets("/content-loop", Ssm())
    import os

    assert os.environ["SERPER_API_KEY"] == "k" and "OTHER" not in os.environ
    monkeypatch.delenv("SERPER_API_KEY")
