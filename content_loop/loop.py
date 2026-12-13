"""The closed loop: refresh agent -> (cannibalization guardrail) -> linking agent."""

from __future__ import annotations

import datetime as dt
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .draft import apply_edits, propose_edits, review_markdown, unified_diff
from .embeddings import Embedder, cosine
from .gaps import analyze
from .gsc import DecayThresholds, Rows, detect_decay
from .indexer import (
    docs_from_markdown_dir,
    index_docs,
    keywords_from,
    parse_front_matter,
    slug_for,
)
from .linking import DEFAULT_THRESHOLD, LinkAgent, apply_suggestions
from .llm import LLM
from .models import DecayFinding, Edit, GapReport, LinkSuggestion, Page
from .serp import SerpProvider
from .store import Doc, VectorStore
from .web import Fetcher, fetch_html, markdown_to_page, scrape

MERGE_SIMILARITY = 0.85


@dataclass
class CannibalizationWarning:
    keep: str
    merge: str
    query: str
    similarity: float

    def __str__(self) -> str:
        return (
            f"Merge {self.merge} into {self.keep} (301 redirect) instead of refreshing both: "
            f"both rank for '{self.query}' and overlap {self.similarity:.0%}."
        )


@dataclass
class RefreshResult:
    finding: DecayFinding
    source: Path | None = None
    gaps: GapReport = field(default_factory=GapReport)
    edits: list[Edit] = field(default_factory=list)
    skipped: list[tuple[Edit, str]] = field(default_factory=list)
    diff: str = ""
    review: str = ""
    cannibalization: CannibalizationWarning | None = None
    links: list[LinkSuggestion] = field(default_factory=list)
    note: str = ""


def find_cannibalization(
    finding: DecayFinding,
    current: Rows,
    store: VectorStore,
    threshold: float = MERGE_SIMILARITY,
) -> CannibalizationWarning | None:
    """Two indexed URLs that rank for the same declining query and overlap semantically."""
    me = store.get(finding.url)
    if me is None or not me.vector:
        return None
    for qc in finding.queries:
        for url, queries in current.items():
            if url == finding.url or qc.query not in queries:
                continue
            other = store.get(url)
            if other is None or not other.vector:
                continue
            sim = cosine(me.vector, other.vector)
            if sim >= threshold:
                mine = sum(m.clicks for m in current.get(finding.url, {}).values())
                theirs = sum(m.clicks for m in queries.values())
                keep, merge = (url, finding.url) if theirs > mine else (finding.url, url)
                return CannibalizationWarning(keep, merge, qc.query, sim)
    return None


def source_for_url(url: str, content_dir: Path) -> Path | None:
    """Map a live URL to its Markdown file: ``/blog/x`` -> ``blog/x.md``, ``blog/x/index.md``..."""
    slug = slug_for(urllib.parse.urlsplit(url).path or url).strip("/") or "index"
    for suffix in (".md", ".mdx", ".markdown"):
        for candidate in (content_dir / f"{slug}{suffix}", content_dir / slug / f"index{suffix}"):
            if candidate.is_file():
                return candidate
    return None


