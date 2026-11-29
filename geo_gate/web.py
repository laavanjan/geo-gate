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
--bg:#f4f2ee;--card:#fff;--ring:0 0 0 1px rgba(140,140,140,.2);--hover:rgba(0,0,0,.08);
--fg:rgba(0,0,0,.9);--muted:rgba(0,0,0,.6);--faint:rgba(0,0,0,.45);--line:#e8e8e8;
--blue:#0a66c2;--blue-hover:#004182;--blue-soft:#ebf4fd;--green:#01754f;--green-hover:#015b3d;
--error:#cc1016;--error-soft:#fdebeb;--warn:#915907;--warn-soft:#fdf2dc;--info:#56687a;
--ok:#057642;--ok-soft:#e5f3eb;--bubble:#f2f2f2;--sunken:#f3f2ef;
--cover:linear-gradient(135deg,#a0b4b7,#d9e3e4 55%,#c5d3d6);--select:rgba(10,102,194,.22);
--font:-apple-system,system-ui,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",
"Fira Sans",Ubuntu,Oxygen,"Oxygen Sans",Cantarell,"Droid Sans","Apple Color Emoji",
"Segoe UI Emoji","Segoe UI Symbol",sans-serif;
--mono:ui-monospace,SFMono-Regular,"Cascadia Mono",Consolas,monospace;
--ease:cubic-bezier(.2,.7,.2,1)}
@media (prefers-color-scheme:dark){:root{
--bg:#000;--card:#1b1f23;--ring:0 0 0 1px rgba(140,140,140,.3);--hover:rgba(255,255,255,.08);
--fg:rgba(255,255,255,.9);--muted:rgba(255,255,255,.6);--faint:rgba(255,255,255,.45);
--line:#38434f;--blue:#71b7fb;--blue-hover:#a8d4ff;--blue-soft:#1d2b3a;--green:#7fc15e;
--green-hover:#9bd77f;--error:#f5987e;--error-soft:#3b1f1a;--warn:#e7a33e;--warn-soft:#33270f;
--info:#a5b4c2;--ok:#7fc15e;--ok-soft:#1d2e17;--bubble:#293138;--sunken:#2a3138;
--cover:linear-gradient(135deg,#2f4a56,#1e2b33 55%,#36505b);--select:rgba(113,183,251,.3)}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:14px/1.43 var(--font);color:var(--fg);background:var(--bg);
-webkit-font-smoothing:antialiased}
a{color:var(--blue);text-decoration:none;font-weight:600}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
button{font:inherit;color:inherit}
svg.i{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;
stroke-linecap:round;stroke-linejoin:round;flex:none}

.nav{position:sticky;top:0;z-index:10;background:var(--card);box-shadow:var(--ring)}
.nav-in{max-width:1128px;margin:0 auto;padding:0 16px;height:52px;display:flex;
align-items:center;gap:10px}
.brand{display:flex;align-items:center;gap:10px;color:var(--fg);font-size:16px;font-weight:600}
.brand:hover{text-decoration:none}
.logo{display:inline-grid;place-items:center;width:34px;height:34px;border-radius:4px;
background:var(--blue);color:var(--card);font:700 15px/1 var(--font);letter-spacing:-.04em}
.navlinks{margin-left:auto;display:flex;height:100%}
.navlinks a{display:flex;flex-direction:column;align-items:center;justify-content:center;
gap:2px;min-width:80px;padding:0 8px;color:var(--muted);font-size:12px;font-weight:400;
border-bottom:2px solid transparent;transition:color .15s}
.navlinks a:hover{color:var(--fg);text-decoration:none}
.navlinks a[aria-current=page]{color:var(--fg);border-bottom-color:var(--fg)}
.navlinks svg.i{width:24px;height:24px}

.layout{max-width:1128px;margin:0 auto;padding:24px 16px 48px;display:grid;
grid-template-columns:225px minmax(0,1fr) 300px;grid-template-areas:"left feed right";
gap:24px;align-items:start}
.left{grid-area:left;position:sticky;top:76px}
.feed{grid-area:feed;min-width:0}
.right{grid-area:right;position:sticky;top:76px}
.card{background:var(--card);border-radius:8px;box-shadow:var(--ring)}

.profile{overflow:hidden;text-align:center;padding-bottom:12px}
.cover{height:56px;background:var(--cover)}
.profile .logo{width:72px;height:72px;border-radius:8px;margin-top:-36px;font-size:28px;
border:2px solid var(--card)}
.profile h1{font-size:16px;line-height:1.3;font-weight:600;margin:12px 16px 4px}
.headline{margin:0 16px;color:var(--muted);font-size:12px}
.pstats{margin:12px 0 0;padding:12px 0 4px;border-top:1px solid var(--line);text-align:left}
.pstats div{display:flex;justify-content:space-between;padding:4px 12px;font-size:12px;
color:var(--muted)}
.pstats b{color:var(--blue)}
.fine{margin:8px 12px 0;padding-top:12px;border-top:1px solid var(--line);font-size:12px;
color:var(--muted);text-align:left}

.composer{position:relative;overflow:hidden;margin-bottom:8px}
.c-top{display:flex;align-items:center;gap:8px;padding:12px 16px 0}
.c-top .logo{width:48px;height:48px;border-radius:50%;font-size:17px}
.seg{position:relative;display:inline-flex}
.seg button{appearance:none;border:0;background:none;cursor:pointer;padding:12px 14px;
font-size:14px;font-weight:600;color:var(--muted);border-radius:4px;transition:color .2s,
background-color .15s}
.seg button:hover{background:var(--hover)}
.seg button[aria-selected=true]{color:var(--green)}
.thumb{position:absolute;left:0;bottom:0;height:2px;width:0;background:var(--green);
transition:transform .3s var(--ease),width .3s var(--ease)}
.spacer{flex:1}
.pane{display:flex;flex-direction:column}
textarea{width:100%;min-height:300px;resize:vertical;border:0;outline:0;background:transparent;
color:var(--fg);padding:14px 16px;font:13px/1.7 var(--mono)}
textarea::placeholder,input::placeholder{color:var(--faint)}
textarea::selection{background:var(--select)}
.url-pane{padding:16px}
.label{display:block;font-size:14px;color:var(--muted);margin:0 0 6px}
.field{display:flex;align-items:center;gap:8px;border-radius:24px;padding:0 16px;
background:var(--sunken);box-shadow:inset 0 0 0 1px var(--line);transition:box-shadow .15s}
.field:focus-within{box-shadow:inset 0 0 0 2px var(--fg)}
.field input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:var(--fg);
font:inherit;font-size:15px;padding:10px 0}
.hint{color:var(--muted);font-size:12px}
.url-pane .hint{margin:10px 0 0}
.suggest{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:14px}
.c-bar{display:flex;align-items:center;gap:4px;flex-wrap:wrap;padding:4px 8px 8px 8px;
border-top:1px solid var(--line)}
.tool{appearance:none;border:0;background:none;cursor:pointer;display:inline-flex;
align-items:center;gap:8px;padding:10px 8px;border-radius:4px;font-size:14px;font-weight:600;
color:var(--muted);transition:background-color .15s}
.tool:hover{background:var(--hover)}
.tool svg.i{color:var(--blue)}
.tool.example svg.i{color:#e7a33e}
select{font:inherit;font-size:14px;font-weight:600;color:var(--muted);background:transparent;
border:0;border-radius:4px;padding:10px 4px;cursor:pointer}
select:hover{background:var(--hover)}
.switch{display:inline-flex;align-items:center;gap:8px;font-size:14px;font-weight:600;
color:var(--muted);cursor:pointer;user-select:none;padding:10px 8px;border-radius:4px}
.switch:hover{background:var(--hover)}
.switch input{appearance:none;margin:0;width:40px;height:24px;border-radius:12px;
background:var(--muted);position:relative;cursor:pointer;transition:background-color .2s}
.switch input::before{content:"";position:absolute;top:2px;left:2px;width:20px;height:20px;
border-radius:50%;background:var(--card);transition:transform .2s var(--ease)}
.switch input:checked{background:var(--green)}
.switch input:checked::before{transform:translateX(16px)}
.caret{font:12px var(--mono);color:var(--faint);white-space:nowrap;padding:0 6px}
.pill{appearance:none;cursor:pointer;border:0;border-radius:24px;font-size:16px;font-weight:600;
padding:6px 16px;min-height:32px;display:inline-flex;align-items:center;justify-content:center;
gap:8px;transition:background-color .15s,box-shadow .15s,color .15s,transform .12s}
.pill.primary{background:var(--blue);color:var(--card)}
.pill.primary:hover{background:var(--blue-hover)}
.pill.primary:disabled{opacity:.7;cursor:progress}
.pill.secondary{background:transparent;color:var(--blue);box-shadow:inset 0 0 0 1px var(--blue);
font-size:14px;padding:4px 12px;min-height:28px}
.pill.secondary:hover{background:var(--blue-soft);box-shadow:inset 0 0 0 2px var(--blue)}
.pill:active,.tool:active,.pf:active,.act:active{transform:scale(.97)}
.spinner{width:14px;height:14px;border:2px solid currentColor;border-right-color:transparent;
border-radius:50%;animation:spin .7s linear infinite;display:none}
.busy .spinner{display:inline-block}
.progress{position:absolute;top:0;left:0;right:0;height:3px;opacity:0;overflow:hidden;
transition:opacity .2s;pointer-events:none}
.progress::after{content:"";position:absolute;top:0;bottom:0;width:40%;background:var(--blue);
animation:slide 1.1s ease-in-out infinite}
.loading .progress{opacity:1}

.sortline{display:flex;align-items:center;gap:8px;margin:12px 0;color:var(--muted);
font-size:12px}
.sortline::before{content:"";flex:1;height:1px;background:var(--line)}
.opts{display:inline-flex;align-items:center;gap:2px;flex-wrap:wrap}
#status{margin:0 0 8px;padding:12px 16px;border-radius:8px;background:var(--card);
box-shadow:var(--ring);font-size:14px;color:var(--muted)}
#status:empty{display:none}
#status.error{color:var(--error);background:var(--error-soft);box-shadow:none}
#result{transition:opacity .25s}
#result.stale{opacity:.5}

.post{padding-bottom:4px}
.post-head{display:flex;gap:8px;padding:12px 16px 0}
.score-avatar{flex:none;width:64px;height:64px;border-radius:50%;display:grid;
place-items:center;align-content:center;background:var(--sunken);
box-shadow:inset 0 0 0 3px var(--ring-color,var(--line));transition:box-shadow .3s}
.score-avatar.good{--ring-color:var(--ok)}
.score-avatar.mid{--ring-color:var(--warn)}
.score-avatar.bad{--ring-color:var(--error)}
.score-num{font-size:22px;line-height:1;font-weight:700;font-variant-numeric:tabular-nums}
.score-of{font-size:10px;color:var(--faint);font-weight:600}
.who{min-width:0;padding-top:2px}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:16px;font-weight:600}
.badge::after{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.badge.pass{color:var(--ok)}
.badge.fail{color:var(--error)}
.meta{margin:2px 0 0;font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.time{margin:2px 0 0;font-size:12px;color:var(--faint)}
.meter{height:4px;margin:12px 16px 0;border-radius:2px;background:var(--sunken);overflow:hidden}
.meter i{display:block;height:100%;transform-origin:left;transform:scaleX(0);
transition:transform .9s var(--ease),background-color .3s}
.meter i.good{background:var(--ok)}
.meter i.mid{background:var(--warn)}
.meter i.bad{background:var(--error)}
.filters{display:flex;gap:8px;flex-wrap:wrap;padding:12px 16px 4px}
.pf{appearance:none;cursor:pointer;border:0;border-radius:16px;padding:4px 12px;font-size:14px;
font-weight:600;color:var(--muted);background:transparent;box-shadow:inset 0 0 0 1px var(--muted);
transition:background-color .15s,color .15s,box-shadow .15s}
.pf:hover{background:var(--hover);box-shadow:inset 0 0 0 2px var(--muted)}
.pf[aria-pressed=true]{background:var(--green);color:var(--card);box-shadow:none}
.pf[aria-pressed=true]:hover{background:var(--green-hover)}
.pf .n{margin-left:6px;font-variant-numeric:tabular-nums}
.pf.zero{opacity:.6}
.list{padding:0 16px}
.group-title{margin:14px 0 6px;font-size:14px;font-weight:600}
.group-title span{color:var(--faint);font-weight:400;margin-left:4px}
.finding{display:flex;gap:8px;margin:0 0 10px}
.c-avatar{flex:none;width:32px;height:32px;border-radius:50%;display:grid;place-items:center;
font-weight:700;font-size:15px;color:var(--sev);background:var(--sev-soft)}
.finding.error{--sev:var(--error);--sev-soft:var(--error-soft)}
.finding.warn{--sev:var(--warn);--sev-soft:var(--warn-soft)}
.finding.info{--sev:var(--info);--sev-soft:var(--sunken)}
.c-bubble{flex:1;min-width:0;background:var(--bubble);border-radius:0 8px 8px 8px;
padding:8px 12px;transition:box-shadow .15s,background-color .15s}
.finding.jump{cursor:pointer}
.finding.jump:hover .c-bubble{box-shadow:inset 0 0 0 1px var(--line)}
.finding.active .c-bubble{box-shadow:inset 0 0 0 2px var(--blue)}
.f-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.sev{font-size:14px;font-weight:600}
.f-id{font:12px var(--mono);color:var(--faint)}
.f-id::before{content:"\\00b7";margin-right:6px;font-family:var(--font)}
.f-line{margin-left:auto;font-size:12px;font-weight:600;color:var(--muted);white-space:nowrap}
button.f-line{appearance:none;border:0;background:none;cursor:pointer;color:var(--blue);
padding:2px 6px;border-radius:4px}
button.f-line:hover{background:var(--blue-soft);text-decoration:underline}
.msg{margin:4px 0 0;overflow-wrap:anywhere}
.fix{margin:4px 0 0;color:var(--muted);overflow-wrap:anywhere}
.all-clear{padding:20px 0;text-align:center;color:var(--muted)}
.all-clear b{display:block;color:var(--ok);font-size:16px}
.post-actions{display:flex;gap:4px;margin:4px 16px 0;padding:4px 0;
border-top:1px solid var(--line)}
.act{appearance:none;border:0;background:none;cursor:pointer;flex:1;display:inline-flex;
align-items:center;justify-content:center;gap:6px;padding:10px 8px;border-radius:4px;
font-size:14px;font-weight:600;color:var(--muted);transition:background-color .15s}
.act:hover{background:var(--hover)}
.empty-post{padding-bottom:16px}
.empty-post .score-avatar{color:var(--faint)}
.es-title{font-size:16px;font-weight:600}

.news{padding:12px 0 8px}
.news h2{font-size:16px;font-weight:600;margin:0 16px 4px}
.news ul{list-style:none;margin:0;padding:0}
.news li{display:flex;gap:10px;padding:8px 16px}
.news li::before{content:"";flex:none;width:6px;height:6px;margin-top:7px;border-radius:50%;
background:var(--muted)}
.news b{display:block;font-size:14px}
.news span{display:block;font-size:12px;color:var(--muted)}
.news .note{margin:4px 16px 0;padding-top:10px;border-top:1px solid var(--line);font-size:12px;
color:var(--muted)}
.foot{margin:16px 8px 0;text-align:center;font-size:12px;color:var(--muted);line-height:1.8}
.foot a{color:var(--muted);font-weight:400;margin:0 6px}
.foot a:hover{color:var(--blue)}

.rise{animation:rise .42s var(--ease) both}
.fade{animation:fade .2s ease-out both}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(260%)}}

