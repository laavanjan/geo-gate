"""Load GA4 traffic: from a CSV export (no setup) or the GA4 Data API (service account).

Rows are stored per day, landing page and session source, which is enough to
answer the GEO question: how much traffic arrives from AI assistants, and on
which pages.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator
from pathlib import Path

# Session sources that are AI assistants or AI search engines.
AI_SOURCES = (
    "chatgpt.com",
    "chat.openai.com",
    "openai.com",
    "perplexity.ai",
    "claude.ai",
    "gemini.google.com",
    "bard.google.com",
    "copilot.microsoft.com",
    "you.com",
    "phind.com",
    "chat.deepseek.com",
    "meta.ai",
    "grok.com",
    "mistral.ai",
)

_COLUMNS = {
    "date": ("date",),
    "page_path": (
        "landing page",
        "landing page + query string",
        "landingpage",
        "landingpageplusquerystring",
        "page path",
        "pagepath",
        "page_path",
    ),
    "source": ("session source", "sessionsource", "source", "session source / medium"),
    "sessions": ("sessions",),
    "engaged_sessions": ("engaged sessions", "engagedsessions", "engaged_sessions"),
    "key_events": ("key events", "keyevents", "conversions", "key_events"),
}


def is_ai_source(source: str) -> bool:
    source = source.lower().split(" / ")[0].strip()
    return any(source == s or source.endswith("." + s) for s in AI_SOURCES)


def _norm_date(value: str) -> str:
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    raise ValueError(f"Unrecognised GA4 date {value!r}; expected YYYYMMDD or YYYY-MM-DD.")


def _int(value: str) -> int:
    value = (value or "0").replace(",", "").strip()
    return int(float(value)) if value else 0


def read_csv(path: str | Path) -> Iterator[dict]:
    """Read a GA4 export (Explorations or Reports 'Download CSV')."""
    text = Path(path).read_text(encoding="utf-8-sig")
    # GA4 exports start with '#' comment lines and may hold several tables;
    # keep the first table only.
    lines = [ln for ln in text.splitlines() if not ln.startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if "" in [ln.strip() for ln in lines]:
        lines = lines[: [ln.strip() for ln in lines].index("")]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    header = {h.strip().lower(): h for h in reader.fieldnames or []}
    mapping = {}
    for field, names in _COLUMNS.items():
        found = next((header[n] for n in names if n in header), None)
        if found is None and field in ("date", "page_path", "sessions"):
            raise ValueError(
                f"{path}: no column for {field!r}. Columns found: {', '.join(header.values())}. "
                "Export Date, Landing page, Session source, Sessions, Engaged sessions and "
                "Key events."
            )
        mapping[field] = found
    for row in reader:
        if not row.get(mapping["date"]):
            continue
        yield {
            "date": _norm_date(row[mapping["date"]]),
            "page_path": (row[mapping["page_path"]] or "(not set)").strip(),
            "source": (row[mapping["source"]] if mapping["source"] else "(not set)").strip(),
            "sessions": _int(row[mapping["sessions"]]),
            "engaged_sessions": _int(row[mapping["engaged_sessions"]])
            if mapping["engaged_sessions"]
            else 0,
            "key_events": _int(row[mapping["key_events"]]) if mapping["key_events"] else 0,
        }


def fetch_api(property_id: str, days: int = 28) -> Iterator[dict]:
    """Pull the same rows from the GA4 Data API.

    Needs ``pip install geo-gate[ga4]`` and GOOGLE_APPLICATION_CREDENTIALS
    pointing at a service account that has Viewer access on the property.
    """
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
        from google.analytics.data_v1beta.types import (
            DateRange,
            Dimension,
            Metric,
            RunReportRequest,
        )
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("Install the GA4 extra: pip install 'geo-gate[ga4]'") from exc

    client = BetaAnalyticsDataClient()
    offset, page = 0, 100_000
    while True:
        response = client.run_report(
            RunReportRequest(
                property=f"properties/{property_id}",
                dimensions=[
                    Dimension(name="date"),
                    Dimension(name="landingPage"),
                    Dimension(name="sessionSource"),
                ],
                metrics=[
                    Metric(name="sessions"),
                    Metric(name="engagedSessions"),
                    Metric(name="keyEvents"),
                ],
                date_ranges=[DateRange(start_date=f"{days}daysAgo", end_date="yesterday")],
                limit=page,
                offset=offset,
            )
        )
        for row in response.rows:
            d, m = row.dimension_values, row.metric_values
            yield {
                "date": _norm_date(d[0].value),
                "page_path": d[1].value,
                "source": d[2].value,
                "sessions": _int(m[0].value),
                "engaged_sessions": _int(m[1].value),
                "key_events": _int(m[2].value),
            }
        offset += page
        if offset >= response.row_count:
            break
