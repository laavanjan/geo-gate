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
--bg:#fafafa;--surface:#fff;--sunken:#f4f4f5;--line:#e4e4e7;--line-strong:#d4d4d8;
--fg:#18181b;--muted:#61616b;--faint:#9b9ba6;
--accent:#4f46e5;--accent-soft:#eef0ff;
--error:#dc2626;--error-soft:#fef2f2;--warn:#b45309;--warn-soft:#fffbeb;
--info:#52525b;--info-soft:#f4f4f5;--ok:#15803d;--ok-soft:#effcf3;
--glow:rgba(79,70,229,.09);--select:rgba(79,70,229,.22);
--shadow:0 1px 2px rgba(24,24,27,.04),0 12px 32px -16px rgba(24,24,27,.14);
--r:16px;--ease:cubic-bezier(.2,.7,.2,1);
--mono:ui-monospace,SFMono-Regular,"Cascadia Mono",Consolas,monospace}
@media (prefers-color-scheme:dark){:root{
--bg:#09090b;--surface:#121215;--sunken:#1a1a1f;--line:#27272d;--line-strong:#3a3a42;
--fg:#ededf0;--muted:#a1a1aa;--faint:#71717a;
--accent:#9294ff;--accent-soft:#1e1e3d;
--error:#f87171;--error-soft:#2a1516;--warn:#fbbf24;--warn-soft:#2a2110;
--info:#a1a1aa;--info-soft:#1c1c21;--ok:#4ade80;--ok-soft:#0f2618;
--glow:rgba(146,148,255,.11);--select:rgba(146,148,255,.32);--shadow:0 1px 2px rgba(0,0,0,.5)}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
color:var(--fg);-webkit-font-smoothing:antialiased;
background:radial-gradient(1000px 460px at 50% -160px,var(--glow),transparent 70%) no-repeat,
var(--bg)}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button{font:inherit;color:inherit}
.wrap{max-width:1180px;margin:0 auto;padding:0 24px}

