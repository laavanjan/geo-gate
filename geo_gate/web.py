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
.tabs{position:relative}
.tab{border-bottom-color:transparent!important;transition:color .2s}
.ink{position:absolute;bottom:-1px;left:0;height:2px;width:0;background:var(--accent);
border-radius:2px;transition:transform .3s cubic-bezier(.2,.7,.2,1),
width .3s cubic-bezier(.2,.7,.2,1)}
.input{position:relative;overflow:hidden}
.progress{position:absolute;top:0;left:0;right:0;height:3px;opacity:0;transition:opacity .2s;
pointer-events:none}
.progress::after{content:"";position:absolute;top:0;bottom:0;width:40%;background:var(--accent);
border-radius:2px;animation:slide 1.1s ease-in-out infinite}
.loading .progress{opacity:1}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(260%)}}
.chip,.filter,.primary{transition:background-color .15s,border-color .15s,color .15s,
transform .12s,opacity .2s}
.chip:active,.filter:active,.primary:active{transform:scale(.97)}
textarea,input[type=url]{transition:border-color .15s,box-shadow .15s}
textarea:focus,input[type=url]:focus{outline:none;border-color:var(--accent);
box-shadow:0 0 0 3px var(--accent-soft)}
#result{transition:opacity .25s}
#result.stale{opacity:.5}
.rise{animation:rise .42s cubic-bezier(.2,.7,.2,1) both}
.fade{animation:fade .2s ease-out both}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
.ring .bar{transition:stroke-dasharray .9s cubic-bezier(.2,.7,.2,1),stroke .3s,stroke-opacity .2s}
.verdict{transition:color .3s}
.finding{transition:background-color .15s}
.finding:hover{background:var(--bg)}
.live{display:inline-flex;gap:6px;align-items:center;font-size:13px;color:var(--muted);
cursor:pointer;user-select:none}
.live input{accent-color:var(--accent);margin:0}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;
animation-iteration-count:1!important;transition-duration:.01ms!important}}
"""

SCRIPT = r"""
const $ = (id) => document.getElementById(id);
const SEV_ORDER = {error: 0, warn: 1, info: 2};
const SEV_LABEL = {error: "Error", warn: "Warning", info: "Tip"};
const AREAS = [
  ["seo", "Search basics"], ["content", "Content"], ["links", "Links"],
  ["a11y", "Accessibility"], ["schema", "Structured data"], ["geo", "AI search (GEO)"],
  ["claims", "Claims"],
];
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const RING_R = 38, RING_C = 2 * Math.PI * RING_R;
let mode = "draft";
let last = null;
let filter = "all";
let seq = 0;
let inflight = null;
let typingTimer = null;
let view = null;  // live references into the rendered summary, for in-place updates

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function moveInk() {
  const tab = document.querySelector(".tab[aria-selected=true]");
  const ink = document.querySelector(".ink");
  ink.style.width = tab.offsetWidth + "px";
  ink.style.transform = `translateX(${tab.offsetLeft}px)`;
}

function show(which) {
  mode = which;
  for (const name of ["draft", "url"]) {
    const tab = $("tab-" + name);
    tab.setAttribute("aria-selected", String(name === which));
    tab.tabIndex = name === which ? 0 : -1;
    const panel = $("panel-" + name);
    panel.hidden = name !== which;
    if (name === which) {  // replay the entrance animation on the panel being shown
      panel.classList.remove("rise");
      void panel.offsetWidth;
      panel.classList.add("rise");
    }
  }
  moveInk();
  (which === "draft" ? $("draft") : $("url")).focus({preventScroll: true});
}
$("tab-draft").addEventListener("click", () => show("draft"));
$("tab-url").addEventListener("click", () => show("url"));
document.querySelector(".tabs").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    show(mode === "draft" ? "url" : "draft");
    $("tab-" + mode).focus();
  }
});
addEventListener("resize", moveInk);
moveInk();

$("example").addEventListener("click", () => {
  $("draft").value = $("example-text").content.textContent;
  $("format").value = "markdown";
  run();
});
for (const chip of document.querySelectorAll("[data-url]")) {
  chip.addEventListener("click", () => { $("url").value = chip.dataset.url; run(); });
}