@media (max-width:1127px){
.layout{grid-template-columns:225px minmax(0,1fr);grid-template-areas:"left feed" "right feed";
grid-template-rows:auto 1fr}
.left,.right{position:static}}
@media (max-width:767px){
.layout{grid-template-columns:1fr;grid-template-areas:"left" "feed" "right";padding:12px 8px 32px;
gap:12px}
.navlinks a{min-width:56px;font-size:0}.navlinks a svg.i{margin-bottom:0}
.brand span.name{display:none}.caret{display:none}
.profile{display:flex;align-items:center;gap:12px;padding:12px;text-align:left}
.profile .cover,.profile .pstats,.profile .fine{display:none}
.profile .logo{margin:0;width:48px;height:48px;font-size:18px;border:0;flex:none}
.profile h1{margin:0}.headline{margin:2px 0 0}textarea{min-height:240px}
.c-bar .pill.primary{flex:1 1 100%;margin-top:4px}.c-bar .spacer{display:none}
.act span{font-size:12px}}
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

function icon(name) {
  const node = $("icons").content.querySelector(`[data-i="${name}"]`).cloneNode(true);
  node.removeAttribute("data-i");
  return node;
}

function moveThumb() {
  const tab = document.querySelector(".seg [aria-selected=true]");
  const thumb = document.querySelector(".seg .thumb");
  thumb.style.width = tab.offsetWidth + "px";
  thumb.style.transform = `translateX(${tab.offsetLeft}px)`;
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
  if (mode !== "draft") show("draft");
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

function grade(score) {
  return score >= 90 ? "good" : score >= 70 ? "mid" : "bad";
}

function areaOf(check) {
  const prefix = check.split(".")[0];
  return AREAS.find(([key]) => key === prefix)?.[1] || "Other";
}

function copyButton(iconName, label, text) {
  const button = el("button", "act");
  button.type = "button";
  const span = el("span", "", label);
  button.append(icon(iconName), span);
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text());
    span.textContent = "Copied";
    setTimeout(() => { span.textContent = label; }, 1500);
  });
  return button;
}