.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.brand{display:inline-flex;align-items:center;gap:10px;font-weight:650;color:var(--fg);
letter-spacing:-.01em}
.brand:hover{text-decoration:none}
.logo{width:22px;height:22px;border-radius:7px;
background:linear-gradient(135deg,var(--accent),#14b8a6)}
.top nav{display:flex;gap:2px;font-size:14px}
.top nav a{color:var(--muted);padding:6px 12px;border-radius:8px;
transition:color .15s,background-color .15s}
.top nav a:hover{color:var(--fg);background:var(--sunken);text-decoration:none}
.top nav a[aria-current=page]{color:var(--fg)}

.hero{text-align:center;padding:52px 0 40px}
.eyebrow{display:inline-block;margin:0 0 18px;font-size:12.5px;font-weight:550;
color:var(--muted);padding:4px 12px;border:1px solid var(--line);border-radius:999px;
background:var(--surface)}
h1{font-size:clamp(32px,4.6vw,48px);line-height:1.06;letter-spacing:-.035em;font-weight:700;
margin:0 auto 16px;max-width:17ch}
.lede{color:var(--muted);margin:0 auto;max-width:56ch;font-size:16.5px}

.workspace{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr);gap:20px;
align-items:start}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);
box-shadow:var(--shadow)}
.input{position:relative;overflow:hidden;display:flex;flex-direction:column;min-height:580px;
transition:border-color .2s}
.input:focus-within{border-color:var(--line-strong)}
.toolbar{display:flex;align-items:center;gap:10px;padding:10px 12px;
border-bottom:1px solid var(--line)}
.toolbar.foot{border-bottom:0;border-top:1px solid var(--line);flex-wrap:wrap}
.spacer{flex:1}
.seg{position:relative;display:inline-flex;padding:3px;background:var(--sunken);
border-radius:10px}
.seg button{position:relative;z-index:1;appearance:none;border:0;background:none;
cursor:pointer;font-size:13.5px;font-weight:600;color:var(--muted);padding:5px 14px;
border-radius:8px;transition:color .2s}
.seg button[aria-selected=true]{color:var(--fg)}
.thumb{position:absolute;top:3px;bottom:3px;left:0;width:0;border-radius:8px;
background:var(--surface);box-shadow:0 1px 2px rgba(0,0,0,.08),0 0 0 1px var(--line);
transition:transform .3s var(--ease),width .3s var(--ease)}
.ghost{appearance:none;border:0;background:none;cursor:pointer;font-size:13.5px;
font-weight:550;color:var(--accent);padding:6px 10px;border-radius:8px;
transition:background-color .15s,transform .12s}
.ghost:hover{background:var(--accent-soft)}
.pane{flex:1;display:flex;flex-direction:column}
textarea{flex:1;width:100%;min-height:360px;border:0;outline:0;resize:none;
background:transparent;color:var(--fg);padding:18px 20px;
font:13.5px/1.7 var(--mono);tab-size:2}
textarea::placeholder,input::placeholder{color:var(--faint)}
.url-pane{padding:28px 22px}
.label{display:block;font-size:13.5px;font-weight:600;margin:0 0 8px}
.field{display:flex;align-items:center;border:1px solid var(--line);border-radius:12px;
padding:0 14px;background:var(--sunken);transition:border-color .15s,box-shadow .15s}
.field:focus-within{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-soft)}
.field input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:var(--fg);
font:inherit;font-size:15px;padding:12px 0}
.hint{color:var(--muted);font-size:13px}
.url-pane .hint{margin:12px 0 0}
.suggest{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:18px}
.chip{appearance:none;border:1px solid var(--line);background:var(--surface);cursor:pointer;
font-size:13px;padding:5px 12px;border-radius:999px;
transition:border-color .15s,color .15s,transform .12s}
.chip:hover{border-color:var(--accent);color:var(--accent)}
.opts{display:flex;align-items:center;gap:14px}
select{font:inherit;font-size:13px;color:var(--fg);background:var(--sunken);
border:1px solid var(--line);border-radius:8px;padding:5px 8px;cursor:pointer}
.switch{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:var(--muted);
cursor:pointer;user-select:none}
.switch input{appearance:none;margin:0;width:32px;height:18px;border-radius:999px;
background:var(--line-strong);position:relative;cursor:pointer;transition:background-color .2s}
.switch input::before{content:"";position:absolute;top:2px;left:2px;width:14px;height:14px;
border-radius:50%;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.3);
transition:transform .2s var(--ease)}
.switch input:checked{background:var(--accent)}
.switch input:checked::before{transform:translateX(14px)}
kbd{font:11.5px var(--mono);border:1px solid var(--line);border-bottom-width:2px;
border-radius:5px;padding:1px 5px;color:var(--muted);background:var(--surface)}
.primary{appearance:none;border:0;cursor:pointer;background:var(--fg);color:var(--bg);
font-weight:600;font-size:14px;padding:9px 18px;border-radius:10px;display:inline-flex;
align-items:center;gap:8px;transition:opacity .2s,transform .12s}
.primary:hover{opacity:.86}
.primary:disabled{opacity:.6;cursor:progress}
.chip:active,.ghost:active,.primary:active,.stat:active{transform:scale(.97)}
.spinner{width:13px;height:13px;border:2px solid currentColor;border-right-color:transparent;
border-radius:50%;animation:spin .7s linear infinite;display:none}
.busy .spinner{display:inline-block}
.progress{position:absolute;top:0;left:0;right:0;height:2px;opacity:0;overflow:hidden;
transition:opacity .2s;pointer-events:none}
.progress::after{content:"";position:absolute;top:0;bottom:0;width:40%;
background:var(--accent);animation:slide 1.1s ease-in-out infinite}
.loading .progress{opacity:1}

