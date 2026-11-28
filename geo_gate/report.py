"""Weekly GEO report: AI-search share of voice plus AI-referred traffic from GA4.

``build_report`` runs the SQL and returns plain data; ``to_markdown`` and
``to_html`` render it, so the same numbers go to Slack, email or the web page.
"""

from __future__ import annotations

import html
from datetime import date, timedelta

from .ga4 import is_ai_source
from .store import Store

# USD per million tokens (input, output) and per web search, for the cost line.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
SEARCH_PRICE = 10.0 / 1000
# Below this many answered questions, one answer moves the rate by 10+ points.
SMALL_SAMPLE = 10
SMALL_SAMPLE_NOTE = ("Small sample: only {n} answers in this run, so one answer moves the "
                     "rate by {step} points. Read week-over-week changes with care.")


def _pct(n: int, d: int) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


def _share(store: Store, run_id: int) -> tuple[int, list[dict]]:
    answered = store.query(
        "SELECT COUNT(*) AS n FROM answers WHERE run_id = ? AND error IS NULL", (run_id,)
    )[0]["n"]
    rows = store.query(
        """
        SELECT entity, MAX(is_brand) AS is_brand,
               COUNT(DISTINCT answer_id) AS answers,
               SUM(CASE WHEN position = 1 THEN 1 ELSE 0 END) AS first,
               SUM(cited) AS cited
        FROM mentions WHERE run_id = ?
        GROUP BY entity ORDER BY answers DESC, first DESC, entity
        """,
        (run_id,),
    )
    for r in rows:
        r["rate"] = _pct(r["answers"], answered)
    return answered, rows


def build_report(store: Store, today: date | None = None, notice: str | None = None) -> dict:
    """``notice`` is shown at the top of the report, e.g. to mark demo data as synthetic."""
    today = today or date.today()
    report: dict = {"generated": today.isoformat(), "visibility": None, "traffic": None,
                    "notice": notice or None}
    runs = store.latest_runs(2)
    if runs:
        report["visibility"] = _visibility(store, runs)
    report["traffic"] = _traffic(store, today)
    return report


def _visibility(store: Store, runs: list[dict]) -> dict:
    current = runs[0]
    answered, share = _share(store, current["id"])
    previous = {}
    if len(runs) > 1:
        _, prev_rows = _share(store, runs[1]["id"])
        previous = {r["entity"]: r["rate"] for r in prev_rows}
    for r in share:
        r["change"] = round(r["rate"] - previous[r["entity"]], 1) if r["entity"] in previous \
            else None
    brand = next((r for r in share if r["is_brand"]), None)
    brand_name = current["brand"] or (brand["entity"] if brand else "brand")

    by_topic = store.query(
        """
        SELECT a.topic,
               COUNT(*) AS answers,
               SUM(EXISTS (SELECT 1 FROM mentions m WHERE m.answer_id = a.id AND m.is_brand = 1))
                   AS brand
        FROM answers a WHERE a.run_id = ? AND a.error IS NULL
        GROUP BY a.topic ORDER BY a.topic
        """,
        (current["id"],),
    )
    for t in by_topic:
        t["rate"] = _pct(t["brand"], t["answers"])

    gaps = store.query(
        """
        SELECT a.prompt, GROUP_CONCAT(m.entity, ', ') AS competitors
        FROM answers a JOIN mentions m ON m.answer_id = a.id AND m.is_brand = 0
        WHERE a.run_id = ? AND a.error IS NULL
          AND NOT EXISTS (SELECT 1 FROM mentions b WHERE b.answer_id = a.id AND b.is_brand = 1)
        GROUP BY a.id ORDER BY COUNT(*) DESC, a.prompt LIMIT 10
        """,
        (current["id"],),
    )
    domains = store.query(
        """
        SELECT domain, COUNT(*) AS citations FROM citations WHERE run_id = ?
        GROUP BY domain ORDER BY citations DESC, domain LIMIT 10
        """,
        (current["id"],),
    )
    price_in, price_out = PRICES.get(current["model"] or "", PRICES["claude-opus-5-5"])
    cost = (current["input_tokens"] * price_in + current["output_tokens"] * price_out) / 1e6 \
        + current["searches"] * SEARCH_PRICE
    return {
        "run": current,
        "brand": brand_name,
        "answered": answered,
        "small_sample": answered < SMALL_SAMPLE,
        "brand_rate": brand["rate"] if brand else 0.0,
        "brand_cited": brand["cited"] if brand else 0,
        "brand_change": brand["change"] if brand else None,
        "share": share,
        "by_topic": by_topic,
        "gaps": gaps,
        "domains": domains,
        "cost_usd": round(cost, 2),
    }


