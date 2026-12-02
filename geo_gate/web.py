"""The public "Try it" page served at ``/``.

It posts to ``/api/try``, which runs the rule checks only (no model, no cost), and
renders the findings in the browser. Every value from the server is written with
``textContent``, never as HTML, and the page is served with a strict CSP that
allows exactly this page's inline script and style by hash.

One search-style box takes either a URL or a whole draft; the page works out which.
A check of a URL can be shared: ``/?url=https://example.com/`` runs it on load, and
``/?example`` runs the sample draft with problems.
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
--fg:#09090b;--muted:#71717a;--faint:#a1a1aa;--dots:#d4d4d8;
--accent:#059669;--accent-strong:#047857;--accent-soft:#ecfdf5;--on-accent:#fff;
--error:#dc2626;--error-soft:#fef2f2;--warn:#d97706;--warn-soft:#fffbeb;--info:#52525b;
--ok:#059669;--ok-soft:#ecfdf5;--select:rgba(5,150,105,.2);
--shadow:0 1px 2px rgba(9,9,11,.04),0 10px 30px -14px rgba(9,9,11,.16);
--ease:cubic-bezier(.2,.7,.2,1);
--mono:ui-monospace,SFMono-Regular,"Cascadia Mono",Consolas,monospace}
@media (prefers-color-scheme:dark){:root{
--bg:#09090b;--surface:#131316;--sunken:#1c1c21;--line:#27272a;--line-strong:#3f3f46;
--fg:#fafafa;--muted:#a1a1aa;--faint:#71717a;--dots:#27272a;
--accent:#34d399;--accent-strong:#6ee7b7;--accent-soft:#0b2a20;--on-accent:#052e1f;
--error:#f87171;--error-soft:#2a1314;--warn:#fbbf24;--warn-soft:#2a2008;--info:#a1a1aa;
--ok:#34d399;--ok-soft:#0b2a20;--select:rgba(52,211,153,.25);--shadow:0 1px 2px rgba(0,0,0,.5)}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--fg);
background:var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button{font:inherit;color:inherit}
svg.i{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round;flex:none}
.wrap{max-width:1040px;margin:0 auto;padding:0 24px}

.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.brand{display:inline-flex;align-items:center;gap:10px;font-weight:650;color:var(--fg)}
.brand:hover{text-decoration:none}
.logo{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:8px;
background:var(--fg);color:var(--bg)}
.logo svg.i{width:16px;height:16px;stroke-width:2.4}
.top nav{display:flex;gap:4px;font-size:14px}
.top nav a{color:var(--muted);padding:6px 12px;border-radius:8px;
transition:color .15s,background-color .15s}
.top nav a:hover{color:var(--fg);background:var(--sunken);text-decoration:none}

.hero{position:relative;text-align:center;padding:64px 24px 28px}
.hero::before{content:"";position:absolute;inset:0;z-index:-1;
background-image:radial-gradient(var(--dots) 1px,transparent 1px);background-size:22px 22px;
-webkit-mask-image:radial-gradient(ellipse 70% 80% at 50% 30%,#000 30%,transparent 75%);
mask-image:radial-gradient(ellipse 70% 80% at 50% 30%,#000 30%,transparent 75%)}
.eyebrow{display:inline-flex;align-items:center;gap:8px;margin:0 0 20px;font-size:13px;
color:var(--muted);padding:5px 14px;border:1px solid var(--line);border-radius:999px;
background:var(--surface)}
.eyebrow .dot{width:7px;height:7px;border-radius:50%;background:var(--accent)}
h1{font-size:clamp(34px,5.4vw,60px);line-height:1.03;letter-spacing:-.045em;font-weight:700;
margin:0 auto 16px;max-width:15ch}
.lede{color:var(--muted);margin:0 auto 32px;max-width:52ch;font-size:17px}

.search{position:relative;display:flex;align-items:center;gap:10px;max-width:720px;
margin:0 auto;padding:8px 8px 8px 20px;background:var(--surface);border:1px solid var(--line);
border-radius:999px;box-shadow:var(--shadow);text-align:left;overflow:hidden;
transition:border-color .2s,box-shadow .2s,border-radius .25s var(--ease)}
.search:focus-within{border-color:var(--accent);
box-shadow:var(--shadow),0 0 0 4px var(--accent-soft)}
.search.multi{flex-wrap:wrap;border-radius:20px;padding:12px 10px 10px 20px}
.search .s-icon{color:var(--faint)}
.search.multi .s-icon{display:none}
.search.multi #q{flex-basis:100%}
.search.multi .go{margin-left:auto}
#q{flex:1;min-width:0;border:0;outline:0;resize:none;background:transparent;color:var(--fg);
font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:6px 0;height:38px;
overflow:hidden}
.search.multi #q{font:13.5px/1.7 var(--mono)}
#q::placeholder{color:var(--faint)}
#q::selection{background:var(--select)}
.mode{flex:none;font-size:12px;font-weight:600;color:var(--muted);background:var(--sunken);
padding:3px 10px;border-radius:999px}
.go{flex:none;appearance:none;border:0;cursor:pointer;background:var(--accent);
color:var(--on-accent);font-weight:650;font-size:15px;padding:10px 22px;border-radius:999px;
display:inline-flex;align-items:center;gap:8px;transition:background-color .15s,transform .12s}
.go:hover{background:var(--accent-strong)}
.go:disabled{opacity:.7;cursor:progress}
.spinner{width:14px;height:14px;border:2px solid currentColor;border-right-color:transparent;
border-radius:50%;animation:spin .7s linear infinite;display:none}
.busy .spinner{display:inline-block}
.progress{position:absolute;left:0;right:0;bottom:0;height:2px;opacity:0;overflow:hidden;
transition:opacity .2s;pointer-events:none}
.progress::after{content:"";position:absolute;top:0;bottom:0;width:35%;background:var(--accent);
animation:slide 1.1s ease-in-out infinite}
.loading .progress{opacity:1}
.under{display:flex;align-items:center;gap:8px;flex-wrap:wrap;max-width:720px;
margin:14px auto 0;padding:0 8px}
.hint{color:var(--muted);font-size:13px}
.chip{appearance:none;cursor:pointer;border:1px solid var(--line);background:var(--surface);
font-size:13px;padding:4px 12px;border-radius:999px;color:var(--fg);
transition:border-color .15s,color .15s,transform .12s}
.chip:hover{border-color:var(--accent);color:var(--accent)}
.spacer{flex:1}
.switch{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:var(--muted);
cursor:pointer;user-select:none}
.switch input{appearance:none;margin:0;width:32px;height:18px;border-radius:999px;
background:var(--line-strong);position:relative;cursor:pointer;transition:background-color .2s}
.switch input::before{content:"";position:absolute;top:2px;left:2px;width:14px;height:14px;
border-radius:50%;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.3);
transition:transform .2s var(--ease)}
.switch input:checked{background:var(--accent)}
.switch input:checked::before{transform:translateX(14px)}
.caret{font:12px var(--mono);color:var(--faint)}
#status{max-width:720px;margin:14px auto 0;font-size:14px;color:var(--muted)}
#status:empty{display:none}
#status.error{color:var(--error);background:var(--error-soft);padding:10px 14px;
border-radius:12px}

.results{padding-top:36px;transition:opacity .25s}
.results.stale{opacity:.5}
.bento{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:20px;
min-width:0}
button.tile{appearance:none;cursor:pointer;text-align:left;
transition:border-color .15s,transform .15s var(--ease),background-color .15s}
button.tile:hover{border-color:var(--line-strong);transform:translateY(-2px)}
button.tile[aria-pressed=true]{border-color:var(--fg);background:var(--sunken)}
.t-score{grid-column:span 2;grid-row:span 2;display:flex;flex-direction:column}
.badge{align-self:flex-start;display:inline-flex;align-items:center;gap:7px;font-size:13px;
font-weight:600;padding:4px 12px;border-radius:999px}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.badge.pass{color:var(--ok);background:var(--ok-soft)}
.badge.fail{color:var(--error);background:var(--error-soft)}
.big{display:flex;align-items:baseline;gap:6px;margin:14px 0 12px}
.num{font-size:88px;line-height:.9;font-weight:750;letter-spacing:-.06em;
font-variant-numeric:tabular-nums}
.of{font-size:20px;color:var(--faint);font-weight:600}
.meter{height:8px;border-radius:999px;background:var(--sunken);overflow:hidden}
.meter i{display:block;height:100%;border-radius:inherit;transform-origin:left;
transition:transform .9s var(--ease),background-color .3s}
.meter i.good{background:var(--ok)}
.meter i.mid{background:var(--warn)}
.meter i.bad{background:var(--error)}
.meta{margin:12px 0 0;color:var(--muted);font-size:14px;overflow-wrap:anywhere}
.acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:auto;padding-top:16px}
.t-stat .lbl,.t-clean .lbl,.t-fix .lbl,.t-areas .lbl{display:block;font-size:13px;
font-weight:600;color:var(--muted)}
.t-stat b,.t-clean b{display:block;font-size:40px;line-height:1.1;font-weight:700;
letter-spacing:-.03em;margin-top:8px;font-variant-numeric:tabular-nums}
.t-stat.error b{color:var(--error)}
.t-stat.warn b{color:var(--warn)}
.t-stat.info b{color:var(--info)}
.t-stat b.zero{color:var(--faint)}
.t-clean b{color:var(--ok)}
.t-clean b.mid{color:var(--warn)}
.t-clean b.low{color:var(--error)}
.t-clean small{color:var(--faint);font-size:16px;font-weight:600}
.t-fix{grid-column:span 2;display:flex;flex-direction:column}
.t-fix .lbl{display:flex;align-items:center;gap:6px;color:var(--accent)}
.t-fix .lbl svg.i{width:16px;height:16px}
.t-fix .msg{font-size:17px;font-weight:600;margin:10px 0 4px;line-height:1.4}
.t-fix .fix{margin:0;color:var(--muted);font-size:14px}
.t-fix .goto{align-self:flex-start;margin-top:auto}
.t-fix .clear{margin:10px 0 0;font-size:17px;font-weight:600;color:var(--ok)}
.t-areas{grid-column:span 2}
.areas{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;margin-top:10px}
.area{appearance:none;border:0;background:none;cursor:pointer;display:flex;align-items:center;
gap:8px;padding:8px 10px;border-radius:10px;font-size:14px;text-align:left;
transition:background-color .15s}
.area:hover{background:var(--sunken)}
.area[aria-pressed=true]{background:var(--sunken);box-shadow:inset 0 0 0 1px var(--fg)}
.area .d{width:8px;height:8px;border-radius:50%;flex:none;background:var(--ok)}
.area .d.warn{background:var(--warn)}
.area .d.error{background:var(--error)}
.area .c{margin-left:auto;color:var(--muted);font-variant-numeric:tabular-nums;font-size:13px}
.link{appearance:none;border:0;background:none;cursor:pointer;color:var(--accent);
font-size:14px;font-weight:600;padding:4px 0}
.link:hover{text-decoration:underline}
.small{appearance:none;cursor:pointer;border:1px solid var(--line);background:var(--surface);
font-size:13px;font-weight:550;padding:5px 12px;border-radius:999px;
transition:border-color .15s,transform .12s}
.small:hover{border-color:var(--line-strong)}
.t-list{margin-top:12px;padding:8px 0}
.l-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 20px 12px}
.l-head h2{font-size:17px;margin:0;letter-spacing:-.01em}
.l-head .hint{flex:1}
.f-row{position:relative;display:grid;grid-template-columns:auto 1fr auto;gap:4px 14px;
padding:14px 20px;border-top:1px solid var(--line);transition:background-color .15s}
.f-row.jump{cursor:pointer}
.f-row.jump:hover{background:var(--sunken)}
.f-row.active{background:var(--accent-soft)}
.sev{align-self:start;margin-top:2px;font-size:11px;font-weight:700;letter-spacing:.04em;
text-transform:uppercase;padding:2px 8px;border-radius:6px;white-space:nowrap}
.f-row.error .sev{color:var(--error);background:var(--error-soft)}
.f-row.warn .sev{color:var(--warn);background:var(--warn-soft)}
.f-row.info .sev{color:var(--info);background:var(--sunken)}
.f-row .msg{margin:0;font-weight:550;overflow-wrap:anywhere}
.f-row .fix{margin:2px 0 0;color:var(--muted);font-size:14px;overflow-wrap:anywhere}
.f-row .id{display:block;margin-top:4px;font:12px var(--mono);color:var(--faint)}
.f-line{align-self:start;font-size:13px;white-space:nowrap;color:var(--muted)}
button.f-line{appearance:none;border:1px solid var(--line);background:var(--surface);
cursor:pointer;color:var(--fg);padding:2px 10px;border-radius:999px;font-weight:550;
transition:border-color .15s,color .15s}
button.f-line:hover{border-color:var(--accent);color:var(--accent)}
.empty{padding:24px 20px;text-align:center;color:var(--muted);border-top:1px solid var(--line)}

.features{padding-top:88px}
.features h2{font-size:28px;letter-spacing:-.03em;margin:0 0 8px;text-align:center}
.features>p{text-align:center;color:var(--muted);margin:0 auto 28px;max-width:56ch}
.fgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.feat .ic{display:inline-grid;place-items:center;width:36px;height:36px;border-radius:10px;
background:var(--sunken);color:var(--fg);margin-bottom:14px}
.feat h3{font-size:16px;margin:0 0 4px;letter-spacing:-.01em}
.feat p{margin:0;color:var(--muted);font-size:14px}
.feat.hl{background:var(--accent-soft);border-color:transparent}
.feat.hl .ic{background:var(--accent);color:var(--on-accent)}
footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:72px;
padding-top:20px;padding-bottom:40px;border-top:1px solid var(--line);color:var(--faint);
font-size:13px}

.rise{animation:rise .45s var(--ease) both}
@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(300%)}}

@media (max-width:820px){
.bento{grid-template-columns:repeat(2,minmax(0,1fr))}
.t-score{grid-row:auto}.fgrid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:560px){
.wrap{padding:0 16px}.hero{padding:40px 16px 20px}
.search{padding-left:14px}.search .s-icon{display:none}.go{padding:10px 16px}
.t-fix,.t-areas{grid-column:span 2}.areas{grid-template-columns:1fr}
.num{font-size:72px}.fgrid{grid-template-columns:1fr}
.f-row{grid-template-columns:1fr}.f-row .sev{justify-self:start}.caret{display:none}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{
animation-duration:.01ms!important;animation-iteration-count:1!important;
transition-duration:.01ms!important}}
"""