.output{position:sticky;top:20px;min-height:580px;max-height:calc(100vh - 40px);
overflow:auto;overscroll-behavior:contain;scrollbar-width:thin;padding:24px}
#status{margin:0 0 14px;font-size:13.5px;color:var(--muted)}
#status:empty{display:none}
#status.error{color:var(--error);background:var(--error-soft);padding:10px 12px;
border-radius:10px}
#result{transition:opacity .25s}
#result.stale{opacity:.45}
.empty-state{min-height:530px;display:flex;flex-direction:column;align-items:center;
justify-content:center;text-align:center;padding:24px}
.empty-state .score-big{color:var(--line-strong);margin-bottom:18px}
.empty-state .score-of{color:var(--line-strong)}
.es-title{font-weight:600;margin:0 0 4px}
.empty-state .hint{max-width:32ch;margin:0}

.score{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;
margin-bottom:16px}
.score-big{display:flex;align-items:baseline;gap:4px}
.score-num{font-size:60px;line-height:1;font-weight:700;letter-spacing:-.045em;
font-variant-numeric:tabular-nums}
.score-of{color:var(--faint);font-size:18px;font-weight:550}
.badge{display:inline-flex;align-items:center;gap:7px;font-size:13px;font-weight:600;
padding:5px 12px;border-radius:999px;margin-bottom:8px;white-space:nowrap;
transition:color .3s,background-color .3s}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.badge.pass{color:var(--ok);background:var(--ok-soft)}
.badge.fail{color:var(--error);background:var(--error-soft)}
.meter{height:6px;border-radius:999px;background:var(--sunken);overflow:hidden}
.meter i{display:block;height:100%;border-radius:inherit;transform-origin:left;
transform:scaleX(0);transition:transform .9s var(--ease),background-color .3s}
.meter i.good{background:var(--ok)}
.meter i.mid{background:var(--warn)}
.meter i.bad{background:var(--error)}
.meta{margin:12px 0 0;color:var(--muted);font-size:13.5px}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:22px 0 4px}
.stat{appearance:none;cursor:pointer;text-align:left;background:var(--surface);
border:1px solid var(--line);border-radius:12px;padding:10px 12px;
transition:border-color .15s,background-color .15s,transform .12s}
.stat:hover{border-color:var(--line-strong)}
.stat[aria-pressed=true]{border-color:var(--fg);background:var(--sunken)}
.stat b{display:block;font-size:20px;line-height:1.25;font-variant-numeric:tabular-nums;
transition:color .2s}
.stat span{font-size:12px;color:var(--muted);font-weight:550}
.stat.error b{color:var(--error)}
.stat.warn b{color:var(--warn)}
.stat.info b{color:var(--info)}
.stat b.zero{color:var(--faint)}

.group{margin-top:22px}
.group-title{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:650;
text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:0 0 2px}
.group-title span{color:var(--faint);font-weight:550}
.finding{position:relative;padding:12px 14px 12px 18px;border:1px solid var(--line);
border-radius:12px;margin-top:8px;transition:border-color .15s}
.finding::before{content:"";position:absolute;left:0;top:12px;bottom:12px;width:3px;
border-radius:0 3px 3px 0;background:var(--sev)}
.finding:hover{border-color:var(--line-strong)}
.finding.error{--sev:var(--error)}
.finding.warn{--sev:var(--warn)}
.finding.info{--sev:var(--faint)}
.f-top{display:flex;align-items:center;gap:8px;margin-bottom:3px}
.sev{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;
color:var(--sev)}
.finding.info .sev{color:var(--muted)}
.f-id{font:11.5px var(--mono);color:var(--faint);margin-left:auto;overflow:hidden;
text-overflow:ellipsis;white-space:nowrap}
.f-line{font:11.5px/18px var(--mono);color:var(--muted);background:var(--sunken);
border:1px solid var(--line);border-radius:6px;padding:0 6px;white-space:nowrap}
button.f-line{appearance:none;cursor:pointer;transition:color .15s,border-color .15s}
button.f-line:hover{color:var(--accent);border-color:var(--accent)}
.finding.jump{cursor:pointer}
.finding.active{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
textarea::selection{background:var(--select)}
.caret{font:12px var(--mono);color:var(--faint);white-space:nowrap}
.msg{margin:0;font-weight:500;word-break:break-word}
.fix{margin:4px 0 0;color:var(--muted);font-size:13.5px;word-break:break-word}
.all-clear{padding:36px 12px;text-align:center;color:var(--muted)}
.all-clear b{display:block;color:var(--ok);font-size:16px;margin-bottom:2px}
.out-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:24px;padding-top:18px;
border-top:1px solid var(--line)}

