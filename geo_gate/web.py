"""The public "Try it" page served at ``/``.

It posts to ``/api/try``, which runs the rule checks only (no model, no cost), and
renders the findings in the browser. Every value from the server is written with
``textContent``, never as HTML, and the page is served with a strict CSP that
allows exactly this page's inline script and style by hash.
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
:root{color-scheme:light dark;--fg:#1d2433;--muted:#5d6779;--line:#dde2ea;--bg:#fff;
--card:#f6f8fb;--accent:#0b6bcb;--accent-fg:#fff;--error:#c2372b;--warn:#a36200;--info:#5d6779;
--ok:#1a7f37}
@media (prefers-color-scheme:dark){:root{--fg:#e6e9ef;--muted:#9aa4b5;--line:#2c3443;--bg:#12161d;
--card:#1a2029;--accent:#5aa9ff;--accent-fg:#0b1320;--error:#ff7b72;--warn:#e3b341;--info:#9aa4b5;
--ok:#4ac26b}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--fg);
background:var(--bg)}
main{max-width:860px;margin:0 auto;padding:40px 20px 72px}
h1{font-size:28px;margin:0 0 6px}
.lede{color:var(--muted);margin:0 0 28px;max-width:62ch}
nav{display:flex;gap:18px;margin:0 0 28px;font-size:14px}
a{color:var(--accent)}
.tabs{display:flex;gap:4px;margin-bottom:-1px}
.tab{border:1px solid var(--line);border-bottom:none;background:transparent;color:var(--muted);
padding:8px 14px;border-radius:8px 8px 0 0;font:inherit;cursor:pointer}
.tab[aria-selected=true]{background:var(--card);color:var(--fg);font-weight:600}
.panel{border:1px solid var(--line);background:var(--card);border-radius:0 10px 10px 10px;
padding:16px}
textarea,input[type=url]{width:100%;font:13px/1.5 ui-monospace,Consolas,monospace;color:var(--fg);
background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px}
textarea{min-height:240px;resize:vertical}
input[type=url]{font-family:inherit;font-size:15px}
.row{display:flex;gap:10px;align-items:center;margin-top:12px;flex-wrap:wrap}
button.primary{background:var(--accent);color:var(--accent-fg);border:0;border-radius:8px;
padding:9px 18px;font:inherit;font-weight:600;cursor:pointer}
button.primary:disabled{opacity:.6;cursor:progress}
button.link{background:none;border:0;color:var(--accent);font:inherit;cursor:pointer;padding:0;
text-decoration:underline}
.hint{color:var(--muted);font-size:13px}
#status{margin:20px 0 0;color:var(--muted)}
#status.error{color:var(--error)}
.summary{display:flex;gap:16px;align-items:center;margin:28px 0 8px}
.score{font-size:40px;font-weight:700;font-variant-numeric:tabular-nums;line-height:1}
.badge{display:inline-block;border-radius:999px;padding:3px 10px;font-size:13px;font-weight:700}
.badge.pass{color:var(--ok);border:1px solid var(--ok)}
.badge.fail{color:var(--error);border:1px solid var(--error)}
.meta{color:var(--muted);font-size:14px}
ul.findings{list-style:none;padding:0;margin:16px 0 0}
.finding{border-top:1px solid var(--line);padding:12px 0;display:grid;
grid-template-columns:64px 1fr;gap:4px 12px}
.sev{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;padding-top:2px}
.sev.error{color:var(--error)}.sev.warn{color:var(--warn)}.sev.info{color:var(--info)}
.check{font:12px ui-monospace,Consolas,monospace;color:var(--muted)}
.fix{color:var(--muted);font-size:14px}
.fix::before{content:"Fix: ";font-weight:600;color:var(--fg)}
footer{margin-top:48px;color:var(--muted);font-size:13px}
"""

