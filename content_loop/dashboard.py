"""Read-only dashboard for the weekly runs: one Lambda behind a function URL, no JavaScript.

It reads ``runs/*.json`` (written by ``aws_lambda.run``) and renders server-side HTML. Access is
by a token kept in SSM: open ``/?token=...`` once, a cookie keeps you signed in. Every value that
comes from content, Search Console or competitor pages is HTML-escaped.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
from typing import Any, Protocol

DATE = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
COOKIE = "cl_session"
HEADERS = {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-store",
    "content-security-policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


class RunSource(Protocol):
    def get(self, name: str) -> dict[str, Any] | None: ...
    def dates(self) -> list[str]: ...


class S3Runs:
    def __init__(self, bucket: str, client: Any = None):
        if client is None:
            import boto3

            client = boto3.client("s3")
        self.bucket, self._s3 = bucket, client

    def get(self, name: str) -> dict[str, Any] | None:
        try:
            body = self._s3.get_object(Bucket=self.bucket, Key=f"runs/{name}.json")["Body"].read()
        except self._s3.exceptions.NoSuchKey:
            return None
        data = json.loads(body)
        return data if isinstance(data, dict) else None

    def dates(self) -> list[str]:
        keys: list[str] = []
        for page in self._s3.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix="runs/"
        ):
            keys += [o["Key"] for o in page.get("Contents", [])]
        found = (k.removeprefix("runs/").removesuffix(".json") for k in keys)
        return sorted((d for d in found if DATE.match(d)), reverse=True)


# --------------------------------------------------------------------------- html helpers


def e(value: object) -> str:
    return html.escape(str(value), quote=True)


def pct(prev: float, cur: float) -> str:
    if not prev:
        return "new" if cur else "0%"
    return f"{(cur - prev) / prev:+.0%}"


def diff_html(diff: str) -> str:
    out = []
    for line in diff.splitlines():
        cls = (
            "add"
            if line.startswith("+") and not line.startswith("+++")
            else ("del" if line.startswith("-") and not line.startswith("---") else "")
        )
        out.append(f'<span class="{cls}">{e(line)}</span>' if cls else e(line))
    return "\n".join(out)


def mark_link(text: str) -> str:
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"<mark>\1</mark>", e(text))


STYLE = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#16181d;--mute:#5d6470;--line:#e3e6eb;--accent:#2457d6;
--bad:#b3261e;--good:#18794e;--warn:#9a6700}
@media(prefers-color-scheme:dark){:root{--bg:#101216;--card:#181b21;--ink:#e8eaee;--mute:#9aa2af;
--line:#272b33;--accent:#7ea3ff;--bad:#ff8a80;--good:#5fd39a;--warn:#e3b341}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:62rem;margin:0 auto;padding:1.5rem 1rem 4rem}
header{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:baseline;justify-content:space-between}
h1{font-size:1.4rem;margin:0}h2{font-size:1.05rem;margin:2rem 0 .75rem}
.sub{color:var(--mute);font-size:.9rem}
.banner{border:1px solid var(--warn);color:var(--warn);border-radius:8px;padding:.6rem .9rem;margin:1rem 0}
.banner.err{border-color:var(--bad);color:var(--bad)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(10rem,1fr));gap:.75rem;margin-top:1rem}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.8rem 1rem}
.tile b{display:block;font-size:1.7rem;line-height:1.2}.tile span{color:var(--mute);font-size:.85rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:.6rem}
details>summary{cursor:pointer;list-style:none;padding:.8rem 1rem;display:grid;
grid-template-columns:1fr auto;gap:.2rem 1rem}
details>summary::-webkit-details-marker{display:none}
.url{font-weight:600;word-break:break-all}.nums{color:var(--mute);font-size:.85rem;text-align:right}
.badge{font-size:.72rem;border:1px solid var(--line);border-radius:99px;padding:.05rem .5rem;
margin-left:.5rem;color:var(--mute);white-space:nowrap}
.down{color:var(--bad)}.body{padding:0 1rem 1rem;border-top:1px solid var(--line)}
table{width:100%;border-collapse:collapse;font-size:.88rem;margin:.5rem 0}
th,td{text-align:left;padding:.35rem .5rem;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:500}td.n{text-align:right;white-space:nowrap}
pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:.7rem;overflow:auto;
font-size:.8rem;line-height:1.45;white-space:pre-wrap}
.add{color:var(--good)}.del{color:var(--bad)}mark{background:transparent;color:var(--accent);
font-weight:600;border-bottom:2px solid var(--accent)}
ul{margin:.3rem 0 .6rem 1.1rem;padding:0}.lbl{color:var(--mute);font-size:.8rem;margin-top:.8rem}
nav a{color:var(--accent);margin-right:.8rem;font-size:.9rem}nav a.cur{font-weight:700}
.empty{color:var(--mute);padding:1rem;text-align:center}
"""


