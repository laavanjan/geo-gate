import datetime as dt

from content_loop.gsc import (
    DecayThresholds,
    SearchConsole,
    detect_decay,
    parse_rows,
    rolling_windows,
)
from content_loop.models import Metrics


def m(clicks, imps, pos):
    return Metrics(clicks, imps, pos)


def test_windows_are_adjacent_and_lagged():
    cur, prev = rolling_windows(30, today=dt.date(2026, 6, 30))
    assert cur.end == dt.date(2026, 6, 27)
    assert (cur.end - cur.start).days == 29
    assert prev.end == cur.start - dt.timedelta(days=1)


def test_year_over_year_window():
    cur, prev = rolling_windows(90, today=dt.date(2026, 6, 30), year_over_year=True)
    assert (cur.start - prev.start).days == 365


def test_snippet_fatigue_flagged_with_losing_queries():
    prev = {"/a": {"q1": m(80, 1000, 3), "q2": m(40, 800, 4), "q3": m(5, 100, 9)}}
    cur = {"/a": {"q1": m(40, 1000, 3), "q2": m(30, 820, 4), "q3": m(5, 100, 9)}}
    (f,) = detect_decay(cur, prev)
    assert f.kind == "snippet_fatigue"
    assert [q.query for q in f.queries] == ["q1", "q2"]


def test_staleness_needs_position_loss_too():
    prev = {"/a": {"q": m(100, 2000, 3.0)}}
    stale = {"/a": {"q": m(50, 1000, 5.5)}}
    assert detect_decay(stale, prev)[0].kind == "staleness"
    # impressions fell but position held: seasonal dip, not decay
    assert detect_decay({"/a": {"q": m(80, 1000, 3.1)}}, prev) == []


def test_small_pages_and_healthy_pages_ignored():
    prev = {"/tiny": {"q": m(5, 100, 3)}, "/ok": {"q": m(100, 1000, 3)}}
    cur = {"/tiny": {"q": m(0, 100, 3)}, "/ok": {"q": m(100, 1000, 3)}}
    assert detect_decay(cur, prev, DecayThresholds()) == []


def test_page_that_vanished_is_staleness_or_ignored_safely():
    prev = {"/gone": {"q": m(100, 1000, 3)}}
    assert detect_decay({}, prev) == []  # no position data: don't guess


def test_search_console_pages_and_auth():
    calls = []

    def transport(method, url, headers, body):
        calls.append((url, headers, body))
        return {"rows": [{"keys": ["/a", "q"], "clicks": 3, "impressions": 30, "position": 2.0}]}

    gsc = SearchConsole(token="t", transport=transport)
    rows = gsc.query("sc-domain:x.com", rolling_windows(7)[0], row_limit=5)
    assert rows["/a"]["q"].clicks == 3
    assert "sc-domain%3Ax.com" in calls[0][0]
    assert calls[0][1]["authorization"] == "Bearer t"
    assert calls[0][2]["dimensions"] == ["page", "query"]


def test_parse_rows():
    assert (
        parse_rows([{"keys": ["/a", "q"], "clicks": 1, "impressions": 2, "position": 3}])["/a"][
            "q"
        ].ctr
        == 0.5
    )