def _traffic(store: Store, today: date) -> dict | None:
    if not store.query("SELECT 1 FROM ga4_daily LIMIT 1"):
        return None
    store.conn.create_function("is_ai", 1, lambda s: int(is_ai_source(s or "")),
                               deterministic=True)
    latest = store.query("SELECT MAX(date) AS d FROM ga4_daily")[0]["d"]
    end = min(date.fromisoformat(latest), today)
    start = end - timedelta(days=6)
    prev_start, prev_end = start - timedelta(days=7), start - timedelta(days=1)

    def window(a: date, b: date) -> dict:
        row = store.query(
            """
            SELECT COALESCE(SUM(sessions), 0) AS sessions,
                   COALESCE(SUM(CASE WHEN is_ai(source) THEN sessions END), 0) AS ai_sessions,
                   COALESCE(SUM(CASE WHEN is_ai(source) THEN key_events END), 0) AS ai_key_events,
                   COALESCE(SUM(CASE WHEN is_ai(source) THEN engaged_sessions END), 0)
                       AS ai_engaged
            FROM ga4_daily WHERE date BETWEEN ? AND ?
            """,
            (a.isoformat(), b.isoformat()),
        )[0]
        row["ai_share"] = _pct(row["ai_sessions"], row["sessions"])
        return row

    pages = store.query(
        """
        SELECT page_path, SUM(sessions) AS sessions, SUM(key_events) AS key_events
        FROM ga4_daily WHERE is_ai(source) AND date BETWEEN ? AND ?
        GROUP BY page_path ORDER BY sessions DESC LIMIT 10
        """,
        (start.isoformat(), end.isoformat()),
    )
    sources = store.query(
        """
        SELECT source, SUM(sessions) AS sessions FROM ga4_daily
        WHERE is_ai(source) AND date BETWEEN ? AND ?
        GROUP BY source ORDER BY sessions DESC
        """,
        (start.isoformat(), end.isoformat()),
    )
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "current": window(start, end),
        "previous": window(prev_start, prev_end),
        "pages": pages,
        "sources": sources,
    }


# --------------------------------------------------------------------------- rendering


def _signed(v: float | None, unit: str = " pts") -> str:
    return "new" if v is None else f"{v:+.1f}{unit}"


def _change(cur: int, prev: int) -> str:
    if not prev:
        return "n/a"
    return f"{100.0 * (cur - prev) / prev:+.0f}%"


def _small_note(answered: int) -> str:
    step = round(100 / answered) if answered else 100
    return SMALL_SAMPLE_NOTE.format(n=answered, step=step)


