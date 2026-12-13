"""Step 1 of the refresh agent: decay detection with the Search Console API."""

from __future__ import annotations

import datetime as dt
import os
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .http import JsonTransport, urllib_transport
from .models import DecayFinding, Metrics, QueryChange

GSC_ENDPOINT = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"

Rows = dict[str, dict[str, Metrics]]  # url -> query -> metrics


@dataclass(frozen=True)
class Window:
    start: dt.date
    end: dt.date


def rolling_windows(
    days: int = 30, today: dt.date | None = None, lag_days: int = 3, year_over_year: bool = False
) -> tuple[Window, Window]:
    """(current, previous). GSC lags 2-3 days, so the current window ends ``lag_days`` ago."""
    end = (today or dt.datetime.now(dt.UTC).date()) - dt.timedelta(days=lag_days)
    cur = Window(end - dt.timedelta(days=days - 1), end)
    if year_over_year:
        prev = Window(cur.start - dt.timedelta(days=365), cur.end - dt.timedelta(days=365))
    else:
        prev_end = cur.start - dt.timedelta(days=1)
        prev = Window(prev_end - dt.timedelta(days=days - 1), prev_end)
    return cur, prev


def refresh_access_token(
    client_id: str,
    client_secret: str,
    refresh_token: str,
    transport: JsonTransport = urllib_transport,
) -> str:
    """Exchange an OAuth refresh token for a short-lived access token (for scheduled runs)."""
    data: Any = transport(
        "POST",
        "https://oauth2.googleapis.com/token",
        {},
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    return str(data["access_token"])


class SearchConsole:
    """Minimal ``searchanalytics.query`` client; token defaults to ``GSC_ACCESS_TOKEN``."""

    def __init__(self, token: str | None = None, transport: JsonTransport = urllib_transport):
        self._token = token
        self._transport = transport

    def query(self, site: str, window: Window, row_limit: int = 25000) -> Rows:
        token = self._token or os.environ.get("GSC_ACCESS_TOKEN")
        if not token and (refresh := os.environ.get("GSC_REFRESH_TOKEN")):
            token = refresh_access_token(
                os.environ["GSC_CLIENT_ID"],
                os.environ["GSC_CLIENT_SECRET"],
                refresh,
                self._transport,
            )
        if not token:
            raise RuntimeError(
                "set GSC_ACCESS_TOKEN, or GSC_CLIENT_ID, GSC_CLIENT_SECRET and GSC_REFRESH_TOKEN"
            )
        url = GSC_ENDPOINT.format(site=urllib.parse.quote(site, safe=""))
        rows: Rows = defaultdict(dict)
        start_row = 0
        while True:
            body = {
                "startDate": window.start.isoformat(),
                "endDate": window.end.isoformat(),
                "dimensions": ["page", "query"],
                "rowLimit": row_limit,
                "startRow": start_row,
            }
            data: Any = self._transport("POST", url, {"authorization": f"Bearer {token}"}, body)
            batch = data.get("rows", [])
            for page, queries in parse_rows(batch).items():
                rows[page].update(queries)
            if len(batch) < row_limit:
                return dict(rows)
            start_row += row_limit


def parse_rows(api_rows: list[dict[str, Any]]) -> Rows:
    """``rows`` from a ``searchanalytics.query`` response (dimensions: page, query)."""
    out: Rows = defaultdict(dict)
    for r in api_rows:
        page, query = r["keys"]
        out[page][query] = Metrics(r["clicks"], r["impressions"], r["position"])
    return dict(out)


def page_totals(rows: dict[str, Metrics]) -> Metrics:
    clicks = sum(m.clicks for m in rows.values())
    imps = sum(m.impressions for m in rows.values())
    pos = sum(m.position * m.impressions for m in rows.values()) / imps if imps else 0.0
    return Metrics(clicks, imps, pos)


@dataclass(frozen=True)
class DecayThresholds:
    min_previous_clicks: float = 30  # ignore pages too small to judge
    stable_impressions: float = 0.10  # impressions within +/-10% count as "stable"
    clicks_drop: float = 0.20  # clicks or CTR down 20%+ ...
    impressions_drop: float = 0.20  # ... or impressions down 20%+ ...
    position_loss: float = 1.0  # ... together with an average position 1.0+ worse
    top_queries: int = 3


def detect_decay(
    current: Rows, previous: Rows, t: DecayThresholds = DecayThresholds()
) -> list[DecayFinding]:
    """Flag URLs whose clicks fell, and say which of the two decay patterns it looks like.

    * snippet fatigue: impressions stable, clicks or CTR down (title/snippet stopped earning clicks)
    * staleness: impressions and average position both worse (content aged or competitors passed it)
    """
    findings: list[DecayFinding] = []
    for url, prev_q in previous.items():
        prev = page_totals(prev_q)
        if prev.clicks < t.min_previous_clicks or prev.impressions <= 0:
            continue
        cur_q = current.get(url, {})
        cur = page_totals(cur_q)
        imp_change = (cur.impressions - prev.impressions) / prev.impressions
        click_change = (cur.clicks - prev.clicks) / prev.clicks
        ctr_change = (cur.ctr - prev.ctr) / prev.ctr if prev.ctr else 0.0
        kind = reason = ""
        if (
            abs(imp_change) <= t.stable_impressions
            and min(click_change, ctr_change) <= -t.clicks_drop
        ):
            kind = "snippet_fatigue"
            reason = (
                f"impressions {imp_change:+.0%} but clicks {click_change:+.0%}, "
                f"CTR {prev.ctr:.1%} -> {cur.ctr:.1%}"
            )
        elif imp_change <= -t.impressions_drop and cur.position - prev.position >= t.position_loss:
            kind = "staleness"
            reason = (
                f"impressions {imp_change:+.0%}, "
                f"avg position {prev.position:.1f} -> {cur.position:.1f}"
            )
        if kind:
            findings.append(
                DecayFinding(
                    url, kind, cur, prev, declining_queries(cur_q, prev_q, t.top_queries), reason
                )
            )
    return sorted(findings, key=lambda f: f.previous.clicks - f.current.clicks, reverse=True)


def declining_queries(
    cur: dict[str, Metrics], prev: dict[str, Metrics], limit: int = 3
) -> tuple[QueryChange, ...]:
    """The queries that lost the most clicks for one URL: the intents that are slipping."""
    changes = [QueryChange(q, cur.get(q, Metrics()), p) for q, p in prev.items()]
    losing = [c for c in changes if c.clicks_lost > 0]
    return tuple(sorted(losing, key=lambda c: c.clicks_lost, reverse=True)[:limit])
