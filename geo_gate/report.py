"""Weekly GEO report: AI-search share of voice plus AI-referred traffic from GA4.

``build_report`` runs the SQL and returns plain data; ``to_markdown`` and
``to_html`` render it, so the same numbers go to Slack, email or the web page.
"""

from __future__ import annotations

import base64
import hashlib
import html
from datetime import UTC, date, datetime, timedelta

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
SMALL_SAMPLE_NOTE = (
    "Small sample: only {n} answers in this run, so one answer moves the "
    "rate by {step} points. Read week-over-week changes with care."
)


def _sha256(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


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
    today = today or datetime.now(UTC).date()
    report: dict = {
        "generated": today.isoformat(),
        "visibility": None,
        "traffic": None,
        "notice": notice or None,
    }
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
        r["change"] = (
            round(r["rate"] - previous[r["entity"]], 1) if r["entity"] in previous else None
        )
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
    cost = (
        current["input_tokens"] * price_in + current["output_tokens"] * price_out
    ) / 1e6 + current["searches"] * SEARCH_PRICE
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
    store.conn.create_function("is_ai", 1, lambda s: int(is_ai_source(s or "")), deterministic=True)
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
    by_day = {
        row["date"]: row
        for row in store.query(
            """
            SELECT date, COALESCE(SUM(sessions), 0) AS sessions,
                   COALESCE(SUM(CASE WHEN is_ai(source) THEN sessions END), 0) AS ai_sessions
            FROM ga4_daily WHERE date BETWEEN ? AND ? GROUP BY date
            """,
            (prev_start.isoformat(), end.isoformat()),
        )
    }
    daily = []
    for i in range(14):  # both weeks, one entry per day, zero-filled
        day = (prev_start + timedelta(days=i)).isoformat()
        row = by_day.get(day, {})
        daily.append(
            {
                "date": day,
                "sessions": row.get("sessions", 0),
                "ai_sessions": row.get("ai_sessions", 0),
            }
        )
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "current": window(start, end),
        "previous": window(prev_start, prev_end),
        "pages": pages,
        "sources": sources,
        "daily": daily,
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
        out += [
            f"| {s['entity']}{' (us)' if s['is_brand'] else ''} | {s['rate']}% | {s['first']}"
            f" | {s['cited']} | {_signed(s['change'])} |"
            for s in v["share"]
        ]
        out += [
            "",
            "### Brand mention rate by topic",
            "",
            "| Topic | Answers | Brand named |",
            "|---|---|---|",
        ]
        out += [f"| {t['topic']} | {t['answers']} | {t['rate']}% |" for t in v["by_topic"]]
        if v["gaps"]:
            out += ["", "### Gaps: competitors named, we were not", ""]
            out += [f"- {g['prompt']} ({g['competitors']})" for g in v["gaps"]]
        if v["domains"]:
            out += ["", "### Most-cited sources", ""]
            out += [f"- {d['domain']}: {d['citations']}" for d in v["domains"]]
        run = v["run"]
        out += [
            "",
            f"_Run {run['id']} on {run['started_at']} with {run['model']}: "
            f"{run['prompts']} prompts, {run['errors']} errors, {run['searches']} searches, "
            f"about ${v['cost_usd']}._",
        ]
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
            out += [
                f"| {p_['page_path']} | {p_['sessions']} | {p_['key_events']} |"
                for p_ in t["pages"]
            ]
    else:
        out += ["_No GA4 data loaded. Run `geo-gate import-ga4`._"]
    return "\n".join(out) + "\n"


_CSS = """
:root{color-scheme:light dark;
--bg:#fafafa;--surface:#fff;--sunken:#f4f4f5;--line:#e4e4e7;--line-strong:#d4d4d8;
--fg:#09090b;--muted:#71717a;--faint:#a1a1aa;--dots:#d4d4d8;--accent:#059669;
--accent-soft:#ecfdf5;--up:#059669;--down:#dc2626;--note:#fffbeb;--note-fg:#b45309;
--bar-prev:#d4d4d8;--mono:ui-monospace,SFMono-Regular,"Cascadia Mono",Consolas,monospace}
@media (prefers-color-scheme:dark){:root{
--bg:#09090b;--surface:#131316;--sunken:#1c1c21;--line:#27272a;--line-strong:#3f3f46;
--fg:#fafafa;--muted:#a1a1aa;--faint:#71717a;--dots:#27272a;--accent:#34d399;
--accent-soft:#0b2a20;--up:#34d399;--down:#f87171;--note:#2a2008;--note-fg:#fbbf24;
--bar-prev:#3f3f46}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--fg);
background:var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
svg.i{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2.4;
stroke-linecap:round;stroke-linejoin:round;flex:none}
.wrap{max-width:1040px;margin:0 auto;padding:0 24px}
.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.brand{display:inline-flex;align-items:center;gap:10px;font-weight:650;color:var(--fg)}
.brand:hover{text-decoration:none}
.logo{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:8px;
background:var(--fg);color:var(--bg)}
nav{display:flex;gap:4px;font-size:14px}
nav a{color:var(--muted);padding:6px 12px;border-radius:8px}
nav a:hover{color:var(--fg);background:var(--sunken);text-decoration:none}
nav a[aria-current=page]{color:var(--fg);background:var(--sunken)}
main{padding-bottom:40px}
.hero{position:relative;text-align:center;padding:56px 0 32px}
.hero::before{content:"";position:absolute;inset:0;z-index:-1;
background-image:radial-gradient(var(--dots) 1px,transparent 1px);background-size:22px 22px;
-webkit-mask-image:radial-gradient(ellipse 70% 80% at 50% 30%,#000 30%,transparent 75%);
mask-image:radial-gradient(ellipse 70% 80% at 50% 30%,#000 30%,transparent 75%)}
.eyebrow{display:inline-flex;align-items:center;gap:8px;margin:0 0 18px;font-size:13px;
color:var(--muted);padding:5px 14px;border:1px solid var(--line);border-radius:999px;
background:var(--surface)}
.eyebrow .dot{width:7px;height:7px;border-radius:50%;background:var(--accent)}
h1{font-size:clamp(32px,5vw,52px);line-height:1.05;letter-spacing:-.045em;font-weight:700;
margin:0 0 10px}
.dateline{margin:0;color:var(--muted);font-size:14px}
.note{display:inline-flex;gap:10px;align-items:flex-start;margin:18px auto 0;padding:8px 14px;
background:var(--note);color:var(--note-fg);border-radius:12px;font-size:14px;text-align:left}
.note b{flex:none}
.note span{color:var(--fg)}
.lead{margin:22px auto 0;max-width:40em;font-size:19px;line-height:1.5;color:var(--muted)}
.lead b{color:var(--fg);font-weight:650}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:20px}
.figures{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;
margin:0 0 12px}
.fig{padding:20px}
.fig span{display:block;color:var(--muted);font-size:13px;font-weight:600}
.fig b{display:block;font-size:40px;line-height:1.1;font-weight:700;letter-spacing:-.035em;
margin-top:8px;font-variant-numeric:tabular-nums}
.fig .delta{display:inline-block;margin-top:8px;font-size:12px;font-weight:650;padding:2px 9px;
border-radius:999px;background:var(--sunken);color:var(--muted)}
.fig .delta.up{color:var(--up);background:var(--accent-soft)}
.fig .delta.down{color:var(--down)}
.box{padding:24px;margin-top:12px}
h2{display:flex;align-items:center;gap:10px;font-size:22px;letter-spacing:-.025em;margin:0}
h2 .num{font:600 12px var(--mono);color:var(--accent);background:var(--accent-soft);
padding:2px 8px;border-radius:6px}
.sub{margin:4px 0 18px;color:var(--muted);font-size:14px}
h3{font-size:13px;font-weight:650;color:var(--muted);margin:28px 0 12px}
.chart{display:block;width:100%;height:160px}
.chart .cur{fill:var(--accent)}
.chart .prev{fill:var(--bar-prev)}
.chart rect:hover{opacity:.75}
.axis{display:flex;justify-content:space-between;color:var(--faint);font-size:12px;margin-top:6px}
.legend{display:flex;gap:16px;color:var(--muted);font-size:12.5px;margin-top:10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;
vertical-align:-1px}
.legend .cur{background:var(--accent)}
.legend .prev{background:var(--bar-prev)}
.bars{display:grid;gap:12px}
.bar-row{display:grid;grid-template-columns:minmax(120px,190px) 1fr 52px 44px;gap:14px;
align-items:center;font-variant-numeric:tabular-nums}
.bar-row .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar-row .v{text-align:right;font-weight:650}
.bar-row .p{text-align:right;color:var(--faint);font-size:13px}
.hbar{display:block;width:100%;height:8px}
.hbar .track{fill:var(--sunken)}
.hbar .fill{fill:var(--accent)}
.us .name{font-weight:650}
.us .name::after{content:"You";margin-left:8px;font-size:11px;font-weight:650;color:var(--accent);
background:var(--accent-soft);padding:2px 8px;border-radius:999px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:10px 0;border-bottom:1px solid var(--line)}
tr:last-child td{border-bottom:0}
th{color:var(--muted);font-weight:600;font-size:12.5px}
td.n,th.n{text-align:right;padding-left:16px}
td code{font:13px var(--mono)}
.up{color:var(--up)}
.down{color:var(--down)}
ul.gaps{list-style:none;padding:0;margin:0}
.gaps li{padding:10px 0;border-bottom:1px solid var(--line)}
.gaps li:last-child{border-bottom:0}
.gaps small{display:block;color:var(--muted);font-size:13px}
.empty{padding:18px;border-radius:14px;background:var(--sunken);color:var(--muted)}
.empty b{display:block;color:var(--fg);margin-bottom:2px}
.foot{margin-top:18px;color:var(--faint);font-size:13px}
footer{margin:40px 0 0;padding-top:18px;border-top:1px solid var(--line);color:var(--faint);
font-size:13px}
@media (max-width:640px){
.wrap{padding:0 16px}.hero{padding:36px 0 24px}.box{padding:18px}
.figures{grid-template-columns:repeat(2,minmax(0,1fr))}.fig b{font-size:32px}
.bar-row{grid-template-columns:100px 1fr 44px}.bar-row .p{display:none}}
"""

REPORT_CSP = (
    "default-src 'none'; "
    f"style-src {_sha256(_CSS)}; "
    "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

_ICONS = {
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "chart": '<path d="M4 20V11M10 20V5M16 20v-6M21 20H3"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/>'
    '<circle cx="12" cy="12" r="3"/>',
}


def _icon(name: str) -> str:
    return f"<svg class='i' viewBox='0 0 24 24' aria-hidden='true'>{_ICONS[name]}</svg>"


def _day(iso: str, year: bool = False) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d:%b}" + (f" {d.year}" if year else "")


def _cls(v: float | None) -> str:
    return "" if not v else ("up" if v > 0 else "down")


def _delta(text: str, value: float | None) -> str:
    arrow = "" if not value else ("↑ " if value > 0 else "↓ ")
    return (
        f"<span class='delta {_cls(value)}'>{arrow}{html.escape(text.lstrip('+-'))}</span>"
        if value
        else f"<span class='delta'>{html.escape(text)}</span>"
    )


def _pct_change(cur: int, prev: int) -> float | None:
    return 100.0 * (cur - prev) / prev if prev else None


def _hbar(pct: float) -> str:
    pct = max(0.0, min(100.0, pct))
    return (
        "<svg class='hbar' viewBox='0 0 100 8' preserveAspectRatio='none' aria-hidden='true'>"
        "<rect class='track' width='100' height='8' rx='4'/>"
        f"<rect class='fill' width='{pct:.1f}' height='8' rx='4'/></svg>"
    )


def _chart(daily: list[dict], start: str) -> str:
    e = html.escape
    width, height, gap = 560, 150, 6
    n = len(daily)
    bar_w = (width - gap * (n - 1)) / n
    top = max(d["ai_sessions"] for d in daily) or 1
    rects = []
    for i, d in enumerate(daily):
        h = max(2.0, round(d["ai_sessions"] / top * (height - 8), 1))
        cls = "cur" if d["date"] >= start else "prev"
        rects.append(
            f"<rect class='{cls}' x='{i * (bar_w + gap):.1f}' y='{height - h}' "
            f"width='{bar_w:.1f}' height='{h}' rx='3'><title>{e(_day(d['date']))}: "
            f"{d['ai_sessions']} AI sessions of {d['sessions']}</title></rect>"
        )
    total = sum(d["ai_sessions"] for d in daily)
    return (
        f"<svg class='chart' viewBox='0 0 {width} {height}' preserveAspectRatio='none' "
        f"role='img' aria-label='AI-referred sessions per day over 14 days, {total} in "
        f"total'>{''.join(rects)}</svg>"
        f"<div class='axis'><span>{e(_day(daily[0]['date']))}</span>"
        f"<span>{e(_day(start))}</span><span>{e(_day(daily[-1]['date']))}</span></div>"
        "<div class='legend'><span><i class='cur'></i>This week</span>"
        "<span><i class='prev'></i>Week before</span></div>"
    )


def _lead(v: dict | None, t: dict | None) -> str:
    e = html.escape
    parts = []
    if v:
        delta = v["brand_change"]
        change = (
            "" if delta is None else f", {'up' if delta >= 0 else 'down'} {abs(delta):.1f} points"
        )
        parts.append(
            f"<b>{e(v['brand'])}</b> was named in <b>{v['brand_rate']}%</b> of AI answers{change}."
        )
    if t:
        c, p = t["current"], t["previous"]
        pct = _pct_change(c["ai_sessions"], p["ai_sessions"])
        trend = (
            ""
            if pct is None
            else f", {'up' if pct >= 0 else 'down'} {abs(pct):.0f}% on the week before"
        )
        parts.append(
            f"AI assistants sent <b>{c['ai_sessions']:,}</b> visits, "
            f"<b>{c['ai_share']}%</b> of all traffic{trend}."
        )
    if not parts:
        return "Nothing to report yet."
    return " ".join(parts)


def to_html(r: dict) -> str:
    e = html.escape
    v, t = r["visibility"], r["traffic"]
    home = r.get("home")
    generated = date.fromisoformat(r["generated"])
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>GEO weekly report {e(r['generated'])}</title><style>{_CSS}</style></head><body>"
        "<header class='top'><div class='wrap'>"
        + (f"<a class='brand' href='{e(home)}'>" if home else "<span class='brand'>")
        + f"<span class='logo' aria-hidden='true'>{_icon('check')}</span>geo-gate"
        + ("</a>" if home else "</span>")
        + (
            f"<nav><a href='{e(home)}'>Try the checker</a>"
            f"<a href='{e(home)}report' aria-current='page'>Weekly report</a></nav>"
            if home
            else ""
        )
        + "</div></header><main class='wrap'><div class='hero'>"
        f"<p class='eyebrow'><span class='dot'></span>Weekly briefing &middot; Week "
        f"{generated.isocalendar().week}</p>"
        "<h1>GEO weekly report</h1>"
        f"<p class='dateline'>Generated {e(_day(r['generated'], year=True))}"
        + (
            f" &middot; Traffic for {e(_day(t['start']))} to {e(_day(t['end'], year=True))}"
            if t
            else ""
        )
        + "</p>"
    ]
    if r.get("notice"):
        parts.append(f"<p class='note' role='note'><b>Note:</b><span>{e(r['notice'])}</span></p>")
    parts.append(f"<p class='lead'>{_lead(v, t)}</p></div>")

    figures = []
    if v:
        figures.append(
            (
                f"{v['brand_rate']}%",
                f"of AI answers name {e(v['brand'])}",
                _delta(_signed(v["brand_change"]), v["brand_change"]),
            )
        )
        figures.append((str(v["brand_cited"]), f"times {e(v['brand'])} was cited", ""))
    if t:
        c, p = t["current"], t["previous"]
        change = _pct_change(c["ai_sessions"], p["ai_sessions"])
        figures.append(
            (
                f"{c['ai_sessions']:,}",
                "visits from AI assistants",
                _delta(_change(c["ai_sessions"], p["ai_sessions"]), change),
            )
        )
        share_change = round(c["ai_share"] - p["ai_share"], 1)
        figures.append(
            (f"{c['ai_share']}%", "of all traffic", _delta(_signed(share_change), share_change))
        )
        if c["ai_sessions"]:
            figures.append(
                (
                    f"{round(100 * c['ai_engaged'] / c['ai_sessions'])}%",
                    "of AI visits were engaged",
                    "",
                )
            )
        if c["ai_key_events"]:
            figures.append((str(c["ai_key_events"]), "key events from AI visits", ""))
    if figures:
        parts.append(
            "<div class='figures'>"
            + "".join(
                f"<div class='tile fig'><span>{s}</span><b>{b}</b>{d}</div>" for b, s, d in figures
            )
            + "</div>"
        )

    parts.append(
        "<section class='tile box'><h2><span class='num'>01</span>AI search visibility</h2>"
    )
    if v:
        parts.append(
            f"<p class='sub'>How often AI search names each company across "
            f"{v['answered']} buyer questions.</p>"
        )
        if v["small_sample"]:
            parts.append(
                f"<p class='note' role='note'><b>Heads up</b>"
                f"<span>{e(_small_note(v['answered']))}</span></p>"
            )
        parts.append(
            "<h3>Share of answers</h3><div class='bars'>"
            + "".join(
                f"<div class='bar-row{' us' if s['is_brand'] else ''}'>"
                f"<span class='name'>{e(s['entity'])}</span>{_hbar(s['rate'])}"
                f"<span class='v'>{s['rate']}%</span>"
                f"<span class='p {_cls(s['change'])}'>{e(_signed(s['change'], ''))}</span></div>"
                for s in v["share"]
            )
            + "</div>"
        )
        parts.append(
            "<h3>Named first and cited</h3><table><tr><th>Company</th>"
            "<th class='n'>Named first</th><th class='n'>Cited</th></tr>"
            + "".join(
                f"<tr><td>{e(s['entity'])}</td><td class='n'>{s['first']}</td>"
                f"<td class='n'>{s['cited']}</td></tr>"
                for s in v["share"]
            )
            + "</table>"
        )
        parts.append(
            "<h3>By topic</h3><table><tr><th>Topic</th><th class='n'>Answers</th>"
            f"<th class='n'>Named {e(v['brand'])}</th></tr>"
            + "".join(
                f"<tr><td>{e(x['topic'] or '-')}</td><td class='n'>{x['answers']}</td>"
                f"<td class='n'>{x['rate']}%</td></tr>"
                for x in v["by_topic"]
            )
            + "</table>"
        )
        if v["gaps"]:
            parts.append(
                "<h3>Gaps: competitors named, you were not</h3><ul class='gaps'>"
                + "".join(
                    f"<li>{e(g['prompt'])}<small>{e(g['competitors'])}</small></li>"
                    for g in v["gaps"]
                )
                + "</ul>"
            )
        if v["domains"]:
            top = max(d["citations"] for d in v["domains"]) or 1
            parts.append(
                "<h3>Most-cited sources</h3><div class='bars'>"
                + "".join(
                    f"<div class='bar-row'><span class='name'>{e(d['domain'])}</span>"
                    f"{_hbar(100 * d['citations'] / top)}<span class='v'>{d['citations']}</span>"
                    "<span class='p'></span></div>"
                    for d in v["domains"]
                )
                + "</div>"
            )
        run = v["run"]
        parts.append(
            f"<p class='foot'>Run {run['id']} on {e(run['started_at'])} with "
            f"{e(run['model'] or '')}: {run['prompts']} prompts, {run['errors']} errors,"
            f" {run['searches']} searches, about ${v['cost_usd']}.</p>"
        )
    else:
        parts.append(
            "<p class='sub'>How often AI search names each company.</p>"
            "<div class='empty'><b>No tracker runs yet</b>Each week the tracker asks AI "
            "search the same buyer questions and records which companies it names. "
            "It needs a model, which this deployment does not have configured.</div>"
        )
    parts.append("</section>")

    parts.append(
        "<section class='tile box'><h2><span class='num'>02</span>Traffic from AI assistants</h2>"
    )
    if t:
        c = t["current"]
        parts.append(
            f"<p class='sub'>Visits that GA4 attributes to ChatGPT, Perplexity, Gemini, "
            f"Claude and other assistants: {c['ai_sessions']:,} of {c['sessions']:,} "
            "sessions this week.</p>"
        )
        if t.get("daily"):
            parts.append("<h3>Per day</h3>" + _chart(t["daily"], t["start"]))
        if t["sources"]:
            total = sum(s["sessions"] for s in t["sources"]) or 1
            parts.append(
                "<h3>Where they came from</h3><div class='bars'>"
                + "".join(
                    f"<div class='bar-row'><span class='name'>{e(s['source'])}</span>"
                    f"{_hbar(100 * s['sessions'] / total)}<span class='v'>{s['sessions']}</span>"
                    f"<span class='p'>{round(100 * s['sessions'] / total)}%</span></div>"
                    for s in t["sources"]
                )
                + "</div>"
            )
        if t["pages"]:
            events = any(x["key_events"] for x in t["pages"])
            parts.append(
                "<h3>Where they landed</h3><table><tr><th>Page</th>"
                "<th class='n'>Sessions</th>"
                + ("<th class='n'>Key events</th>" if events else "")
                + "</tr>"
                + "".join(
                    f"<tr><td><code>{e(x['page_path'])}</code></td>"
                    f"<td class='n'>{x['sessions']}</td>"
                    + (f"<td class='n'>{x['key_events']}</td>" if events else "")
                    + "</tr>"
                    for x in t["pages"]
                )
                + "</table>"
            )
    else:
        parts.append(
            "<div class='empty'><b>No GA4 data loaded.</b>Drop a GA4 export into the "
            "data bucket's ga4/ folder, or run <code>geo-gate import-ga4</code>.</div>"
        )
    parts.append(
        "</section><footer>Made with geo-gate &middot; Visibility from AI web search "
        "answers &middot; Traffic from Google Analytics 4</footer></main></body></html>"
    )
    return "".join(parts)