def to_markdown(r: dict) -> str:
    out = [f"# GEO weekly report - {r['generated']}", ""]
    if r.get("notice"):
        out += [f"> **Note:** {r['notice']}", ""]
    v = r["visibility"]
    if v:
        out += [
            "## AI search visibility",
            "",
            f"**{v['brand']}** appeared in **{v['brand_rate']}%** of {v['answered']} AI answers "
            f"({_signed(v['brand_change'])} vs last run) and was cited as a source "
            f"{v['brand_cited']} times.",
            "",
        ]
        if v["small_sample"]:
            out += [f"> {_small_note(v['answered'])}", ""]
        out += [
            "| Company | Answers mentioning | Mentioned first | Cited | Change |",
            "|---|---|---|---|---|",
        ]
        out += [f"| {s['entity']}{' (us)' if s['is_brand'] else ''} | {s['rate']}% | {s['first']}"
                f" | {s['cited']} | {_signed(s['change'])} |" for s in v["share"]]
        out += ["", "### Brand mention rate by topic", "", "| Topic | Answers | Brand named |",
                "|---|---|---|"]
        out += [f"| {t['topic']} | {t['answers']} | {t['rate']}% |" for t in v["by_topic"]]
        if v["gaps"]:
            out += ["", "### Gaps: competitors named, we were not", ""]
            out += [f"- {g['prompt']} ({g['competitors']})" for g in v["gaps"]]
        if v["domains"]:
            out += ["", "### Most-cited sources", ""]
            out += [f"- {d['domain']}: {d['citations']}" for d in v["domains"]]
        run = v["run"]
        out += ["", f"_Run {run['id']} on {run['started_at']} with {run['model']}: "
                f"{run['prompts']} prompts, {run['errors']} errors, {run['searches']} searches, "
                f"about ${v['cost_usd']}._"]
    else:
        out += ["_No tracker runs yet. The tracker needs a model; run `geo-gate track`._"]

    t = r["traffic"]
    out += ["", "## AI-referred traffic (GA4)", ""]
    if t:
        c, p = t["current"], t["previous"]
        out += [
            f"{t['start']} to {t['end']}: **{c['ai_sessions']}** sessions from AI assistants "
            f"({c['ai_share']}% of {c['sessions']} total, "
            f"{_change(c['ai_sessions'], p['ai_sessions'])} vs the week before), "
            f"{c['ai_key_events']} key events.",
        ]
        if t["sources"]:
            out += ["", "| Source | Sessions |", "|---|---|"]
            out += [f"| {s['source']} | {s['sessions']} |" for s in t["sources"]]
        if t["pages"]:
            out += ["", "| Landing page (AI traffic) | Sessions | Key events |", "|---|---|---|"]
            out += [f"| {p_['page_path']} | {p_['sessions']} | {p_['key_events']} |"
                    for p_ in t["pages"]]
    else:
        out += ["_No GA4 data loaded. Run `geo-gate import-ga4`._"]
    return "\n".join(out) + "\n"


_CSS = """
:root{color-scheme:light dark;--fg:#1d2433;--muted:#5d6779;--line:#dde2ea;--bg:#fff;
--card:#f6f8fb;--accent:#0b6bcb;--good:#1a7f37;--bad:#c2372b}
@media (prefers-color-scheme:dark){:root{--fg:#e6e9ef;--muted:#9aa4b5;--line:#2c3443;
--bg:#12161d;--card:#1a2029;--accent:#5aa9ff;--good:#4ac26b;--bad:#ff7b72}}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;
color:var(--fg);background:var(--bg)}main{max-width:960px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 12px}
h3{font-size:15px;margin:24px 0 8px;color:var(--muted);text-transform:uppercase;
letter-spacing:.04em}
.sub{color:var(--muted);margin:0 0 24px}.kpis{display:grid;grid-template-columns:repeat(auto-fit,
minmax(180px,1fr));gap:12px}.kpi{background:var(--card);border:1px solid var(--line);
border-radius:10px;padding:14px 16px}.kpi b{display:block;font-size:26px;font-variant-numeric:
tabular-nums}.kpi span{color:var(--muted);font-size:13px}table{width:100%;border-collapse:collapse;
font-variant-numeric:tabular-nums}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid
var(--line)}th{color:var(--muted);font-weight:600;font-size:13px}td.n,th.n{text-align:right}
.us td{font-weight:600}.bar{height:6px;background:var(--line);border-radius:3px;min-width:80px}
.bar i{display:block;height:100%;background:var(--accent);border-radius:3px}
.up{color:var(--good)}.down{color:var(--bad)}ul{padding-left:20px}.foot{color:var(--muted);
font-size:13px;margin-top:28px}.notice{border:1px solid var(--line);border-left:4px solid
var(--accent);background:var(--card);border-radius:6px;padding:10px 14px;margin:0 0 24px}
nav{display:flex;gap:18px;margin:0 0 24px;font-size:14px}a{color:var(--accent)}
"""


def _cls(v: float | None) -> str:
    return "" if not v else ("up" if v > 0 else "down")