.rules{margin:88px 0 0}
.rules h2{font-size:26px;letter-spacing:-.025em;margin:0 0 8px;text-align:center}
.rules>p{text-align:center;margin:0 auto 32px;color:var(--muted);max-width:60ch}
.rule-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.rule{padding:20px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}
.rule code{display:inline-block;font:11.5px var(--mono);color:var(--accent);
background:var(--accent-soft);padding:2px 7px;border-radius:6px;margin-bottom:12px}
.rule h3{font-size:15px;margin:0 0 6px;letter-spacing:-.01em}
.rule p{margin:0;font-size:13.5px;color:var(--muted)}
footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:72px 0 40px;
padding-top:20px;border-top:1px solid var(--line);color:var(--faint);font-size:13px}

.rise{animation:rise .42s var(--ease) both}
.fade{animation:fade .2s ease-out both}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(260%)}}

@media (max-width:920px){
.workspace{grid-template-columns:1fr}
.output{position:static;max-height:none;min-height:0}
.empty-state{min-height:220px}.input{min-height:0}textarea{min-height:320px}}
@media (max-width:560px){
.wrap{padding:0 16px}.hero{padding:32px 0 28px;text-align:left}
h1,.lede{margin-left:0}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}
.top nav a{padding:6px 8px}.kbd-hint,.caret{display:none}.output{padding:18px}
.toolbar.foot .spacer{display:none}.toolbar.foot .primary{flex:1 1 100%;justify-content:center}
.score-num{font-size:50px}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{
animation-duration:.01ms!important;animation-iteration-count:1!important;
transition-duration:.01ms!important}}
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
let mode = "draft";
let last = null;
let filter = "all";
let seq = 0;
let inflight = null;
let typingTimer = null;
let view = null;  // live references into the rendered result, for in-place updates

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function moveThumb() {
  const tab = document.querySelector(".seg [aria-selected=true]");
  const thumb = document.querySelector(".seg .thumb");
  thumb.style.width = tab.offsetWidth + "px";
  thumb.style.transform = `translateX(${tab.offsetLeft - 3}px)`;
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
      panel.classList.remove("fade");
      void panel.offsetWidth;
      panel.classList.add("fade");
    }
  }
  $("draft-opts").hidden = which !== "draft";
  $("example").hidden = which !== "draft";
  moveThumb();
  (which === "draft" ? $("draft") : $("url")).focus({preventScroll: true});
}
$("tab-draft").addEventListener("click", () => show("draft"));
$("tab-url").addEventListener("click", () => show("url"));
document.querySelector(".seg").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    show(mode === "draft" ? "url" : "draft");
    $("tab-" + mode).focus();
  }
});
addEventListener("resize", moveThumb);
moveThumb();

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