@dataclass
class ContentLoop:
    content_dir: Path
    base_url: str
    store: VectorStore
    embedder: Embedder
    serp: SerpProvider | None = None
    llm: LLM | None = None
    fetcher: Fetcher = fetch_html
    link_threshold: float = DEFAULT_THRESHOLD
    merge_threshold: float = MERGE_SIMILARITY
    competitors_per_query: int = 5
    today: dt.date | None = None
    last_changed: list[str] = field(default_factory=list)

    def index(self) -> int:
        docs = docs_from_markdown_dir(self.content_dir, self.base_url)
        self.last_changed = [
            d.url
            for d in docs
            if (old := self.store.get(d.url)) is None or old.content_hash != d.content_hash
        ]
        return index_docs(docs, self.store, self.embedder)

    # ------------------------------------------------------------------ refresh agent

    def refresh(
        self,
        current: Rows,
        previous: Rows,
        thresholds: DecayThresholds | None = None,
        apply: bool = False,
        on_updated: Callable[[Doc], list[LinkSuggestion]] | None = None,
    ) -> list[RefreshResult]:
        results: list[RefreshResult] = []
        handled: set[str] = set()
        for finding in detect_decay(current, previous, thresholds or DecayThresholds()):
            if finding.url in handled:
                continue
            res = RefreshResult(finding)
            results.append(res)
            warn = find_cannibalization(finding, current, self.store, self.merge_threshold)
            if warn:
                res.cannibalization = warn
                res.note = "cannibalization: merge recommended, refresh skipped"
                handled |= {warn.keep, warn.merge}
                continue
            self._refresh_one(res, current, apply, on_updated)
        return results

    def _refresh_one(
        self,
        res: RefreshResult,
        current: Rows,
        apply: bool,
        on_updated: Callable[[Doc], list[LinkSuggestion]] | None,
    ) -> None:
        f = res.finding
        src = source_for_url(f.url, self.content_dir)
        if src is None:
            res.note = "no local Markdown source for this URL"
            return
        res.source = src
        text = src.read_text("utf-8")
        page = markdown_to_page(text, f.url)
        competitors = self._competitors(f)
        res.gaps = analyze(page, competitors, self.today)
        if res.gaps.empty and f.kind != "snippet_fatigue":
            res.note = "no gaps found against current top results"
            return
        res.edits = propose_edits(f, page, competitors, res.gaps, self.llm)
        new_text, res.skipped = apply_edits(text, res.edits)
        rel = src.relative_to(self.content_dir).as_posix()
        res.diff = unified_diff(text, new_text, rel)
        res.review = review_markdown(f, res.gaps, res.edits, res.diff, self.today)
        if not apply or new_text == text:
            return
        src.write_text(new_text, "utf-8")
        # Trigger chain: an updated page is re-embedded and re-linked straight away.
        meta, body = parse_front_matter(new_text)
        doc = self.store.get(f.url) or Doc(f.url, slug_for(f.url), page.title, body)
        doc.body, doc.vector, doc.content_hash = body, [], ""
        doc.title = str(meta.get("title") or page.title or doc.title)
        res.links = (on_updated or self.link_updated)(doc)

    def _competitors(self, f: DecayFinding) -> list[Page]:
        if self.serp is None:
            return []
        seen: dict[str, None] = {}
        for qc in f.queries[:3]:
            for r in self.serp.search(qc.query, self.competitors_per_query):
                if r.url != f.url:
                    seen.setdefault(r.url)
        return scrape(list(seen)[: self.competitors_per_query], self.fetcher)

    # ------------------------------------------------------------------ linking agent

    def agent(self) -> LinkAgent:
        return LinkAgent(self.store, self.embedder, self.llm, self.link_threshold)

    def link_updated(self, doc: Doc) -> list[LinkSuggestion]:
        suggestions = self.agent().suggest(doc)
        return suggestions

    def link_file(self, path: Path) -> list[LinkSuggestion]:
        """Linking agent entry point for a new draft."""
        text = path.read_text("utf-8")
        meta, body = parse_front_matter(text)
        rel = path.resolve().relative_to(self.content_dir.resolve()).with_suffix("").as_posix()
        slug = "/" + str(meta.get("slug") or slug_for(rel)).strip("/")
        url = self.base_url.rstrip("/") + slug if self.base_url else slug
        title = str(meta.get("title") or markdown_to_page(text, url).title or path.stem)
        return self.agent().suggest(Doc(url, slug, title, body, keywords_from(meta)))

    def write_link_changes(self, suggestions: list[LinkSuggestion]) -> list[Path]:
        """Apply link suggestions to the Markdown files they belong to."""
        by_source: dict[str, list[LinkSuggestion]] = {}
        for s in suggestions:
            by_source.setdefault(s.source_url, []).append(s)
        written = []
        for url, group in by_source.items():
            path = source_for_url(url, self.content_dir)
            if path is None:
                continue
            old = path.read_text("utf-8")
            new = apply_suggestions(old, group)
            if new != old:
                path.write_text(new, "utf-8")
                written.append(path)
        return written