function tween(node, from, to) {
  if (REDUCED || from === to) { node.textContent = String(to); return; }
  const start = performance.now(), duration = 700;
  const step = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    node.textContent = String(Math.round(from + (to - from) * eased));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function ringColor(score) {
  return score >= 90 ? "var(--ok)" : score >= 70 ? "var(--warn)" : "var(--error)";
}

function setRing(bar, score) {
  bar.setAttribute("stroke-dasharray", `${RING_C * score / 100} ${RING_C}`);
  bar.setAttribute("stroke", ringColor(score));
  bar.setAttribute("stroke-opacity", score > 0 ? "1" : "0");  // no stray dot at zero
}

function ring() {
  const ns = "http://www.w3.org/2000/svg";
  const wrap = el("div", "ring");
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 88 88");
  svg.setAttribute("width", "88");
  svg.setAttribute("height", "88");
  svg.setAttribute("aria-hidden", "true");
  const circles = {};
  for (const cls of ["track", "bar"]) {
    const circle = document.createElementNS(ns, "circle");
    circle.setAttribute("cx", "44"); circle.setAttribute("cy", "44");
    circle.setAttribute("r", String(RING_R)); circle.setAttribute("fill", "none");
    circle.setAttribute("stroke-width", "8"); circle.setAttribute("class", cls);
    circle.setAttribute("stroke-linecap", "round");
    const dash = cls === "track" ? RING_C : 0;
    circle.setAttribute("stroke-dasharray", `${dash} ${RING_C}`);
    svg.append(circle);
    circles[cls] = circle;
  }
  const num = el("b", "", "0");
  wrap.append(svg, num);
  wrap.setAttribute("role", "img");
  return {wrap, bar: circles.bar, num};
}

function areaOf(check) {
  const prefix = check.split(".")[0];
  return AREAS.find(([key]) => key === prefix)?.[1] || "Other";
}

function copyButton(label, text) {
  const button = el("button", "chip", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text());
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = label; }, 1500);
  });
  return button;
}

function buildSummary() {
  const summary = el("section", "card summary rise");
  summary.setAttribute("aria-label", "Result");
  const r = ring();
  const text = el("div");
  const verdict = el("p", "verdict");
  const meta = el("p", "meta");
  const advice = el("p", "meta");
  text.append(verdict, meta, advice);
  const actions = el("div", "actions");
  actions.append(copyButton("Copy as Markdown", () => asMarkdown(last)));
  const share = copyButton("Copy share link", () => {
    const link = new URL(location.href);
    link.search = new URLSearchParams({url: last.source}).toString();
    return link.toString();
  });
  actions.append(share);
  summary.append(r.wrap, text, actions);

  const filters = el("div", "filters rise");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "Filter findings");
  const filterButtons = {};
  for (const [key, label] of [["all", "All"], ["error", "Errors"], ["warn", "Warnings"],
                              ["info", "Tips"]]) {
    const b = el("button", "filter", label);
    b.type = "button";
    const n = el("span", "n", "0");
    b.append(n);
    b.addEventListener("click", () => {
      if (filter === key) return;
      filter = key;
      // Keep the page height while switching, so a shorter list doesn't jump the scroll.
      view.list.style.minHeight = Math.max(view.list.offsetHeight,
        parseFloat(view.list.style.minHeight) || 0) + "px";
      syncFilters();
      renderList(true);
    });
    filters.append(b);
    filterButtons[key] = {button: b, n};
  }
  const list = el("div", "list");
  $("result").replaceChildren(summary, filters, list);
  view = {r, verdict, meta, advice, share, filterButtons, list, score: 0};
}

function syncFilters() {
  for (const [key, {button}] of Object.entries(view.filterButtons)) {
    button.setAttribute("aria-pressed", String(filter === key));
  }
}

function update(result, fresh) {
  if (!view || fresh) buildSummary();
  const v = view;
  v.r.wrap.setAttribute("aria-label", `Score ${result.score} out of 100`);
  requestAnimationFrame(() => requestAnimationFrame(() => setRing(v.r.bar, result.score)));
  tween(v.r.num, v.score, result.score);
  v.score = result.score;
  v.verdict.className = "verdict " + (result.passed ? "pass" : "fail");
  v.verdict.textContent = result.passed ? "Ready to publish" : "Not ready to publish";
  const parts = [`${result.word_count} words`];
  if (result.title) parts.unshift(`"${result.title}"`);
  v.meta.textContent = parts.join(" - ");
  v.advice.textContent = result.passed
    ? "No errors. Warnings and tips are worth a look before you publish."
    : "Fix the errors first; they block publishing.";
  v.share.hidden = !result.source || result.source === "inline";
  const counts = {all: result.findings.length, error: 0, warn: 0, info: 0};
  for (const f of result.findings) counts[f.severity] += 1;
  for (const [key, {n}] of Object.entries(v.filterButtons)) n.textContent = String(counts[key]);
  syncFilters();
  v.list.style.minHeight = "";  // a new result sets its own height
  renderList(fresh);
}