function buildSummary() {
  const post = el("article", "card post rise");
  const head = el("div", "post-head");
  const big = el("div", "score-avatar");
  big.setAttribute("role", "img");
  const num = el("b", "score-num", "0");
  big.append(num, el("span", "score-of", "/ 100"));
  const who = el("div", "who");
  const badge = el("span", "badge");
  const meta = el("p", "meta");
  who.append(badge, meta, el("p", "time", "Rule checks · just now"));
  head.append(big, who);

  const meter = el("div", "meter");
  meter.setAttribute("aria-hidden", "true");
  const fill = el("i");
  meter.append(fill);

  const filters = el("div", "filters");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "Filter findings");
  const filterButtons = {};
  for (const [key, label] of [["all", "All"], ["error", "Errors"], ["warn", "Warnings"],
                              ["info", "Tips"]]) {
    const b = el("button", "pf", label);
    b.type = "button";
    const n = el("span", "n", "0");
    b.append(n);
    b.addEventListener("click", () => {
      if (filter === key) return;
      filter = key;
      // Keep the height while switching, so a shorter list doesn't jump the scroll.
      view.list.style.minHeight = Math.max(view.list.offsetHeight,
        parseFloat(view.list.style.minHeight) || 0) + "px";
      syncFilters();
      renderList(true);
    });
    filters.append(b);
    filterButtons[key] = {button: b, n};
  }

  const list = el("div", "list");
  const actions = el("div", "post-actions");
  actions.append(copyButton("copy", "Copy as Markdown", () => asMarkdown(last)));
  const share = copyButton("link", "Copy share link", () => {
    const link = new URL(location.href);
    link.search = new URLSearchParams({url: last.source}).toString();
    return link.toString();
  });
  actions.append(share);
  post.append(head, meter, filters, list, actions);
  $("result").replaceChildren(post);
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
  v.big.className = "score-avatar " + grade(result.score);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    v.fill.className = grade(result.score);
    v.fill.style.transform = `scaleX(${result.score / 100})`;
  }));
  tween(v.num, v.score, result.score);
  v.score = result.score;
  v.badge.className = "badge " + (result.passed ? "pass" : "fail");
  v.badge.textContent = result.passed ? "Ready to publish" : "Not ready to publish";
  const parts = [`${result.word_count} words`];
  if (result.title) parts.unshift(`"${result.title}"`);
  parts.push(result.passed ? "no errors" : "fix the errors first");
  v.meta.textContent = parts.join(" · ");
  v.share.hidden = !result.source || result.source === "inline";
  const counts = {all: result.findings.length, error: 0, warn: 0, info: 0};
  for (const f of result.findings) counts[f.severity] += 1;
  for (const [key, {button, n}] of Object.entries(v.filterButtons)) {
    n.textContent = String(counts[key]);
    button.classList.toggle("zero", counts[key] === 0 && key !== "all");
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
  if (box.top < 60 || box.bottom > innerHeight) {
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
      title.append(el("span", "", `(${items.length})`));
      group.append(title);
      for (const f of items) {
        const row = el("article", "finding " + f.severity);
        const avatar = el("span", "c-avatar", f.severity === "info" ? "i" : "!");
        avatar.setAttribute("aria-hidden", "true");
        const bubble = el("div", "c-bubble");
        const top = el("div", "f-top");
        top.append(el("span", "sev", SEV_LABEL[f.severity]), el("code", "f-id", f.check));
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
        bubble.append(top, el("p", "msg", f.message));
        if (f.fix) bubble.append(el("p", "fix", f.fix));
        row.append(avatar, bubble);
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
  const card = document.querySelector(".composer");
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
    if (!quiet) {  // the result sits below the editor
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


_ICONS = {
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "chart": '<path d="M4 20V11M10 20V5M16 20v-6M21 20H3"/>',
    "code": '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/>'
            '<path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
            '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18'
             'M6 18l2.5-2.5M15.5 8.5 18 6"/>',
}


def _icon(name: str, attr: str = "") -> str:
    return f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"{attr}>{_ICONS[name]}</svg>'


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
<header class="nav"><div class="nav-in">
<a class="brand" href="./"><span class="logo" aria-hidden="true">gg</span>
<span class="name">geo-gate</span></a>
<nav class="navlinks"><a href="./" aria-current="page">{_icon("check")}Check</a>
<a href="report">{_icon("chart")}Report</a>
<a href="https://github.com/laavanjan/geo-gate">{_icon("code")}GitHub</a></nav>
</div></header>

<main class="layout">
<aside class="left">
<div class="card profile">
<div class="cover"></div>
<span class="logo" aria-hidden="true">gg</span>
<div class="pt"><h1>Is this draft ready to publish?</h1>
<p class="headline">Pre-publish checks for SEO, structured data, accessibility and AI
search, with a fix for every issue.</p></div>
<div class="pstats">
<div><span>Rules</span><b>30</b></div>
<div><span>Areas checked</span><b>6</b></div>
<div><span>Cost per check</span><b>Free</b></div>
</div>
<p class="fine">No sign-up. Nothing you paste is stored.</p>
</div>
</aside>

<div class="feed">
<section class="card composer" aria-label="What to check">
<div class="progress" aria-hidden="true"></div>
<div class="c-top">
<span class="logo" aria-hidden="true">gg</span>
<div class="seg" role="tablist" aria-label="Input type">
<button id="tab-draft" role="tab" aria-selected="true" aria-controls="panel-draft"
 type="button">Paste a draft</button>
<button id="tab-url" role="tab" aria-selected="false" aria-controls="panel-url"
 tabindex="-1" type="button">Check a URL</button>
<span class="thumb" aria-hidden="true"></span>
</div>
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
<button class="pill secondary" type="button" data-url="https://h2o.ai/">h2o.ai</button>
<button class="pill secondary" type="button" data-url="https://www.python.org/">python.org</button>
</div>
</div>

<div class="c-bar">
<button class="tool example" id="example" type="button">{_icon("spark")}Example</button>
<span class="opts" id="draft-opts">
<select id="format" aria-label="Format"><option value="markdown">Markdown</option>
<option value="html">HTML</option></select>
<label class="switch"><input type="checkbox" id="live" checked> Live</label>
<span class="caret" id="caret">Ln 1, Col 1</span>
</span>
<span class="spacer"></span>
<button class="pill primary" id="run" type="button">
<span class="spinner" aria-hidden="true"></span><span id="label">Check</span></button>
</div>
</section>

<div class="sortline"><span>Result</span></div>
<section class="output" id="output" aria-label="Result">
<p id="status" role="status" aria-live="polite"></p>
<div id="result"><div class="card post empty-post"><div class="post-head">
<div class="score-avatar" aria-hidden="true"><b class="score-num">&ndash;</b>
<span class="score-of">/ 100</span></div>
<div class="who"><span class="es-title">No check yet</span>
<p class="meta">Paste a draft or tap Example. With Live on, the score updates as you edit,
and each finding links to its line.</p></div>
</div></div></div>
</section>
</div>

<aside class="right">
<div class="card news">
<h2>What it checks</h2>
<ul>
<li><div><b>Search basics</b><span>Title and description length, one H1, heading order,
slug</span></div></li>
<li><div><b>Structured data</b><span>Valid schema.org JSON-LD for articles and
FAQs</span></div></li>
<li><div><b>AI search</b><span>Answer-first opening, question headings, sourced
statistics</span></div></li>
<li><div><b>Links</b><span>Empty, vague or http links; no internal links</span></div></li>
<li><div><b>Accessibility</b><span>Images without alt text</span></div></li>
<li><div><b>Content</b><span>Thin pages and leftover TODOs</span></div></li>
</ul>
<p class="note">This demo runs the rule checks only. The full tool also reviews risky claims
with Claude and tracks how often AI assistants mention a brand.</p>
</div>
<p class="foot"><a href="report">Weekly report</a><a
 href="https://github.com/laavanjan/geo-gate">Source on GitHub</a><br>
Built by Laavanjan Luckkumikanthan &middot; Python on AWS Lambda</p>
</aside>
</main>

<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<template id="icons">{_icon("copy", ' data-i="copy"')}{_icon("link", ' data-i="link"')}</template>
<script>{SCRIPT}</script>
</body>
</html>
"""