function setMeter(fill, score) {
  fill.className = score >= 90 ? "good" : score >= 70 ? "mid" : "bad";
  fill.style.transform = `scaleX(${score / 100})`;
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
  const head = el("div", "score rise");
  const big = el("div", "score-big");
  big.setAttribute("role", "img");
  const num = el("b", "score-num", "0");
  big.append(num, el("span", "score-of", "/100"));
  const badge = el("span", "badge");
  head.append(big, badge);

  const meter = el("div", "meter rise");
  meter.setAttribute("aria-hidden", "true");
  const fill = el("i");
  meter.append(fill);
  const meta = el("p", "meta rise");

  const stats = el("div", "stats rise");
  stats.setAttribute("role", "group");
  stats.setAttribute("aria-label", "Filter findings");
  const filterButtons = {};
  for (const [key, label] of [["all", "All"], ["error", "Errors"], ["warn", "Warnings"],
                              ["info", "Tips"]]) {
    const b = el("button", "stat " + key);
    b.type = "button";
    const n = el("b", "", "0");
    b.append(n, el("span", "", label));
    b.addEventListener("click", () => {
      if (filter === key) return;
      filter = key;
      // Keep the height while switching, so a shorter list doesn't jump the scroll.
      view.list.style.minHeight = Math.max(view.list.offsetHeight,
        parseFloat(view.list.style.minHeight) || 0) + "px";
      syncFilters();
      renderList(true);
    });
    stats.append(b);
    filterButtons[key] = {button: b, n};
  }

  const list = el("div", "list");
  const actions = el("div", "out-actions");
  actions.append(copyButton("Copy as Markdown", () => asMarkdown(last)));
  const share = copyButton("Copy share link", () => {
    const link = new URL(location.href);
    link.search = new URLSearchParams({url: last.source}).toString();
    return link.toString();
  });
  actions.append(share);
  $("result").replaceChildren(head, meter, meta, stats, list, actions);
  view = {big, num, badge, fill, meta, share, filterButtons, list, score: 0};
}

function syncFilters() {
  for (const [key, {button}] of Object.entries(view.filterButtons)) {
    button.setAttribute("aria-pressed", String(filter === key));
  }
}

function update(result, fresh) {
  if (!view || fresh) buildSummary();
  const v = view;
  v.big.setAttribute("aria-label", `Score ${result.score} out of 100`);
  requestAnimationFrame(() => requestAnimationFrame(() => setMeter(v.fill, result.score)));
  tween(v.num, v.score, result.score);
  v.score = result.score;
  v.badge.className = "badge " + (result.passed ? "pass" : "fail");
  v.badge.textContent = result.passed ? "Ready to publish" : "Not ready";
  const parts = [`${result.word_count} words`];
  if (result.title) parts.unshift(`"${result.title}"`);
  parts.push(result.passed ? "no errors" : "fix the errors first");
  v.meta.textContent = parts.join(" · ");
  v.share.hidden = !result.source || result.source === "inline";
  const counts = {all: result.findings.length, error: 0, warn: 0, info: 0};
  for (const f of result.findings) counts[f.severity] += 1;
  for (const [key, {n}] of Object.entries(v.filterButtons)) {
    n.textContent = String(counts[key]);
    n.classList.toggle("zero", counts[key] === 0);
  }
  syncFilters();
  v.list.style.minHeight = "";  // a new result sets its own height
  renderList(fresh);
}

// A hidden copy of the editor, used to measure how far down a line sits once text wraps.
let mirror = null;
function lineTop(ta, offset) {
  if (!mirror) {
    mirror = document.createElement("textarea");
    mirror.setAttribute("aria-hidden", "true");
    mirror.tabIndex = -1;
    document.body.append(mirror);
  }
  const cs = getComputedStyle(ta);
  for (const prop of ["font", "padding", "letterSpacing", "tabSize", "boxSizing",
                      "border", "whiteSpace", "wordBreak", "overflowWrap"]) {
    mirror.style[prop] = cs[prop];
  }
  Object.assign(mirror.style, {position: "absolute", left: "-9999px", top: "0",
    visibility: "hidden", height: "0", overflow: "hidden", width: ta.clientWidth + "px"});
  mirror.value = ta.value.slice(0, offset) + "x";
  return mirror.scrollHeight - parseFloat(cs.paddingBottom) - parseFloat(cs.lineHeight);
}

function goToLine(n, row) {
  const ta = $("draft");
  const lines = ta.value.split("\n");
  if (n < 1 || n > lines.length) return;
  let start = 0;
  for (let i = 0; i < n - 1; i++) start += lines[i].length + 1;
  const end = start + lines[n - 1].length;
  ta.focus({preventScroll: true});
  ta.setSelectionRange(start, end);
  ta.scrollTop = Math.max(0, lineTop(ta, start) - ta.clientHeight / 3);
  const box = ta.getBoundingClientRect();
  if (box.top < 0 || box.bottom > innerHeight) {
    ta.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "center"});
  }
  for (const node of document.querySelectorAll(".finding.active")) {
    node.classList.remove("active");
  }
  if (row) row.classList.add("active");
  showCaret();
}

