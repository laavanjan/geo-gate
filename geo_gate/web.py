"""The public "Try it" page served at ``/``.

It posts to ``/api/try``, which runs the rule checks only (no model, no cost), and
renders the findings in the browser. Every value from the server is written with
``textContent``, never as HTML, and the page is served with a strict CSP that
allows exactly this page's inline script and style by hash.

A check of a URL can be shared: ``/?url=https://example.com/`` runs it on load.
"""

from __future__ import annotations

import base64
import hashlib

EXAMPLE_DRAFT = """---
title: "AI"
slug: AI_Post
schema: '{"@context": "https://schema.org", "@type": "BlogPosting", "headline": "AI" '
---

# Our new AI platform is here

Our platform is the fastest AI platform on the market, trusted by 90% of the world's banks.
Customers see a 10x return in the first month. TODO: add customer quote.

#### Features

[Click here](http://example.com/signup) to get started, or [read more](#).

![](images/hero.png)
"""

STYLE = """
:root{color-scheme:light dark;
--fg:#18202f;--muted:#5b6578;--faint:#8a93a6;--line:#e3e7ee;--bg:#f7f8fb;--card:#fff;
--accent:#0b6bcb;--accent-soft:#e8f1fc;--accent-fg:#fff;
--error:#c2372b;--error-soft:#fdecea;--warn:#9a5b00;--warn-soft:#fff4e0;
--info:#4b5a72;--info-soft:#eef1f6;--ok:#1a7f37;--ok-soft:#e6f4ea;
--shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.08);--radius:12px}
@media (prefers-color-scheme:dark){:root{
--fg:#e7eaf0;--muted:#a2abbd;--faint:#7b8496;--line:#2a3140;--bg:#0f131a;--card:#171c25;
--accent:#5aa9ff;--accent-soft:#16263b;--accent-fg:#0b1320;
--error:#ff7b72;--error-soft:#3a1d1c;--warn:#e3b341;--warn-soft:#352a12;
--info:#a2abbd;--info-soft:#1f2531;--ok:#4ac26b;--ok-soft:#14301d;--shadow:none}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
color:var(--fg);background:var(--bg)}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{max-width:920px;margin:0 auto;padding:0 20px}
header{border-bottom:1px solid var(--line);background:var(--card)}
header .wrap{display:flex;align-items:center;justify-content:space-between;height:56px}
.brand{font-weight:700;letter-spacing:-.01em;text-decoration:none;color:var(--fg)}
.brand span{color:var(--accent)}
header nav{display:flex;gap:18px;font-size:14px}
header nav a{color:var(--muted);text-decoration:none}
header nav a:hover,header nav a[aria-current=page]{color:var(--fg)}
.hero{padding:36px 0 20px}
h1{font-size:30px;line-height:1.2;letter-spacing:-.02em;margin:0 0 8px}
.lede{color:var(--muted);margin:0;max-width:64ch}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
box-shadow:var(--shadow)}
.input{padding:6px 16px 16px}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin:0 -16px 14px;
padding:0 12px}
.tab{appearance:none;border:0;background:none;color:var(--muted);font:inherit;
font-weight:600;padding:12px 10px 10px;border-bottom:2px solid transparent;cursor:pointer}
.tab[aria-selected=true]{color:var(--fg);border-bottom-color:var(--accent)}
label.hint{display:block;margin:0 0 6px}
.hint{color:var(--muted);font-size:13px}
textarea,input[type=url],select{font:inherit;color:var(--fg);background:var(--bg);
border:1px solid var(--line);border-radius:8px}
textarea{width:100%;min-height:220px;padding:12px;resize:vertical;
font:13px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}
input[type=url]{width:100%;padding:11px 12px;font-size:15px}
select{padding:6px 8px;font-size:14px}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}
.spacer{flex:1}
.chip{appearance:none;border:1px solid var(--line);background:var(--card);color:var(--fg);
font:inherit;font-size:13px;padding:5px 11px;border-radius:999px;cursor:pointer}
.chip:hover{border-color:var(--accent);color:var(--accent)}
.primary{appearance:none;border:0;background:var(--accent);color:var(--accent-fg);
font:inherit;font-weight:650;padding:10px 20px;border-radius:8px;cursor:pointer;
display:inline-flex;align-items:center;gap:8px}
.primary:disabled{opacity:.7;cursor:progress}
.spinner{width:14px;height:14px;border:2px solid currentColor;border-right-color:transparent;
border-radius:50%;animation:spin .7s linear infinite;display:none}
.busy .spinner{display:inline-block}
@keyframes spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.spinner{animation:none}}
kbd{font:12px ui-monospace,Consolas,monospace;border:1px solid var(--line);
border-bottom-width:2px;border-radius:4px;padding:0 4px;color:var(--muted)}
#status{min-height:1.5em;margin:14px 2px 0;color:var(--muted)}
#status.error{color:var(--error)}
#result{margin-top:8px}
.summary{display:grid;grid-template-columns:auto 1fr auto;gap:20px;align-items:center;
padding:20px}
.ring{position:relative;width:88px;height:88px}
.ring svg{transform:rotate(-90deg)}
.ring .track{stroke:var(--line)}
.ring b{position:absolute;inset:0;display:grid;place-items:center;font-size:26px;
font-variant-numeric:tabular-nums}
.verdict{font-size:20px;font-weight:700;margin:0 0 2px}
.verdict.pass{color:var(--ok)}.verdict.fail{color:var(--error)}
.meta{color:var(--muted);font-size:14px;margin:0}
.actions{display:flex;flex-direction:column;gap:8px;align-items:flex-end}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 6px}
.filter{appearance:none;border:1px solid var(--line);background:var(--card);
color:var(--muted);font:inherit;font-size:13px;font-weight:600;padding:6px 12px;
border-radius:999px;cursor:pointer}
.filter[aria-pressed=true]{background:var(--accent-soft);color:var(--fg);
border-color:var(--accent)}
.filter .n{font-variant-numeric:tabular-nums;margin-left:4px;color:var(--faint)}
.group{margin-top:18px}
.group h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);
margin:0 0 8px}
.finding{display:grid;grid-template-columns:76px 1fr;gap:4px 14px;padding:14px 16px;
border-top:1px solid var(--line)}
.finding:first-of-type{border-top:0}
.pill{justify-self:start;align-self:start;font-size:11px;line-height:18px;font-weight:700;
text-transform:uppercase;letter-spacing:.04em;padding:1px 8px;border-radius:999px;
margin-top:2px;white-space:nowrap}
.pill.error{color:var(--error);background:var(--error-soft)}
.pill.warn{color:var(--warn);background:var(--warn-soft)}
.pill.info{color:var(--info);background:var(--info-soft)}
.msg{word-break:break-word}
.fix{color:var(--muted);font-size:14px;margin-top:2px}
.fix b{color:var(--fg);font-weight:600}
.id{font:12px ui-monospace,Consolas,monospace;color:var(--faint);margin-top:4px}
.empty{padding:22px;text-align:center;color:var(--muted)}
details.about{margin:28px 0 0;padding:14px 16px}
details.about summary{cursor:pointer;font-weight:600}
details.about ul{margin:10px 0 0;padding-left:20px;color:var(--muted)}
footer{margin:40px 0 48px;color:var(--faint);font-size:13px}
@media (max-width:640px){
h1{font-size:24px}.summary{grid-template-columns:auto 1fr}
.actions{grid-column:1/-1;flex-direction:row;align-items:center}
.finding{grid-template-columns:1fr}header nav{gap:12px}}
"""