def to_html(r: dict) -> str:
    e = html.escape
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>GEO weekly report {e(r['generated'])}</title><style>{_CSS}</style>"
             f"</head><body><main>"
             + (f"<nav><a href='{e(r['home'])}'>Try the checker</a><a href='{e(r['home'])}report'>"
                f"Weekly report</a></nav>" if r.get("home") else "")
             + "<h1>GEO weekly report</h1>"
             f"<p class='sub'>Generated {e(r['generated'])}</p>"]
    if r.get("notice"):
        parts.append(f"<p class='notice' role='note'><b>Note:</b> {e(r['notice'])}</p>")
    v, t = r["visibility"], r["traffic"]
    kpis = []
    if v:
        kpis += [(f"{v['brand_rate']}%", f"AI answers naming {e(v['brand'])} "
                  f"({_signed(v['brand_change'])})"),
                 (str(v["brand_cited"]), f"times {e(v['brand'])} was cited")]
    if t:
        kpis += [(str(t["current"]["ai_sessions"]), "AI-referred sessions, last 7 days"),
                 (str(t["current"]["ai_key_events"]), "key events from AI traffic")]
    if kpis:
        parts.append("<div class='kpis'>" + "".join(
            f"<div class='kpi'><b>{b}</b><span>{s}</span></div>" for b, s in kpis) + "</div>")

    parts.append("<h2>AI search visibility</h2>")
    if v and v["small_sample"]:
        parts.append(f"<p class='sub'>{e(_small_note(v['answered']))}</p>")
    if v:
        rows = "".join(
            f"<tr class='{'us' if s['is_brand'] else ''}'><td>{e(s['entity'])}</td>"
            f"<td><div class='bar'><i style='width:{s['rate']}%'></i></div></td>"
            f"<td class='n'>{s['rate']}%</td><td class='n'>{s['first']}</td>"
            f"<td class='n'>{s['cited']}</td>"
            f"<td class='n {_cls(s['change'])}'>{_signed(s['change'])}</td></tr>"
            for s in v["share"])
        parts.append("<table><tr><th>Company</th><th></th><th class='n'>Answers</th>"
                     "<th class='n'>First</th><th class='n'>Cited</th><th class='n'>Change</th>"
                     f"</tr>{rows}</table>")
        parts.append("<h3>Brand mention rate by topic</h3><table><tr><th>Topic</th>"
                     "<th class='n'>Answers</th><th class='n'>Brand named</th></tr>" + "".join(
                         f"<tr><td>{e(x['topic'] or '-')}</td><td class='n'>{x['answers']}</td>"
                         f"<td class='n'>{x['rate']}%</td></tr>" for x in v["by_topic"])
                     + "</table>")
        if v["gaps"]:
            parts.append("<h3>Gaps: competitors named, we were not</h3><ul>" + "".join(
                f"<li>{e(g['prompt'])} <span class='sub'>({e(g['competitors'])})</span></li>"
                for g in v["gaps"]) + "</ul>")
        if v["domains"]:
            parts.append("<h3>Most-cited sources</h3><table><tr><th>Domain</th>"
                         "<th class='n'>Citations</th></tr>" + "".join(
                             f"<tr><td>{e(d['domain'])}</td><td class='n'>{d['citations']}</td>"
                             "</tr>" for d in v["domains"]) + "</table>")
        run = v["run"]
        parts.append(f"<p class='foot'>Run {run['id']} on {e(run['started_at'])} with "
                     f"{e(run['model'] or '')}: {run['prompts']} prompts, {run['errors']} errors,"
                     f" {run['searches']} searches, about ${v['cost_usd']}.</p>")
    else:
        parts.append("<p class='sub'>No tracker runs yet. The tracker asks AI search a set of "
                     "buyer questions each week and needs a model, which this deployment "
                     "does not have configured.</p>")

    parts.append("<h2>AI-referred traffic (GA4)</h2>")
    if t:
        c, p = t["current"], t["previous"]
        parts.append(f"<p>{e(t['start'])} to {e(t['end'])}: <b>{c['ai_sessions']}</b> sessions "
                     f"from AI assistants, {c['ai_share']}% of {c['sessions']} total "
                     f"({_change(c['ai_sessions'], p['ai_sessions'])} vs the week before).</p>")
        if t["sources"]:
            parts.append("<table><tr><th>Source</th><th class='n'>Sessions</th></tr>" + "".join(
                f"<tr><td>{e(s['source'])}</td><td class='n'>{s['sessions']}</td></tr>"
                for s in t["sources"]) + "</table>")
        if t["pages"]:
            parts.append("<h3>Landing pages for AI traffic</h3><table><tr><th>Page</th>"
                         "<th class='n'>Sessions</th><th class='n'>Key events</th></tr>" +
                         "".join(f"<tr><td>{e(x['page_path'])}</td><td class='n'>{x['sessions']}"
                                 f"</td><td class='n'>{x['key_events']}</td></tr>"
                                 for x in t["pages"]) + "</table>")
    else:
        parts.append("<p class='sub'>No GA4 data loaded.</p>")
    parts.append("</main></body></html>")
    return "".join(parts)