function renderList(animate) {
  const list = view.list;
  const shown = last.findings
    .filter((f) => filter === "all" || f.severity === filter)
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);
  const nodes = [];
  if (!shown.length) {
    nodes.push(el("div", "card empty",
      last.findings.length ? "Nothing in this group." : "No issues found. Nice work."));
  } else {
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
      const card = el("div", "card");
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
        card.append(row);
      }
      group.append(card);
      nodes.push(group);
    }
  }
  nodes.forEach((node, i) => {
    node.classList.add(animate ? "rise" : "fade");
    if (animate) node.style.animationDelay = `${Math.min(i, 6) * 45}ms`;
  });
  list.replaceChildren(...nodes);
}

function asMarkdown(r) {
  const lines = [`## geo-gate check: ${r.score}/100, ${r.passed ? "ready" : "not ready"}`, ""];
  if (r.title) lines.push(`Page: "${r.title}" (${r.word_count} words)`, "");
  for (const f of [...r.findings].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity])) {
    lines.push(`- **${SEV_LABEL[f.severity]}** ${f.message}` + (f.fix ? ` Fix: ${f.fix}` : ""));
  }
  return lines.join("\n");
}

function setStatus(text, isError) {
  $("status").textContent = text;
  $("status").className = isError ? "error" : "";
}

async function run(options = {}) {
  const quiet = Boolean(options.quiet);
  const payload = mode === "draft"
    ? {content: $("draft").value, format: $("format").value}
    : {url: $("url").value.trim()};
  if (!(payload.content || payload.url)) {
    if (!quiet) setStatus(mode === "draft" ? "Paste a draft first." : "Enter a URL first.", true);
    return;
  }
  const id = ++seq;
  if (inflight) inflight.abort();
  inflight = new AbortController();
  const card = document.querySelector(".input");
  const button = $("run");
  card.classList.add("loading");
  $("result").classList.toggle("stale", Boolean(last));
  if (!quiet) {
    button.disabled = true;
    button.classList.add("busy");
    $("label").textContent = "Checking...";
  }
  setStatus(payload.url ? "Fetching the page..." : "");
  try {
    const res = await fetch("api/try", {method: "POST", signal: inflight.signal,
      headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    const data = await res.json().catch(() => ({}));
    if (id !== seq) return;  // a newer check started; drop this answer
    if (!res.ok) throw new Error(data.error || "The check failed (HTTP " + res.status + ").");
    setStatus("");
    const fresh = !last || !quiet;
    if (!quiet) filter = "all";
    last = data;
    update(data, fresh);
    if (!quiet) {
      const top = $("result").getBoundingClientRect().top;
      if (top > innerHeight * 0.75 || top < 0) {
        $("result").scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"});
      }
    }
  } catch (err) {
    if (err.name === "AbortError" || id !== seq) return;
    setStatus(err.message, true);
  } finally {
    if (id === seq) {
      card.classList.remove("loading");
      $("result").classList.remove("stale");
      button.disabled = false;
      button.classList.remove("busy");
      $("label").textContent = "Check";
    }
  }
}
$("run").addEventListener("click", () => run());
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") run();
});
$("url").addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });

// Live checking: re-check a draft shortly after typing stops.
for (const id of ["draft", "format"]) {
  $(id).addEventListener(id === "draft" ? "input" : "change", () => {
    clearTimeout(typingTimer);
    if (!$("live").checked || $("draft").value.trim().length < 20) return;
    typingTimer = setTimeout(() => run({quiet: true}), 600);
  });
}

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
<div class="progress" aria-hidden="true"></div>
<div class="tabs" role="tablist">
<button class="tab" id="tab-draft" role="tab" aria-selected="true"
 aria-controls="panel-draft" type="button">Paste a draft</button>
<button class="tab" id="tab-url" role="tab" aria-selected="false" aria-controls="panel-url"
 tabindex="-1" type="button">Check a URL</button>
<span class="ink" aria-hidden="true"></span>
</div>
<div id="panel-draft" role="tabpanel" aria-labelledby="tab-draft">
<label class="hint" for="draft">Markdown with YAML front matter, or HTML</label>
<textarea id="draft" spellcheck="false"
 placeholder="---&#10;title: ...&#10;description: ...&#10;---&#10;&#10;Your post"></textarea>
<div class="row"><label class="hint" for="format">Format</label>
<select id="format"><option value="markdown">Markdown</option>
<option value="html">HTML</option></select>
<label class="live"><input type="checkbox" id="live" checked> Check as I type</label>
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
