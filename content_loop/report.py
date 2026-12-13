"""Turn a run into plain JSON, so the dashboard (or anything else) can read it back."""

from __future__ import annotations

from typing import Any

from .loop import RefreshResult
from .models import LinkSuggestion, Metrics

MAX_DIFF_CHARS = 20_000


def metrics(m: Metrics) -> dict[str, float]:
    return {
        "clicks": m.clicks,
        "impressions": m.impressions,
        "position": round(m.position, 2),
        "ctr": round(m.ctr, 4),
    }


def finding(res: RefreshResult) -> dict[str, Any]:
    f = res.finding
    return {
        "url": f.url,
        "kind": f.kind,
        "reason": f.reason,
        "current": metrics(f.current),
        "previous": metrics(f.previous),
        "queries": [
            {
                "query": q.query,
                "previous": metrics(q.previous),
                "current": metrics(q.current),
            }
            for q in f.queries
        ],
        "missing_subtopics": list(res.gaps.missing_subtopics),
        "outdated_facts": [{"text": o.text, "reason": o.reason} for o in res.gaps.outdated_facts],
        "format_mismatches": list(res.gaps.format_mismatches),
        "edits": [{"kind": e.kind, "anchor": e.anchor, "note": e.note} for e in res.edits],
        "skipped_edits": len(res.skipped),
        "diff": res.diff[:MAX_DIFF_CHARS],
        "note": res.note,
        "merge": str(res.cannibalization) if res.cannibalization else "",
    }


def link(s: LinkSuggestion) -> dict[str, Any]:
    return {
        "direction": s.direction,
        "source": s.source_url,
        "target": s.target_url,
        "anchor": s.anchor,
        "before": s.before,
        "after": s.after,
        "score": round(s.score, 3),
    }


def build_run(
    *,
    date: str,
    source: str,
    site: str,
    articles: int,
    embedded: int,
    decaying: list[RefreshResult],
    links: list[LinkSuggestion],
    note: str = "",
    error: str = "",
) -> dict[str, Any]:
    return {
        "date": date,
        "source": source,  # "live" or "demo"
        "site": site,
        "articles": articles,
        "embedded": embedded,
        "decaying": [finding(r) for r in decaying],
        "links": [link(s) for s in links],
        "note": note,
        "error": error,
    }