SCRIPT = """
const $ = (id) => document.getElementById(id);
const SEV_ORDER = {error: 0, warn: 1, info: 2};
const SEV_LABEL = {error: "Error", warn: "Warning", info: "Tip"};
const AREAS = [
  ["seo", "Search basics"], ["content", "Content"], ["links", "Links"],
  ["a11y", "Accessibility"], ["schema", "Structured data"], ["geo", "AI search (GEO)"],
  ["claims", "Claims"],
];
let mode = "draft";
let last = null;
let filter = "all";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function show(which) {
  mode = which;
  for (const name of ["draft", "url"]) {
    const tab = $("tab-" + name);
    tab.setAttribute("aria-selected", String(name === which));
    tab.tabIndex = name === which ? 0 : -1;
    $("panel-" + name).hidden = name !== which;
  }
  (which === "draft" ? $("draft") : $("url")).focus();
}
$("tab-draft").addEventListener("click", () => show("draft"));
$("tab-url").addEventListener("click", () => show("url"));
document.querySelector(".tabs").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    show(mode === "draft" ? "url" : "draft");
    $("tab-" + mode).focus();
  }
});
$("example").addEventListener("click", () => {
  $("draft").value = $("example-text").content.textContent;
  $("format").value = "markdown";
  run();
});
for (const chip of document.querySelectorAll("[data-url]")) {
  chip.addEventListener("click", () => { $("url").value = chip.dataset.url; run(); });
}

function ring(score) {
  const ns = "http://www.w3.org/2000/svg";
  const wrap = el("div", "ring");
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 88 88");
  svg.setAttribute("width", "88");
  svg.setAttribute("height", "88");
  svg.setAttribute("aria-hidden", "true");
  const r = 38, c = 2 * Math.PI * r;
  const color = score >= 90 ? "var(--ok)" : score >= 70 ? "var(--warn)" : "var(--error)";
  const parts = [["track", c]];
  if (score > 0) parts.push(["bar", c * score / 100]);  // a zero-length round cap is a dot
  for (const [cls, dash] of parts) {
    const circle = document.createElementNS(ns, "circle");
    circle.setAttribute("cx", "44"); circle.setAttribute("cy", "44");
    circle.setAttribute("r", String(r)); circle.setAttribute("fill", "none");
    circle.setAttribute("stroke-width", "8"); circle.setAttribute("class", cls);
    circle.setAttribute("stroke-linecap", "round");
    circle.setAttribute("stroke-dasharray", `${dash} ${c}`);
    if (cls === "bar") circle.setAttribute("stroke", color);
    svg.append(circle);
  }
  wrap.append(svg, el("b", "", String(score)));
  wrap.setAttribute("role", "img");
  wrap.setAttribute("aria-label", `Score ${score} out of 100`);
  return wrap;
}

function areaOf(check) {
  const prefix = check.split(".")[0];
  return AREAS.find(([key]) => key === prefix)?.[1] || "Other";
}

function render() {
  const result = last;
  const out = $("result");
  out.replaceChildren();
  if (!result) return;

  const summary = el("section", "card summary");
  summary.setAttribute("aria-label", "Result");
  const text = el("div");
  text.append(el("p", "verdict " + (result.passed ? "pass" : "fail"),
                 result.passed ? "Ready to publish" : "Not ready to publish"));
  const parts = [`${result.word_count} words`];
  if (result.title) parts.unshift(`"${result.title}"`);
  text.append(el("p", "meta", parts.join(" - ")));
  text.append(el("p", "meta", result.passed
    ? "No errors. Warnings and tips are worth a look before you publish."
    : "Fix the errors first; they block publishing."));
  const actions = el("div", "actions");
  const copy = el("button", "chip", "Copy as Markdown");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(asMarkdown(result));
    copy.textContent = "Copied";
    setTimeout(() => { copy.textContent = "Copy as Markdown"; }, 1500);
  });
  actions.append(copy);
  if (result.source && result.source !== "inline") {
    const share = el("button", "chip", "Copy share link");
    share.type = "button";
    share.addEventListener("click", async () => {
      const link = new URL(location.href);
      link.search = new URLSearchParams({url: result.source}).toString();
      await navigator.clipboard.writeText(link.toString());
      share.textContent = "Link copied";
      setTimeout(() => { share.textContent = "Copy share link"; }, 1500);
    });
    actions.append(share);
  }
  summary.append(ring(result.score), text, actions);
  out.append(summary);

  const counts = {error: 0, warn: 0, info: 0};
  for (const f of result.findings) counts[f.severity] += 1;
  const filters = el("div", "filters");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "Filter findings");
  for (const [key, label, n] of [["all", "All", result.findings.length],
      ["error", "Errors", counts.error], ["warn", "Warnings", counts.warn],
      ["info", "Tips", counts.info]]) {
    const b = el("button", "filter", label);
    b.type = "button";
    b.setAttribute("aria-pressed", String(filter === key));
    b.append(el("span", "n", String(n)));
    b.addEventListener("click", () => { filter = key; render(); });
    filters.append(b);
  }
  out.append(filters);

  const shown = result.findings
    .filter((f) => filter === "all" || f.severity === filter)
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);
  if (!shown.length) {
    const empty = el("div", "card empty",
      result.findings.length ? "Nothing in this group." : "No issues found. Nice work.");
    out.append(empty);
    return;
  }
  const groups = new Map();
  for (const f of shown) {
    const area = areaOf(f.check);
    if (!groups.has(area)) groups.set(area, []);
    groups.get(area).push(f);
  }
  const ordered = [...groups].sort((a, b) =>
    Math.min(...a[1].map((f) => SEV_ORDER[f.severity])) -
    Math.min(...b[1].map((f) => SEV_ORDER[f.severity])));
  for (const [area, items] of ordered) {
    const group = el("section", "group");
    group.append(el("h2", "", `${area} (${items.length})`));
    const list = el("div", "card");
    for (const f of items) {
      const row = el("div", "finding");
      row.append(el("span", "pill " + f.severity, SEV_LABEL[f.severity]));
      const body = el("div");
      body.append(el("div", "msg", f.message));
      if (f.fix) {
        const fix = el("div", "fix");
        fix.append(el("b", "", "Fix: "), document.createTextNode(f.fix));
        body.append(fix);
      }
      body.append(el("div", "id", f.check));
      row.append(body);
      list.append(row);
    }
    group.append(list);
    out.append(group);
  }
}

function asMarkdown(r) {
  const lines = [`## geo-gate check: ${r.score}/100, ${r.passed ? "ready" : "not ready"}`, ""];
  if (r.title) lines.push(`Page: "${r.title}" (${r.word_count} words)`, "");
  for (const f of [...r.findings].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity])) {
    lines.push(`- **${SEV_LABEL[f.severity]}** ${f.message}` + (f.fix ? ` Fix: ${f.fix}` : ""));
  }
  return lines.join("\\n");
}

async function run() {
  const payload = mode === "draft"
    ? {content: $("draft").value, format: $("format").value}
    : {url: $("url").value.trim()};
  if (!(payload.content || payload.url)) {
    $("status").textContent = mode === "draft" ? "Paste a draft first." : "Enter a URL first.";
    $("status").className = "error";
    return;
  }
  const button = $("run");
  button.disabled = true;
  button.classList.add("busy");
  $("label").textContent = "Checking...";
  $("status").textContent = payload.url ? "Fetching the page..." : "";
  $("status").className = "";
  try {
    const res = await fetch("api/try", {method: "POST",
      headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "The check failed (HTTP " + res.status + ").");
    $("status").textContent = "";
    last = data;
    filter = "all";
    render();
    $("result").scrollIntoView({behavior: "smooth", block: "start"});
  } catch (err) {
    $("status").textContent = err.message;
    $("status").className = "error";
  } finally {
    button.disabled = false;
    button.classList.remove("busy");
    $("label").textContent = "Check";
  }
}
$("run").addEventListener("click", run);
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") run();
});
$("url").addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });

const shared = new URLSearchParams(location.search).get("url");
if (shared) { show("url"); $("url").value = shared; run(); }
"""