SCRIPT = r"""
const $ = (id) => document.getElementById(id);
const SEV_ORDER = {error: 0, warn: 1, info: 2};
const SEV_LABEL = {error: "Error", warn: "Warning", info: "Tip"};
const AREAS = [["seo", "Search basics"], ["schema", "Structured data"], ["geo", "AI search"],
               ["links", "Links"], ["a11y", "Accessibility"], ["content", "Content"]];
const AREA_NAME = Object.fromEntries([...AREAS, ["claims", "Claims"]]);
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const box = $("q");
let last = null;
let shownScore = 0;
let sev = "all";
let area = null;
let seq = 0;
let inflight = null;
let typingTimer = null;
let view = null;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function areaKey(check) { return check.split(".")[0]; }
function grade(score) { return score >= 90 ? "good" : score >= 70 ? "mid" : "bad"; }

// One box takes a URL or a draft: a single line that looks like an address is a URL.
function parseInput() {
  const value = box.value.trim();
  if (!value) return null;
  if (!value.includes("\n") && /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/\S*)?$/i.test(value)) {
    return {url: /^https?:\/\//i.test(value) ? value : "https://" + value};
  }
  return {content: box.value, format: value.startsWith("<") ? "html" : "markdown"};
}

function autosize() {
  box.style.height = "auto";
  const max = Math.round(innerHeight * 0.6);
  box.style.height = Math.min(box.scrollHeight, max) + "px";
  box.style.overflowY = box.scrollHeight > max ? "auto" : "hidden";
}

function syncMode() {
  const p = parseInput();
  $("box").classList.toggle("multi", box.value.includes("\n"));
  $("mode").hidden = !p;
  if (p) $("mode").textContent = p.url ? "URL" : p.format === "html" ? "HTML draft" : "Draft";
  $("caret").hidden = !box.value.includes("\n");
}

function fill(value) {
  box.value = value;
  syncMode();
  autosize();
}

box.addEventListener("input", () => { syncMode(); autosize(); scheduleLive(); });
box.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.metaKey &&
      !box.value.includes("\n")) {
    e.preventDefault();
    run();
  }
});
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); run(); }
});
addEventListener("resize", autosize);
$("run").addEventListener("click", () => run());
$("example").addEventListener("click", () => {
  fill($("example-text").content.textContent);
  run();
});
for (const chip of document.querySelectorAll("[data-url]")) {
  chip.addEventListener("click", () => { fill(chip.dataset.url); run(); });
}

function scheduleLive() {
  clearTimeout(typingTimer);
  const p = parseInput();
  if (!$("live").checked || !p || p.url || box.value.trim().length < 20) return;
  typingTimer = setTimeout(() => run({quiet: true}), 600);
}

function tween(node, from, to) {
  if (REDUCED || from === to) { node.textContent = String(to); return; }
  const start = performance.now(), duration = 700;
  const step = (now) => {
    const t = Math.min(1, (now - start) / duration);
    node.textContent = String(Math.round(from + (to - from) * (1 - Math.pow(1 - t, 3))));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function copyButton(label, text) {
  const button = el("button", "small", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text());
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = label; }, 1500);
  });
  return button;
}

function render(fresh) {
  const r = last;
  const canJump = r.source === "inline";
  const counts = {error: 0, warn: 0, info: 0};
  const byArea = {};
  for (const f of r.findings) {
    counts[f.severity] += 1;
    const key = areaKey(f.check);
    byArea[key] = byArea[key] || {n: 0, worst: "info"};
    byArea[key].n += 1;
    if (SEV_ORDER[f.severity] < SEV_ORDER[byArea[key].worst]) byArea[key].worst = f.severity;
  }

  const grid = el("div", "bento");
  const score = el("div", "tile t-score");
  score.append(el("span", "badge " + (r.passed ? "pass" : "fail"),
                  r.passed ? "Ready to publish" : "Not ready to publish"));
  const big = el("div", "big");
  big.setAttribute("role", "img");
  big.setAttribute("aria-label", `Score ${r.score} out of 100`);
  const num = el("b", "num", String(shownScore));
  big.append(num, el("span", "of", "/100"));
  const meter = el("div", "meter");
  meter.setAttribute("aria-hidden", "true");
  const bar = el("i", grade(shownScore));
  bar.style.transform = `scaleX(${shownScore / 100})`;
  meter.append(bar);
  const parts = [`${r.word_count} words`];
  if (r.title) parts.unshift(`"${r.title}"`);
  const acts = el("div", "acts");
  acts.append(copyButton("Copy as Markdown", () => asMarkdown(r)));
  if (!canJump) {
    acts.append(copyButton("Copy share link", () => {
      const link = new URL(location.href);
      link.search = new URLSearchParams({url: r.source}).toString();
      return link.toString();
    }));
  }
  score.append(big, meter, el("p", "meta", parts.join(" · ")), acts);
  grid.append(score);

  const statButtons = {};
  for (const [key, label] of [["error", "Errors"], ["warn", "Warnings"], ["info", "Tips"]]) {
    const b = el("button", "tile t-stat " + key);
    b.type = "button";
    const n = el("b", counts[key] ? "" : "zero", String(counts[key]));
    b.append(el("span", "lbl", label), n);
    b.addEventListener("click", () => { sev = sev === key ? "all" : key; refilter(); });
    statButtons[key] = b;
    grid.append(b);
  }
  const clean = AREAS.filter(([k]) => !byArea[k] || byArea[k].worst === "info").length;
  const cleanTile = el("div", "tile t-clean");
  const cb = el("b", clean >= 5 ? "" : clean >= 3 ? "mid" : "low", String(clean));
  cb.append(el("small", "", ` / ${AREAS.length}`));
  cleanTile.append(el("span", "lbl", "Areas in good shape"), cb);
  grid.append(cleanTile);

  const sorted = [...r.findings].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);
  const first = sorted.find((f) => f.severity !== "info");
  const fix = el("div", "tile t-fix");
  const lbl = el("span", "lbl");
  lbl.append(icon("target"), document.createTextNode(first ? "Fix this first" : "Nothing to fix"));
  fix.append(lbl);
  if (first) {
    fix.append(el("p", "msg", first.message));
    if (first.fix) fix.append(el("p", "fix", first.fix));
    if (first.line && canJump) {
      const go = el("button", "link goto", `Go to line ${first.line} →`);
      go.type = "button";
      go.addEventListener("click", () => goToLine(first.line));
      fix.append(go);
    }
  } else {
    fix.append(el("p", "clear", "No errors or warnings. Ready when you are."));
  }
  grid.append(fix);

  const areasTile = el("div", "tile t-areas");
  areasTile.append(el("span", "lbl", "By area"));
  const areas = el("div", "areas");
  const areaButtons = {};
  for (const [key, name] of AREAS) {
    const info = byArea[key];
    const b = el("button", "area");
    b.type = "button";
    b.append(el("span", "d " + (info ? info.worst : "")), el("span", "", name),
             el("span", "c", info ? String(info.n) : "OK"));
    b.addEventListener("click", () => { area = area === key ? null : key; refilter(); });
    areaButtons[key] = b;
    areas.append(b);
  }
  areasTile.append(areas);
  grid.append(areasTile);

  const listTile = el("div", "tile t-list");
  const head = el("div", "l-head");
  const showing = el("span", "hint");
  const reset = el("button", "link", "Show all");
  reset.type = "button";
  reset.addEventListener("click", () => { sev = "all"; area = null; refilter(); });
  head.append(el("h2", "", "All findings"), showing, reset);
  const list = el("div", "list");
  listTile.append(head, list);

  $("result").replaceChildren(grid, listTile);
  view = {statButtons, areaButtons, list, showing, reset, canJump};
  if (fresh) {
    [...grid.children, listTile].forEach((node, i) => {
      node.classList.add("rise");
      node.style.animationDelay = `${Math.min(i, 8) * 40}ms`;
    });
  }
  requestAnimationFrame(() => requestAnimationFrame(() => {
    bar.className = grade(r.score);
    bar.style.transform = `scaleX(${r.score / 100})`;
  }));
  tween(num, shownScore, r.score);
  shownScore = r.score;
  refilter();
}

function refilter() {
  const v = view;
  for (const [key, b] of Object.entries(v.statButtons)) {
    b.setAttribute("aria-pressed", String(sev === key));
  }
  for (const [key, b] of Object.entries(v.areaButtons)) {
    b.setAttribute("aria-pressed", String(area === key));
  }
  const shown = last.findings
    .filter((f) => (sev === "all" || f.severity === sev) && (!area || areaKey(f.check) === area))
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);
  const filtered = sev !== "all" || area;
  const what = sev === "all" ? "findings" : SEV_LABEL[sev].toLowerCase() + "s";
  v.showing.textContent = filtered
    ? `${shown.length} ${what}` + (area ? ` in ${AREA_NAME[area]}` : "")
    : `${shown.length} in total`;
  v.reset.hidden = !filtered;
  const rows = [];
  for (const f of shown) {
    const row = el("div", "f-row " + f.severity);
    const body = el("div");
    body.append(el("p", "msg", f.message));
    if (f.fix) body.append(el("p", "fix", f.fix));
    body.append(el("code", "id", f.check));
    row.append(el("span", "sev", SEV_LABEL[f.severity]), body);
    if (f.line && v.canJump) {
      const tag = el("button", "f-line", `Line ${f.line}`);
      tag.type = "button";
      tag.title = "Show this line in your draft";
      tag.addEventListener("click", (e) => { e.stopPropagation(); goToLine(f.line, row); });
      row.append(tag);
      row.classList.add("jump");
      row.addEventListener("click", () => {
        if (!getSelection().toString()) goToLine(f.line, row);
      });
    } else {
      row.append(el("span", "f-line", f.line ? `HTML line ${f.line}` : ""));
    }
    rows.push(row);
  }
  if (!rows.length) {
    rows.push(el("div", "empty", last.findings.length ? "Nothing matches this filter."
                                                      : "No issues found. Nice work."));
  }
  v.list.replaceChildren(...rows);
}

function icon(name) {
  const node = $("icons").content.querySelector(`[data-i="${name}"]`).cloneNode(true);
  node.removeAttribute("data-i");
  return node;
}

// A hidden copy of the box, used to measure how far down a line sits once text wraps.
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
  const lines = box.value.split("\n");
  if (n < 1 || n > lines.length) return;
  let start = 0;
  for (let i = 0; i < n - 1; i++) start += lines[i].length + 1;
  box.focus({preventScroll: true});
  box.setSelectionRange(start, start + lines[n - 1].length);
  const y = lineTop(box, start);
  if (box.scrollHeight > box.clientHeight) {
    box.scrollTop = Math.max(0, y - box.clientHeight / 3);
  }
  const lineY = box.getBoundingClientRect().top + y - box.scrollTop;
  scrollTo({top: scrollY + lineY - innerHeight / 3, behavior: REDUCED ? "auto" : "smooth"});
  for (const node of document.querySelectorAll(".f-row.active")) node.classList.remove("active");
  if (row) row.classList.add("active");
  showCaret();
}

function showCaret() {
  const before = box.value.slice(0, box.selectionStart);
  $("caret").textContent =
    `Ln ${before.split("\n").length}, Col ${box.selectionStart - before.lastIndexOf("\n")}`;
}
document.addEventListener("selectionchange", () => {
  if (document.activeElement === box) showCaret();
});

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
  const payload = parseInput();
  if (!payload) {
    if (!quiet) { setStatus("Paste a URL or a draft first.", true); box.focus(); }
    return;
  }
  const id = ++seq;
  if (inflight) inflight.abort();
  inflight = new AbortController();
  const button = $("run");
  $("box").classList.add("loading");
  $("output").classList.toggle("stale", Boolean(last));
  if (!quiet) { button.disabled = true; button.classList.add("busy"); }
  setStatus(payload.url ? "Fetching the page..." : "");
  try {
    const res = await fetch("api/try", {method: "POST", signal: inflight.signal,
      headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    const data = await res.json().catch(() => ({}));
    if (id !== seq) return;  // a newer check started; drop this answer
    if (!res.ok) throw new Error(data.error || "The check failed (HTTP " + res.status + ").");
    setStatus("");
    const fresh = !last || !quiet;
    if (!quiet) { sev = "all"; area = null; }
    last = data;
    $("output").hidden = false;
    render(fresh);
    if (!quiet) {
      const top = $("output").getBoundingClientRect().top;
      if (top > innerHeight * 0.6) {
        $("output").scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"});
      }
    }
  } catch (err) {
    if (err.name === "AbortError" || id !== seq) return;
    setStatus(err.message, true);
  } finally {
    if (id === seq) {
      $("box").classList.remove("loading");
      $("output").classList.remove("stale");
      button.disabled = false;
      button.classList.remove("busy");
    }
  }
}

syncMode();
const params = new URLSearchParams(location.search);
const shared = params.get("url");
if (shared) { fill(shared); run(); }
else if (params.has("example")) { fill($("example-text").content.textContent); run(); }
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
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "check": '<path d="m5 12 5 5 9-10"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    "braces": '<path d="M8 4H7a2 2 0 0 0-2 2v4a2 2 0 0 1-2 2 2 2 0 0 1 2 2v4a2 2 0 0 0 2 2h1'
    'M16 4h1a2 2 0 0 1 2 2v4a2 2 0 0 0 2 2 2 2 0 0 0-2 2v4a2 2 0 0 1-2 2h-1"/>',
    "spark": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>'
    '<path d="M19 17v4M17 19h4"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
    '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/>'
    '<circle cx="12" cy="12" r="3"/>',
    "doc": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
    '<path d="M14 3v5h5M9 13h6M9 17h4"/>',
}


def _icon(name: str, attr: str = "") -> str:
    return f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"{attr}>{_ICONS[name]}</svg>'


def _feature(icon: str, title: str, text: str, extra: str = "") -> str:
    return (
        f'<div class="tile feat{extra}"><span class="ic">{_icon(icon)}</span>'
        f"<h3>{title}</h3><p>{text}</p></div>"
    )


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
<a class="brand" href="./"><span class="logo" aria-hidden="true">{_icon("check")}</span>geo-gate</a>
<nav><a href="report">Weekly report</a><a href="https://github.com/laavanjan/geo-gate">GitHub</a></nav>
</div></header>

<main>
<section class="hero">
<p class="eyebrow"><span class="dot"></span>Free &middot; no sign-up &middot; nothing stored</p>
<h1>Is this draft ready to publish?</h1>
<p class="lede">Paste a page address or a whole draft. You get a score and a plain fix for
every SEO, structured data, accessibility and AI-search issue.</p>
<div class="search" id="box">
<span class="s-icon">{_icon("search")}</span>
<textarea id="q" rows="1" spellcheck="false" aria-label="A URL or a draft to check"
 placeholder="Paste a URL or a draft (Markdown or HTML)"></textarea>
<span class="mode" id="mode" hidden></span>
<button class="go" id="run" type="button"><span class="spinner" aria-hidden="true"></span>
Check</button>
<div class="progress" aria-hidden="true"></div>
</div>
<div class="under">
<span class="hint">Try</span>
<button class="chip" type="button" data-url="https://h2o.ai/">h2o.ai</button>
<button class="chip" type="button" data-url="https://www.python.org/">python.org</button>
<button class="chip" type="button" id="example">A draft with problems</button>
<span class="spacer"></span>
<span class="caret" id="caret" hidden></span>
<label class="switch"><input type="checkbox" id="live" checked> Live check</label>
</div>
<p id="status" role="status" aria-live="polite"></p>
</section>

<section class="wrap results" id="output" aria-label="Result" hidden>
<div id="result"></div>
</section>

<section class="wrap features" aria-labelledby="f-title">
<h2 id="f-title">What it checks</h2>
<p>About 30 rules in six areas. Errors block publishing; warnings and tips are worth a
look.</p>
<div class="fgrid">
{
    _feature(
        "spark",
        "AI search",
        "An answer-first opening, question headings, and statistics "
        "that cite a source, so assistants can quote you.",
        " hl",
    )
}
{
    _feature(
        "search",
        "Search basics",
        "Title and description length, one H1, heading order, slug and canonical URL.",
    )
}
{
    _feature(
        "braces",
        "Structured data",
        "Valid schema.org JSON-LD with the fields Article and FAQ pages need.",
    )
}
{_feature("link", "Links", "Empty, vague or http links, and pages with no internal links.")}
{_feature("eye", "Accessibility", "Images without alt text, with decorative images left alone.")}
{_feature("doc", "Content", "Thin pages and leftover placeholders such as TODO or lorem ipsum.")}
</div>
</section>

<footer class="wrap"><span>Built by Laavanjan Luckkumikanthan &middot; Python on AWS
Lambda</span><span>This demo runs the rule checks only &middot;
<a href="https://github.com/laavanjan/geo-gate">Source and tests on GitHub</a></span></footer>
</main>

<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<template id="icons">{_icon("target", ' data-i="target"')}</template>
<script>{SCRIPT}</script>
</body>
</html>
"""