def tile(value: object, label: str) -> str:
    return f'<div class="tile"><b>{e(value)}</b><span>{e(label)}</span></div>'


def render_finding(f: dict[str, Any]) -> str:
    cur, prev = f["current"], f["previous"]
    queries = "".join(
        f"<tr><td>{e(q['query'])}</td><td class=n>{q['previous']['clicks']:.0f} → "
        f"{q['current']['clicks']:.0f}</td><td class=n>{q['previous']['position']:.1f} → "
        f"{q['current']['position']:.1f}</td></tr>"
        for q in f["queries"]
    )
    gaps = ""
    if f["missing_subtopics"]:
        gaps += "<div class=lbl>Missing subtopics</div><ul>"
        gaps += "".join(f"<li>{e(t)}</li>" for t in f["missing_subtopics"]) + "</ul>"
    if f["outdated_facts"]:
        gaps += "<div class=lbl>Outdated facts</div><ul>"
        gaps += (
            "".join(
                f"<li>{e(o['text'])} <span class=sub>({e(o['reason'])})</span></li>"
                for o in f["outdated_facts"]
            )
            + "</ul>"
        )
    if f["format_mismatches"]:
        gaps += "<div class=lbl>Format mismatches</div><ul>"
        gaps += "".join(f"<li>{e(t)}</li>" for t in f["format_mismatches"]) + "</ul>"
    edits = ""
    if f["edits"]:
        edits = (
            "<div class=lbl>Proposed edits</div><ul>"
            + "".join(f"<li><code>{e(x['kind'])}</code> {e(x['note'])}</li>" for x in f["edits"])
            + "</ul>"
        )
    diff = (
        f"<div class=lbl>Diff for review</div><pre>{diff_html(f['diff'])}</pre>"
        if f["diff"]
        else ""
    )
    note = f"<p class=sub>{e(f['note'])}</p>" if f["note"] else ""
    merge = f'<div class="banner">{e(f["merge"])}</div>' if f["merge"] else ""
    return (
        f'<details class="card"><summary><span><span class=url>{e(f["url"])}</span>'
        f"<span class=badge>{e(f['kind'].replace('_', ' '))}</span></span>"
        f'<span class="nums down">clicks {cur["clicks"]:.0f} ({pct(prev["clicks"], cur["clicks"])}) · '
        f"position {prev['position']:.1f} → {cur['position']:.1f}</span></summary>"
        f"<div class=body><p>{e(f['reason'])}</p>{merge}"
        "<div class=lbl>Declining queries</div><table><tr><th>Query</th>"
        f"<th class=n>Clicks</th><th class=n>Position</th></tr>{queries}</table>"
        f"{gaps}{edits}{note}{diff}</div></details>"
    )


def render_links(links: list[dict[str, Any]]) -> str:
    rows = "".join(
        f"<tr><td>{e(x['direction'])}</td><td>{e(x['source'])} → {e(x['target'])}</td>"
        f"<td>{mark_link(x['after'])}</td><td class=n>{x['score']:.2f}</td></tr>"
        for x in links
    )
    return (
        "<div class=card><table><tr><th>Direction</th><th>From → to</th>"
        f"<th>Paragraph with link</th><th class=n>Score</th></tr>{rows}</table></div>"
    )