SCRIPT = """
const $ = (id) => document.getElementById(id);
let mode = "draft";
const ORDER = {error: 0, warn: 1, info: 2};

function show(which) {
  mode = which;
  for (const name of ["draft", "url"]) {
    $("tab-" + name).setAttribute("aria-selected", String(name === which));
    $("panel-" + name).hidden = name !== which;
  }
}
$("tab-draft").addEventListener("click", () => show("draft"));
$("tab-url").addEventListener("click", () => show("url"));
$("example").addEventListener("click", () => {
  $("draft").value = $("example-text").content.textContent;
  $("format").value = "markdown";
});

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function render(result) {
  const out = $("result");
  out.replaceChildren();
  const summary = el("div", "summary");
  summary.append(el("div", "score", String(result.score)));
  const side = el("div");
  side.append(el("span", "badge " + (result.passed ? "pass" : "fail"),
                 result.passed ? "Ready to publish" : "Not ready"));
  side.append(el("div", "meta", `${result.errors} errors, ${result.warnings} warnings, ` +
                 `${result.word_count} words` + (result.title ? ` - "${result.title}"` : "")));
  summary.append(side);
  out.append(summary);
  const findings = [...result.findings].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
  if (!findings.length) {
    out.append(el("p", "meta", "No issues found."));
    return;
  }
  const list = el("ul", "findings");
  for (const f of findings) {
    const item = el("li", "finding");
    item.append(el("span", "sev " + f.severity, f.severity));
    const body = el("div");
    body.append(el("div", "", f.message));
    if (f.fix) body.append(el("div", "fix", f.fix));
    body.append(el("div", "check", f.check));
    item.append(body);
    list.append(item);
  }
  out.append(list);
}

$("run").addEventListener("click", async () => {
  const payload = mode === "draft"
    ? {content: $("draft").value, format: $("format").value}
    : {url: $("url").value.trim()};
  if (!(payload.content || payload.url)) {
    $("status").textContent = mode === "draft" ? "Paste a draft first." : "Enter a URL first.";
    $("status").className = "error";
    return;
  }
  $("run").disabled = true;
  $("status").textContent = "Checking...";
  $("status").className = "";
  $("result").replaceChildren();
  try {
    const res = await fetch("api/try", {method: "POST",
      headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    $("status").textContent = "";
    render(data);
  } catch (err) {
    $("status").textContent = err.message;
    $("status").className = "error";
  } finally {
    $("run").disabled = false;
  }
});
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
<main>
<nav><a href="./">Try it</a><a href="report">Weekly report</a>
<a href="https://github.com/laavanjan/geo-gate">Source on GitHub</a></nav>
<h1>Is this draft ready to publish?</h1>
<p class="lede">geo-gate checks a blog post, press release or live page for SEO basics,
schema.org structured data, accessibility and AI-search readiness, and gives a fix for every
issue. This demo runs the rule checks only; the Claude claim review is off here.</p>

<div class="tabs" role="tablist">
<button class="tab" id="tab-draft" role="tab" aria-selected="true">Paste a draft</button>
<button class="tab" id="tab-url" role="tab" aria-selected="false">Check a URL</button>
</div>
<section class="panel">
<div id="panel-draft">
<label class="hint" for="draft">Markdown with YAML front matter, or HTML</label>
<textarea id="draft" spellcheck="false"
 placeholder="---&#10;title: ...&#10;description: ...&#10;---&#10;&#10;Your post"></textarea>
<div class="row"><label class="hint" for="format">Format</label>
<select id="format"><option value="markdown">Markdown</option>
<option value="html">HTML</option></select>
<button class="link" id="example" type="button">Load an example with problems</button></div>
</div>
<div id="panel-url" hidden>
<label class="hint" for="url">A public page, e.g. https://h2o.ai/</label>
<input id="url" type="url" placeholder="https://">
</div>
<div class="row"><button class="primary" id="run" type="button">Check</button>
<span class="hint">Nothing you paste is stored.</span></div>
</section>
<p id="status" role="status"></p>
<div id="result"></div>
<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<footer>Built by Laavanjan Luckkumikanthan. Python on AWS Lambda; source and tests on
<a href="https://github.com/laavanjan/geo-gate">GitHub</a>.</footer>
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
