import datetime as dt
import json

import pytest

from content_loop.cli import main
from content_loop.embeddings import HashingEmbedder
from content_loop.gsc import parse_rows
from content_loop.loop import ContentLoop, source_for_url
from content_loop.models import SerpResult
from content_loop.store import JsonStore

COMP_HTML = (
    "<h1>Guide</h1><p>Short definition of the topic.</p><h2>Pricing comparison</h2>"
    "<table><tr><td>a</td></tr></table>"
)
OLD = (
    "---\ntitle: Vector database guide\n---\n# Vector database guide\n\n"
    "A vector database stores embeddings for similarity search in retrieval augmented generation pipelines, "
    "and teams choose one carefully. In 2021, 63% of teams used one.\n\n## Overview\n\nText here.\n"
)
SIBLING = (
    "# RAG pipelines\n\nRetrieval augmented generation pipelines rely on a vector database for similarity "
    "search over embeddings, so choosing storage matters for answer quality and cost every time.\n"
)


class Serp:
    def search(self, query, num=5):
        return [SerpResult(i, "t", f"https://c{i}.example/p", "") for i in range(1, 4)]


def api(page, query, clicks, imps, pos):
    return {"keys": [page, query], "clicks": clicks, "impressions": imps, "position": pos}


@pytest.fixture
def site(tmp_path):
    (tmp_path / "vectors.md").write_text(OLD)
    (tmp_path / "rag.md").write_text(SIBLING)
    return tmp_path


def make_loop(site, **kw):
    return ContentLoop(
        content_dir=site,
        base_url="",
        store=JsonStore(),
        embedder=HashingEmbedder(),
        serp=Serp(),
        fetcher=lambda url: COMP_HTML,
        link_threshold=0.2,
        today=dt.date(2026, 6, 1),
        **kw,
    )


PREV = parse_rows([api("/vectors", "vector database", 100, 2000, 3.0)])
CUR = parse_rows([api("/vectors", "vector database", 40, 900, 6.0)])


def test_source_mapping(site):
    assert source_for_url("https://x.com/vectors/", site) == site / "vectors.md"
    assert source_for_url("/missing", site) is None


def test_refresh_drafts_diff_without_touching_files(site):
    loop = make_loop(site)
    loop.index()
    (res,) = loop.refresh(CUR, PREV)
    assert "Pricing comparison" in res.gaps.missing_subtopics
    assert res.gaps.outdated_facts
    assert "+## Pricing comparison" in res.diff
    assert "```diff" in res.review
    assert (site / "vectors.md").read_text() == OLD


def test_apply_triggers_linking_chain(site):
    loop = make_loop(site)
    loop.index()
    (res,) = loop.refresh(CUR, PREV, apply=True)
    assert "## Pricing comparison" in (site / "vectors.md").read_text()
    assert any(s.target_url == "/vectors" or s.source_url == "/vectors" for s in res.links)
    assert loop.store.get("/vectors").vector  # re-embedded


def test_cannibalization_recommends_merge_and_skips_refresh(site):
    (site / "vectors-2.md").write_text(OLD.replace("Overview", "Summary"))
    loop = make_loop(site, merge_threshold=0.8)
    loop.index()
    cur = parse_rows(
        [
            api("/vectors", "vector database", 40, 900, 6.0),
            api("/vectors-2", "vector database", 90, 1500, 4.0),
        ]
    )
    (res,) = loop.refresh(cur, PREV)
    assert res.cannibalization and res.cannibalization.keep == "/vectors-2"
    assert res.cannibalization.merge == "/vectors"
    assert not res.diff and (site / "vectors.md").read_text() == OLD


def test_no_local_source_is_reported(site):
    prev = parse_rows([api("/ghost", "q", 100, 2000, 3.0)])
    cur = parse_rows([api("/ghost", "q", 40, 900, 6.0)])
    (res,) = make_loop(site).refresh(cur, prev)
    assert "no local Markdown source" in res.note


def test_link_file_and_write(site):
    loop = make_loop(site)
    loop.index()
    new = site / "new-post.md"
    new.write_text(SIBLING.replace("RAG pipelines", "New post on RAG"))
    out = loop.link_file(new)
    assert out
    (site / "ignored.txt").write_text("x")
    written = loop.write_link_changes([s for s in out if s.direction == "inbound"])
    assert all(p.suffix == ".md" for p in written)


def test_cli_detect_and_link(site, tmp_path, capsys):
    p, c = tmp_path / "p.json", tmp_path / "c.json"
    p.write_text(json.dumps({"rows": [api("/a", "q", 100, 2000, 3.0)]}))
    c.write_text(json.dumps({"rows": [api("/a", "q", 40, 900, 6.0)]}))
    assert main(["detect", "--gsc-export", str(c), str(p), "--fail-on-decay"]) == 1
    assert "staleness" in capsys.readouterr().out
    store = tmp_path / "s.json"
    base = [
        "--content-dir",
        str(site),
        "--store",
        str(store),
        "--embedder",
        "hashing",
        "--no-llm",
        "--threshold",
        "0.2",
    ]
    assert main(["index", *base]) == 0
    assert main(["link", str(site / "rag.md"), *base]) == 0
    assert main(["refresh"]) == 2


def test_cli_refresh_end_to_end(site, tmp_path, monkeypatch, capsys):
    from content_loop import cli

    monkeypatch.setattr(cli, "Serper", lambda: Serp())
    p, c = tmp_path / "p.json", tmp_path / "c.json"
    p.write_text(json.dumps({"rows": [api("/vectors", "vector database", 100, 2000, 3.0)]}))
    c.write_text(json.dumps({"rows": [api("/vectors", "vector database", 40, 900, 6.0)]}))
    out = tmp_path / "review"
    args = [
        "refresh", "--gsc-export", str(c), str(p), "--live-serp", "--content-dir", str(site),
        "--store", str(tmp_path / "s.json"), "--embedder", "hashing", "--no-llm", "--out", str(out),
        "--threshold", "0.2",
    ]  # fmt: skip
    from content_loop import web

    monkeypatch.setattr(web, "fetch_html", lambda url: COMP_HTML)
    monkeypatch.setattr(
        "content_loop.cli.ContentLoop.__dataclass_fields__", ContentLoop.__dataclass_fields__
    )
    assert main(args) == 0
    assert (out / "vectors.review.md").exists(), capsys.readouterr().out