def render(run: dict[str, Any] | None, dates: list[str]) -> str:
    if run is None:
        body = '<div class="card empty">No runs yet. The first scheduled run is on Monday.</div>'
        title = "content-loop"
    else:
        nav = "".join(
            f'<a href="/?run={e(d)}"{" class=cur" if d == run["date"] else ""}>{e(d)}</a>'
            for d in dates[:12]
        )
        merges = sum(1 for f in run["decaying"] if f["merge"])
        banner = ""
        if run.get("source") == "demo":
            banner += (
                '<div class="banner">Demo data: the example posts with sample Search Console '
                "numbers, run through the real pipeline. Not from a live site.</div>"
            )
        if run.get("error"):
            banner += f'<div class="banner err">Last run failed: {e(run["error"])}</div>'
        if run.get("note"):
            banner += f'<div class="banner">{e(run["note"])}</div>'
        findings = "".join(render_finding(f) for f in run["decaying"]) or (
            '<div class="card empty">No decaying pages in this run.</div>'
        )
        links = (
            render_links(run["links"])
            if run["links"]
            else ('<div class="card empty">No new link suggestions.</div>')
        )
        body = (
            f"<header><h1>content-loop</h1><span class=sub>{e(run['site'] or 'no site set')}"
            f" · run of {e(run['date'])}</span></header><nav>{nav}</nav>{banner}"
            '<div class="tiles">'
            + tile(run["articles"], "articles indexed")
            + tile(len(run["decaying"]), "decaying pages")
            + tile(len(run["links"]), "link suggestions")
            + tile(merges, "merge warnings")
            + "</div>"
            f"<h2>Decaying pages</h2>{findings}<h2>Internal link suggestions</h2>{links}"
        )
        title = f"content-loop · {run['date']}"
    return (
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
        f'content="width=device-width,initial-scale=1"><meta name=robots content=noindex>'
        f"<title>{e(title)}</title><style>{STYLE}</style></head><body><main>{body}</main></body></html>"
    )


# --------------------------------------------------------------------------- handler


def session_value(token: str) -> str:
    return hashlib.sha256(f"content-loop:{token}".encode()).hexdigest()


def respond(
    status: int, body: str, extra: dict[str, str] | None = None, cookies: list[str] | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "statusCode": status,
        "headers": {**HEADERS, **(extra or {})},
        "body": body,
    }
    if cookies:
        out["cookies"] = cookies
    return out


def handle(event: dict[str, Any], token: str | None, runs: RunSource) -> dict[str, Any]:
    if not token:
        return respond(503, "Dashboard token is not configured.")
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method not in ("GET", "HEAD"):
        return respond(405, "Method not allowed")
    query = event.get("queryStringParameters") or {}
    path = event.get("rawPath", "/")
    given = query.get("token", "")
    if given and hmac.compare_digest(given.encode(), token.encode()):
        cookie = f"{COOKIE}={session_value(token)}; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Strict"
        return respond(302, "", {"location": path}, [cookie])
    jar = {c.split("=", 1)[0].strip(): c.split("=", 1)[-1] for c in event.get("cookies") or []}
    if not hmac.compare_digest(jar.get(COOKIE, "").encode(), session_value(token).encode()):
        return respond(401, "Sign in by opening this page with ?token=<your dashboard token>.")
    name = query.get("run", "latest")
    if name != "latest" and not DATE.match(name):
        return respond(400, "Bad run id")
    run = runs.get(name)
    if path == "/api/latest":
        return respond(200, json.dumps(run or {}), {"content-type": "application/json"})
    return respond(200, render(run, runs.dates()))


_token_cache: list[str] = []


def _token() -> str | None:
    if "DASHBOARD_TOKEN" in os.environ:
        return os.environ["DASHBOARD_TOKEN"]
    if not _token_cache:
        import boto3

        try:
            resp = boto3.client("ssm").get_parameter(
                Name=os.environ["TOKEN_PARAM"], WithDecryption=True
            )
        except Exception:
            return None
        _token_cache.append(resp["Parameter"]["Value"])
    return _token_cache[0]


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    return handle(event, _token(), S3Runs(os.environ["BUCKET"]))