def _sha256(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


CSP = (
    "default-src 'none'; "
    f"script-src {_sha256(SCRIPT)}; "
    f"style-src {_sha256(STYLE)}; "
    "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>geo-gate - check a draft before you publish</title>
<meta name="description" content="Paste a blog post or press release, or enter a URL, and get an
SEO, structured data and AI-search readiness score with a fix for every issue.">
<style>{STYLE}</style>
</head>
<body>
<header><div class="wrap">
<a class="brand" href="./">geo<span>-</span>gate</a>
<nav><a href="./" aria-current="page">Try it</a><a href="report">Weekly report</a>
<a href="https://github.com/laavanjan/geo-gate">GitHub</a></nav>
</div></header>

<main class="wrap">
<section class="hero">
<h1>Is this draft ready to publish?</h1>
<p class="lede">Paste a blog post or press release, or check a live page. You get a score
and a fix for every SEO, structured data, accessibility and AI-search issue.</p>
</section>

<section class="card input" aria-label="What to check">
<div class="tabs" role="tablist">
<button class="tab" id="tab-draft" role="tab" aria-selected="true"
 aria-controls="panel-draft" type="button">Paste a draft</button>
<button class="tab" id="tab-url" role="tab" aria-selected="false" aria-controls="panel-url"
 tabindex="-1" type="button">Check a URL</button>
</div>
<div id="panel-draft" role="tabpanel" aria-labelledby="tab-draft">
<label class="hint" for="draft">Markdown with YAML front matter, or HTML</label>
<textarea id="draft" spellcheck="false"
 placeholder="---&#10;title: ...&#10;description: ...&#10;---&#10;&#10;Your post"></textarea>
<div class="row"><label class="hint" for="format">Format</label>
<select id="format"><option value="markdown">Markdown</option>
<option value="html">HTML</option></select>
<span class="spacer"></span>
<button class="chip" id="example" type="button">Try an example with problems</button></div>
</div>
<div id="panel-url" role="tabpanel" aria-labelledby="tab-url" hidden>
<label class="hint" for="url">Any public page</label>
<input id="url" type="url" placeholder="https://" autocomplete="url">
<div class="row"><span class="hint">Try:</span>
<button class="chip" type="button" data-url="https://h2o.ai/">h2o.ai</button>
<button class="chip" type="button" data-url="https://www.python.org/">python.org</button>
</div>
</div>
<div class="row"><button class="primary" id="run" type="button">
<span class="spinner" aria-hidden="true"></span><span id="label">Check</span></button>
<span class="hint"><kbd>Ctrl</kbd> + <kbd>Enter</kbd> &middot; Nothing you paste is
stored.</span></div>
</section>

<p id="status" role="status" aria-live="polite"></p>
<div id="result"></div>

<details class="card about">
<summary>What does it check?</summary>
<ul>
<li><b>Search basics</b>: title and meta description length, one H1, heading order, slug,
canonical URL.</li>
<li><b>Structured data</b>: valid schema.org JSON-LD and the fields Article and FAQ pages
need.</li>
<li><b>Links and accessibility</b>: empty or vague links, http links, images without alt
text.</li>
<li><b>Content</b>: thin pages and leftover placeholders such as TODO.</li>
<li><b>AI search (GEO)</b>: an answer-first opening, question headings, and statistics
without a source.</li>
</ul>
<p class="hint">This demo runs the rule checks only. The full tool also reviews risky claims
with Claude and tracks how often AI assistants mention a brand.</p>
</details>

<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<footer>Built by Laavanjan Luckkumikanthan &middot; Python on AWS Lambda &middot;
<a href="https://github.com/laavanjan/geo-gate">source and tests on GitHub</a></footer>
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
