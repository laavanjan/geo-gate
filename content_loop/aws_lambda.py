"""AWS Lambda entry point: weekly decay check against the content in an S3 bucket.

Layout in the bucket: ``content/`` (Markdown you manage), ``state/store.json`` (vector store),
``review/<date>/`` (one ``.patch`` and ``.review.md`` per decaying page). Nothing is ever written
to ``content/`` and nothing is published: a human reviews the patches.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any, Protocol

from .embeddings import make_embedder
from .gsc import Rows, SearchConsole, Window, parse_rows, rolling_windows
from .llm import AnthropicLLM
from .loop import ContentLoop, RefreshResult
from .report import build_run
from .serp import Serper
from .store import JsonStore

SECRET_NAMES = (
    "GSC_CLIENT_ID",
    "GSC_CLIENT_SECRET",
    "GSC_REFRESH_TOKEN",
    "SERPER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)


class Searcher(Protocol):
    def query(self, site: str, window: Window) -> Rows: ...


class DemoGsc:
    """Search Console stand-in fed from the invoke event. ``run`` asks for the current window
    first and the previous one second, so the first call returns ``current``."""

    def __init__(self, rows: dict[str, list[dict[str, Any]]]):
        self._rows, self._calls = rows, 0

    def query(self, site: str, window: Window) -> Rows:
        key = ("current", "previous")[self._calls % 2]
        self._calls += 1
        return parse_rows(self._rows[key])


class Bucket(Protocol):
    def list_keys(self, prefix: str) -> list[str]: ...
    def download(self, key: str, dest: Path) -> None: ...
    def upload(self, key: str, src: Path) -> None: ...
    def exists(self, key: str) -> bool: ...


class S3Bucket:
    def __init__(self, name: str, client: Any = None):
        if client is None:
            import boto3

            client = boto3.client("s3")
        self.name, self._s3 = name, client

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        for page in self._s3.get_paginator("list_objects_v2").paginate(
            Bucket=self.name, Prefix=prefix
        ):
            keys += [o["Key"] for o in page.get("Contents", [])]
        return keys

    def download(self, key: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._s3.download_file(self.name, key, str(dest))

    def upload(self, key: str, src: Path) -> None:
        self._s3.upload_file(str(src), self.name, key)

    def exists(self, key: str) -> bool:
        return bool(self.list_keys(key))


def load_secrets(prefix: str, ssm: Any = None) -> None:
    """Copy SSM parameters under ``prefix`` into the environment (names are upper-cased)."""
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm")
    resp = ssm.get_parameters_by_path(Path=prefix, WithDecryption=True)
    for p in resp.get("Parameters", []):
        name = p["Name"].rsplit("/", 1)[-1].upper().replace("-", "_")
        if name in SECRET_NAMES:
            os.environ.setdefault(name, p["Value"])


def run(
    bucket: Bucket,
    workdir: Path,
    event: dict[str, Any],
    today: dt.date | None = None,
    searcher: Searcher | None = None,
) -> dict[str, Any]:
    """Sync content down, run the loop, push the store, review files and run record up."""
    today = today or dt.datetime.now(dt.UTC).date()
    content_dir, store_path, out = workdir / "content", workdir / "store.json", workdir / "review"
    keys = [k for k in bucket.list_keys("content/") if k.endswith((".md", ".mdx", ".markdown"))]
    for key in keys:
        bucket.download(key, workdir / key)
    content_dir.mkdir(parents=True, exist_ok=True)
    if bucket.exists("state/store.json"):
        bucket.download("state/store.json", store_path)

    embedder = event.get("embedder") or os.environ.get("EMBEDDER", "openai")
    no_llm = bool(event.get("no_llm")) or not os.environ.get("ANTHROPIC_API_KEY")
    use_serp = bool(os.environ.get("SERPER_API_KEY")) and not event.get("no_serp")
    loop = ContentLoop(
        content_dir=content_dir,
        base_url=os.environ.get("BASE_URL", ""),
        store=JsonStore(store_path),
        embedder=make_embedder(embedder),
        serp=Serper() if use_serp else None,
        llm=None if no_llm else AnthropicLLM(),
        link_threshold=float(event.get("threshold") or os.environ.get("LINK_THRESHOLD", "0.78")),
        today=today,
    )
    demo = "gsc_rows" in event  # rows supplied in the event: a labelled demo, not Search Console
    site = "demo" if demo else os.environ.get("SITE", "")
    embedded = loop.index()
    results: list[RefreshResult] = []
    note = ""
    if event.get("mode") != "index" and site:
        gsc = searcher or (DemoGsc(event["gsc_rows"]) if demo else SearchConsole())
        cur_w, prev_w = rolling_windows(int(os.environ.get("WINDOW_DAYS", "30")), today)
        results = loop.refresh(gsc.query(site, cur_w), gsc.query(site, prev_w))
    elif event.get("mode") != "index":
        note = "SITE is not set: indexed only"
    agent = loop.agent()
    links = [
        s
        for url in loop.last_changed[:20]
        if (doc := loop.store.get(url))
        for s in agent.suggest(doc)
    ]

    out.mkdir(parents=True, exist_ok=True)
    reviews: list[dict[str, Any]] = []
    for r in results:
        if r.cannibalization:
            reviews.append({"url": r.finding.url, "merge": str(r.cannibalization)})
        elif r.review and r.source:
            (out / f"{r.source.stem}.review.md").write_text(r.review, "utf-8")
            (out / f"{r.source.stem}.patch").write_text(r.diff, "utf-8")
            reviews.append({"url": r.finding.url, "edits": len(r.edits)})
    for f in out.iterdir():
        bucket.upload(f"review/{today.isoformat()}/{f.name}", f)

    record = build_run(
        date=today.isoformat(),
        source="demo" if demo else "live",
        site=site,
        articles=len(keys),
        embedded=embedded,
        decaying=results,
        links=links,
        note=note,
    )
    run_file = workdir / "run.json"
    run_file.write_text(json.dumps(record), "utf-8")
    bucket.upload(f"runs/{today.isoformat()}.json", run_file)
    bucket.upload("runs/latest.json", run_file)
    loop.store.save()  # type: ignore[attr-defined]
    bucket.upload("state/store.json", store_path)
    summary: dict[str, Any] = {
        "articles": len(keys),
        "embedded": embedded,
        "reviews": reviews,
        "links": len(links),
    }
    if note:
        summary["note"] = note
    return summary


def handler(event: dict[str, Any] | None, context: object) -> dict[str, Any]:
    load_secrets(os.environ.get("SECRET_PREFIX", "/content-loop"))
    return run(S3Bucket(os.environ["BUCKET"]), Path("/tmp/work"), event or {})  # noqa: S108
