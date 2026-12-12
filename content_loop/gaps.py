"""Step 3: semantic and factual gap analysis against the scraped competitor set."""

from __future__ import annotations

import datetime as dt
import re

from .models import GapReport, Heading, OutdatedFact, Page

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "in", "is", "it",
    "of", "on", "or", "the", "to", "what", "when", "why", "with", "your", "you", "do", "does",
    "vs", "versus",
}  # fmt: skip
_DEPRECATED_HINT = re.compile(
    r"\b(deprecated|legacy|end[- ]of[- ]life|no longer supported)\b", re.I
)


def tokens(text: str) -> frozenset[str]:
    return frozenset(w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1)


def _similar(a: frozenset[str], b: frozenset[str], threshold: float = 0.5) -> bool:
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= threshold and len(a & b) / len(a | b) >= 0.34


def missing_subtopics(page: Page, competitors: list[Page], min_share: float = 0.5) -> list[str]:
    """H2/H3 topics that at least ``min_share`` of competitors cover and our page does not."""
    if not competitors:
        return []
    ours = [tokens(h.text) for h in page.headings]
    body = tokens(page.markdown)
    seen: list[tuple[frozenset[str], str, set[str]]] = []  # (tokens, label, competitor urls)
    for comp in competitors:
        for h in comp.headings:
            if h.level not in (2, 3):
                continue
            t = tokens(h.text)
            if len(t) < 1:
                continue
            for entry in seen:
                if _similar(t, entry[0]):
                    entry[2].add(comp.url)
                    break
            else:
                seen.append((t, h.text, {comp.url}))
    need = max(2, round(min_share * len(competitors))) if len(competitors) > 1 else 1
    out = []
    for t, label, urls in seen:
        if len(urls) < need:
            continue
        covered = any(_similar(t, o) for o in ours) or (len(t) >= 2 and t <= body)
        if not covered:
            out.append(label)
    return out


def outdated_facts(page: Page, today: dt.date | None = None) -> list[OutdatedFact]:
    """Old years, superseded statistics and deprecated markers in our own text."""
    year_now = (today or dt.datetime.now(dt.UTC).date()).year
    found: list[OutdatedFact] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", page.markdown):
        s = sentence.strip()
        if not s or s.startswith(("```", "#")):
            continue
        years = [int(y) for y in re.findall(r"\b(20\d{2})\b", s)]
        old = [y for y in years if y <= year_now - 2]
        has_stat = bool(re.search(r"\d+(?:\.\d+)?\s?(?:%|percent|million|billion|x\b)", s))
        if old and has_stat:
            found.append(OutdatedFact(s, f"statistic dated {min(old)}"))
        elif old and re.search(r"\b(best|top|guide|latest|current|in)\b.*\b20\d{2}\b", s, re.I):
            found.append(OutdatedFact(s, f"refers to {min(old)}"))
        elif _DEPRECATED_HINT.search(s):
            found.append(OutdatedFact(s, "mentions deprecated or legacy tooling: verify"))
    return found


def format_mismatches(page: Page, competitors: list[Page]) -> list[str]:
    if not competitors:
        return []
    half = len(competitors) / 2
    out = []
    if not page.has_table and sum(c.has_table for c in competitors) > half:
        out.append("Most top results use a comparison table; this page has none.")
    if not page.has_code and sum(c.has_code for c in competitors) > half:
        out.append(
            "Most top results include code blocks or step-by-step commands; this page has none."
        )
    if not page.list_count and sum(bool(c.list_count) for c in competitors) > half:
        out.append("Most top results use lists for steps or options; this page is dense prose.")
    if (
        not _has_short_definition(page)
        and sum(_has_short_definition(c) for c in competitors) > half
    ):
        out.append(
            "Most top results open with a concise definition (under 50 words); this page does not."
        )
    return out


def _has_short_definition(page: Page) -> bool:
    for block in re.split(r"\n\s*\n", page.markdown):
        b = block.strip()
        if b and not b.startswith(("#", "-", "|", "```", "---")):
            return len(b.split()) <= 50
    return False


def analyze(page: Page, competitors: list[Page], today: dt.date | None = None) -> GapReport:
    return GapReport(
        tuple(missing_subtopics(page, competitors)),
        tuple(outdated_facts(page, today)),
        tuple(format_mismatches(page, competitors)),
    )


def heading_tree(headings: list[Heading]) -> str:
    return "\n".join(f"{'  ' * (h.level - 1)}- {h.text}" for h in headings)