function showCaret() {
  const ta = $("draft");
  const before = ta.value.slice(0, ta.selectionStart);
  const line = before.split("\n").length;
  const col = ta.selectionStart - before.lastIndexOf("\n");
  $("caret").textContent = `Ln ${line}, Col ${col}`;
}
document.addEventListener("selectionchange", () => {
  if (document.activeElement === $("draft")) showCaret();
});

function renderList(animate) {
  const canJump = last.source === "inline" && mode === "draft";
  const shown = last.findings
    .filter((f) => filter === "all" || f.severity === filter)
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);
  const nodes = [];
  if (!shown.length) {
    const clear = el("div", "all-clear");
    if (last.findings.length) {
      clear.textContent = "Nothing in this group.";
    } else {
      clear.append(el("b", "", "All clear"), document.createTextNode("No issues found."));
    }
    nodes.push(clear);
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
      const title = el("h3", "group-title", area);
      title.append(el("span", "", String(items.length)));
      group.append(title);
      for (const f of items) {
        const row = el("article", "finding " + f.severity);
        const top = el("div", "f-top");
        top.append(el("span", "sev", SEV_LABEL[f.severity]));
        if (f.line) {
          if (canJump) {
            const tag = el("button", "f-line", `Line ${f.line}`);
            tag.type = "button";
            tag.title = "Show this line in the draft";
            tag.addEventListener("click", (e) => { e.stopPropagation(); goToLine(f.line, row); });
            top.append(tag);
            row.classList.add("jump");
            row.addEventListener("click", () => {
              if (!getSelection().toString()) goToLine(f.line, row);
            });
          } else {
            top.append(el("span", "f-line", `HTML line ${f.line}`));
          }
        }
        top.append(el("code", "f-id", f.check));
        row.append(top, el("p", "msg", f.message));
        if (f.fix) row.append(el("p", "fix", f.fix));
        group.append(row);
      }
      nodes.push(group);
    }
  }
  nodes.forEach((node, i) => {
    node.classList.add(animate ? "rise" : "fade");
    if (animate) node.style.animationDelay = `${Math.min(i, 6) * 45}ms`;
  });
  view.list.replaceChildren(...nodes);
}

function asMarkdown(r) {
  const lines = [`## geo-gate check: ${r.score}/100, ${r.passed ? "ready" : "not ready"}`, ""];
  if (r.title) lines.push(`Page: "${r.title}" (${r.word_count} words)`, "");
  for (const f of [...r.findings].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity])) {
    const where = f.line ? ` (line ${f.line})` : "";
    lines.push(`- **${SEV_LABEL[f.severity]}**${where} ${f.message}` +
      (f.fix ? ` Fix: ${f.fix}` : ""));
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
    $("label").textContent = "Checking";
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
    if (!quiet) {  // on narrow screens the result sits below the editor
      const top = $("output").getBoundingClientRect().top;
      if (top > innerHeight * 0.7) {
        $("output").scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"});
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
<header class="top"><div class="wrap">
<a class="brand" href="./"><span class="logo" aria-hidden="true"></span>geo-gate</a>
<nav><a href="./" aria-current="page">Try it</a><a href="report">Weekly report</a>
<a href="https://github.com/laavanjan/geo-gate">GitHub</a></nav>
</div></header>

<main class="wrap">
<section class="hero">
<p class="eyebrow">SEO &middot; Structured data &middot; Accessibility &middot; AI search</p>
<h1>Is this draft ready to publish?</h1>
<p class="lede">Paste a blog post or press release, or check a live page. You get a score
and a plain fix for every issue. Free, no sign-up, and nothing you paste is stored.</p>
</section>

<div class="workspace">
<section class="panel input" aria-label="What to check">
<div class="progress" aria-hidden="true"></div>
<div class="toolbar">
<div class="seg" role="tablist" aria-label="Input type">
<span class="thumb" aria-hidden="true"></span>
<button id="tab-draft" role="tab" aria-selected="true" aria-controls="panel-draft"
 type="button">Draft</button>
<button id="tab-url" role="tab" aria-selected="false" aria-controls="panel-url"
 tabindex="-1" type="button">URL</button>
</div>
<span class="spacer"></span>
<button class="ghost" id="example" type="button">Load an example</button>
</div>

<div class="pane" id="panel-draft" role="tabpanel" aria-labelledby="tab-draft">
<textarea id="draft" spellcheck="false" aria-label="Draft: Markdown with YAML front matter, or HTML"
 placeholder="---&#10;title: Your title&#10;description: A short summary&#10;---&#10;&#10;Your post"
></textarea>
</div>
<div class="pane url-pane" id="panel-url" role="tabpanel" aria-labelledby="tab-url" hidden>
<label class="label" for="url">Page address</label>
<div class="field"><input id="url" type="url" placeholder="https://example.com/blog/post"
 autocomplete="url"></div>
<p class="hint">The page is fetched once and checked as HTML. Only public addresses work.</p>
<div class="suggest"><span class="hint">Try</span>
<button class="chip" type="button" data-url="https://h2o.ai/">h2o.ai</button>
<button class="chip" type="button" data-url="https://www.python.org/">python.org</button>
</div>
</div>

<div class="toolbar foot">
<div class="opts" id="draft-opts">
<select id="format" aria-label="Format"><option value="markdown">Markdown</option>
<option value="html">HTML</option></select>
<label class="switch"><input type="checkbox" id="live" checked> Check as I type</label>
<span class="caret" id="caret" aria-live="off">Ln 1, Col 1</span>
</div>
<span class="spacer"></span>
<span class="hint kbd-hint"><kbd>Ctrl</kbd> <kbd>Enter</kbd></span>
<button class="primary" id="run" type="button">
<span class="spinner" aria-hidden="true"></span><span id="label">Check</span></button>
</div>
</section>

<section class="panel output" id="output" aria-label="Result">
<p id="status" role="status" aria-live="polite"></p>
<div id="result"><div class="empty-state">
<div class="score-big" aria-hidden="true"><b class="score-num">&ndash;</b>
<span class="score-of">/100</span></div>
<p class="es-title">No check yet</p>
<p class="hint">Paste a draft or load the example. With "Check as I type" on, the score
updates as you edit.</p>
</div></div>
</section>
</div>

<section class="rules" aria-labelledby="rules-title">
<h2 id="rules-title">What it checks</h2>
<p>About 30 rules across six areas. Errors block publishing; warnings and tips are worth a
look.</p>
<div class="rule-grid">
<div class="rule"><code>seo</code><h3>Search basics</h3><p>Title and description length,
one H1, heading order, slug and canonical URL.</p></div>
<div class="rule"><code>schema</code><h3>Structured data</h3><p>Valid schema.org JSON-LD,
plus the fields Article and FAQ pages need.</p></div>
<div class="rule"><code>geo</code><h3>AI search</h3><p>An answer-first opening, question
headings, and statistics that cite a source.</p></div>
<div class="rule"><code>links</code><h3>Links</h3><p>Empty, vague or http links, and pages
with no internal links.</p></div>
<div class="rule"><code>a11y</code><h3>Accessibility</h3><p>Images without alt text, with
decorative images left alone.</p></div>
<div class="rule"><code>content</code><h3>Content</h3><p>Thin pages and leftover
placeholders such as TODO or lorem ipsum.</p></div>
</div>
</section>

<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<footer><span>Built by Laavanjan Luckkumikanthan &middot; Python on AWS Lambda</span>
<span>This demo runs the rule checks only &middot;
<a href="https://github.com/laavanjan/geo-gate">Source and tests on GitHub</a></span></footer>
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
