"""The public "Try it" page served at ``/``: a chat-style reviewer.

You paste a draft or a URL as a message; the reply is the check result. It posts to
``/api/try``, which runs the rule checks only (no model, no cost). Every value from
the server is written with ``textContent``, never as HTML, and the page is served
with a strict CSP that allows exactly this page's inline script and style by hash.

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
--bg:#fff;--panel:#f7f7f5;--user:#f0f0ee;--fg:#1f2328;--muted:#5f6368;--faint:#8b9096;
--line:#e6e6e3;--accent:#0f766e;--accent-soft:#e6f4f2;--hl:#fff3b0;
--error:#d1242f;--error-soft:#fdecec;--warn:#9a6700;--warn-soft:#fff4d6;--info:#6e7781;
--ok:#1a7f37;--ok-soft:#e8f5ec;--shadow:0 2px 14px rgba(0,0,0,.06);
--font:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
--mono:ui-monospace,SFMono-Regular,"Cascadia Mono",Consolas,monospace;
--ease:cubic-bezier(.2,.7,.2,1)}
@media (prefers-color-scheme:dark){:root{
--bg:#141414;--panel:#1f1f1f;--user:#262626;--fg:#ececec;--muted:#a3a3a3;--faint:#737373;
--line:#2f2f2f;--accent:#2dd4bf;--accent-soft:#12302c;--hl:#4a3f10;
--error:#ff7b72;--error-soft:#3a1a1a;--warn:#e3b341;--warn-soft:#33280f;--info:#a3a3a3;
--ok:#56d364;--ok-soft:#14301c;--shadow:none}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;min-height:100vh;display:flex;flex-direction:column;font:15px/1.6 var(--font);
color:var(--fg);background:var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button{font:inherit;color:inherit}
svg.i{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;
stroke-linecap:round;stroke-linejoin:round;flex:none}

.top{position:sticky;top:0;z-index:5;background:var(--bg)}
.top-in{max-width:1100px;margin:0 auto;height:56px;padding:0 16px;display:flex;
align-items:center;gap:6px}
.brand{display:flex;align-items:center;gap:8px;font-weight:650;color:var(--fg);
margin-right:auto;padding:6px 8px;border-radius:8px}
.brand:hover{text-decoration:none;background:var(--panel)}
.brand svg.i{color:var(--accent);width:22px;height:22px}
.nav-btn{appearance:none;border:0;background:none;cursor:pointer;display:inline-flex;
align-items:center;gap:6px;padding:7px 10px;border-radius:8px;color:var(--muted);font-size:14px;
font-weight:500;transition:background-color .15s,color .15s}
.nav-btn:hover{background:var(--panel);color:var(--fg);text-decoration:none}

main{width:100%;max-width:760px;margin:0 auto;padding:0 20px;flex:1}
.welcome{text-align:center;padding:14vh 0 28px}
.welcome .mark{display:inline-grid;place-items:center;width:52px;height:52px;border-radius:16px;
background:var(--accent-soft);color:var(--accent);margin-bottom:18px}
.welcome .mark svg.i{width:28px;height:28px}
h1{font-size:clamp(26px,4vw,34px);line-height:1.15;letter-spacing:-.02em;font-weight:650;
margin:0 0 10px}
.welcome p{margin:0 auto;max-width:50ch;color:var(--muted)}
body.chatting main{flex:1}
body.chatting .welcome,body.chatting .starters{display:none}
body:not(.chatting) main{flex:0}
body:not(.chatting) .dock{position:static}

.thread{display:flex;flex-direction:column;gap:22px;padding:20px 0 12px}
.msg{display:flex;gap:12px}
.msg.user{justify-content:flex-end}
.msg.user .bubble{max-width:85%;background:var(--user);border-radius:20px;padding:10px 16px;
overflow-wrap:anywhere}
.msg.user .bubble.wide{width:85%}
.msg.bot .bubble{flex:1;min-width:0;padding-top:3px}
.avatar{flex:none;width:30px;height:30px;border-radius:50%;border:1px solid var(--line);
display:grid;place-items:center;color:var(--accent)}
.bubble p{margin:0}
.url-card{display:flex;align-items:center;gap:8px}
.url-card svg.i{color:var(--accent)}

.doc-head{display:flex;align-items:center;gap:10px}
.doc-head>svg.i{color:var(--accent);width:22px;height:22px}
.doc-info{flex:1;min-width:0}
.doc-name{display:block;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.doc-meta{font-size:12.5px;color:var(--muted)}
.link{appearance:none;border:0;background:none;color:var(--accent);font-weight:600;cursor:pointer;
font-size:13px;padding:4px 8px;border-radius:6px;white-space:nowrap}
.link:hover{background:var(--accent-soft)}
.doc-body{position:relative;margin-top:10px;max-height:340px;overflow:auto;background:var(--bg);
border:1px solid var(--line);border-radius:12px}
.code{font:12.5px/1.65 var(--mono);padding:8px 0}
.row{display:grid;grid-template-columns:46px minmax(0,1fr);transition:background-color .4s}
.no{text-align:right;padding-right:10px;color:var(--faint);user-select:none;
border-right:2px solid var(--line)}
.tx{white-space:pre-wrap;overflow-wrap:anywhere;padding:0 14px 0 12px}
.row.m-info .no{color:var(--info);border-right-color:var(--info)}
.row.m-warn .no{color:var(--warn);border-right-color:var(--warn)}
.row.m-error .no{color:var(--error);border-right-color:var(--error)}
.row.hl{background:var(--hl)}

.lead{font-size:15.5px;line-height:1.6;margin:0 0 10px!important}
.score{display:inline-block;font-weight:700;font-variant-numeric:tabular-nums;padding:1px 10px;
border-radius:999px;margin-right:6px;font-size:14px}
.score.good{color:var(--ok);background:var(--ok-soft)}
.score.mid{color:var(--warn);background:var(--warn-soft)}
.score.bad{color:var(--error);background:var(--error-soft)}
.compare{margin:-2px 0 10px!important;font-size:13.5px;color:var(--muted)}
.compare b{font-weight:600}
.compare .up{color:var(--ok)}
.compare .down{color:var(--error)}
.meter{height:4px;border-radius:2px;background:var(--line);overflow:hidden;margin:0 0 8px}
.meter i{display:block;height:100%;transform-origin:left;transform:scaleX(0);
transition:transform .9s var(--ease)}
.meter i.good{background:var(--ok)}
.meter i.mid{background:var(--warn)}
.meter i.bad{background:var(--error)}
.page{font-size:12.5px;color:var(--muted);margin:0 0 4px!important;overflow-wrap:anywhere}
details.sec{margin:14px 0 0}
details.sec summary{cursor:pointer;list-style:none;display:inline-flex;align-items:center;gap:6px;
font-weight:600;font-size:14px;padding:2px 4px 2px 0;border-radius:6px}
details.sec summary::-webkit-details-marker{display:none}
details.sec summary::before{content:"";width:6px;height:6px;border-right:2px solid var(--muted);
border-bottom:2px solid var(--muted);transform:rotate(-45deg);transition:transform .2s;
margin:0 4px 0 2px}
details.sec[open] summary::before{transform:rotate(45deg)}
details.sec summary span{color:var(--faint);font-weight:500}
.items{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px}
.item{display:grid;grid-template-columns:8px minmax(0,1fr) auto;gap:12px;align-items:start;
padding:10px 12px 10px 14px;border:1px solid var(--line);border-radius:14px;
transition:border-color .15s}
.item:hover{border-color:var(--faint)}
.item.error{--sev:var(--error)}
.item.warn{--sev:var(--warn)}
.item.info{--sev:var(--info)}
.dot{width:8px;height:8px;border-radius:50%;margin-top:8px;background:var(--sev)}
.m{font-weight:500;overflow-wrap:anywhere}
.f{margin-top:2px!important;color:var(--muted);font-size:13.5px;overflow-wrap:anywhere}
.line{appearance:none;border:1px solid var(--line);background:var(--bg);border-radius:999px;
font:12px var(--mono);padding:2px 9px;color:var(--faint);white-space:nowrap;margin-top:2px}
button.line{cursor:pointer;color:var(--accent);transition:border-color .15s,background-color .15s}
button.line:hover{border-color:var(--accent);background:var(--accent-soft)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 0}
.chip{appearance:none;display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);
background:var(--bg);border-radius:999px;padding:6px 13px;font-size:13.5px;font-weight:500;
cursor:pointer;transition:background-color .15s,border-color .15s,transform .12s}
.chip:hover{background:var(--panel);border-color:var(--faint)}
.chip svg.i{width:16px;height:16px;color:var(--muted)}
.chip:active,.send:active,.starter:active{transform:scale(.97)}
.clean{color:var(--ok);font-weight:600}
.err{color:var(--error)}
.areas{margin:8px 0 0;padding-left:20px}
.areas li{margin:4px 0}
.typing{display:flex;gap:5px;padding:10px 0}
.typing i{width:7px;height:7px;border-radius:50%;background:var(--faint);
animation:blink 1.2s infinite ease-in-out}
.typing i:nth-child(2){animation-delay:.15s}
.typing i:nth-child(3){animation-delay:.3s}

.dock{position:sticky;bottom:0;background:var(--bg);padding:8px 20px 14px}
.composer{max-width:760px;margin:0 auto;border:1px solid var(--line);border-radius:26px;
background:var(--panel);padding:12px 12px 8px 18px;box-shadow:var(--shadow);
transition:border-color .15s}
.composer:focus-within{border-color:var(--faint)}
#input{display:block;width:100%;border:0;outline:0;resize:none;background:transparent;
color:var(--fg);font:15px/1.55 var(--font);min-height:26px;max-height:40vh;padding:0}
#input::placeholder{color:var(--faint)}
.c-row{display:flex;align-items:center;gap:6px;margin-top:8px}
.tool{appearance:none;border:1px solid var(--line);background:var(--bg);cursor:pointer;
display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:4px 11px;
font-size:13px;color:var(--muted);transition:background-color .15s,color .15s}
.tool:hover{color:var(--fg);border-color:var(--faint)}
.tool svg.i{width:15px;height:15px}
select{font:inherit;font-size:13px;color:var(--muted);background:var(--bg);
border:1px solid var(--line);border-radius:999px;padding:4px 8px;cursor:pointer}
.spacer{flex:1}
.kbd{font-size:12px;color:var(--faint);white-space:nowrap}
.send{appearance:none;border:0;cursor:pointer;width:36px;height:36px;border-radius:50%;
display:grid;place-items:center;background:var(--fg);color:var(--bg);
transition:opacity .2s,transform .12s}
.send:disabled{opacity:.25;cursor:default}
.send svg.i{width:20px;height:20px;stroke-width:2.4}
.fine{text-align:center;font-size:12px;color:var(--faint);margin:8px 0 0}
#hint{color:var(--error)}
.starters{max-width:760px;margin:14px auto 0;display:grid;
grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.starter{appearance:none;text-align:left;cursor:pointer;background:var(--bg);
border:1px solid var(--line);border-radius:16px;padding:12px 14px;display:flex;gap:10px;
align-items:flex-start;transition:background-color .15s,border-color .15s,transform .12s}
.starter:hover{background:var(--panel);border-color:var(--faint)}
.starter svg.i{color:var(--accent);margin-top:2px}
.starter b{display:block;font-size:14px;font-weight:600}
.starter small{display:block;font-size:13px;color:var(--muted)}

.rise{animation:rise .4s var(--ease) both}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes blink{0%,80%,100%{opacity:.25}40%{opacity:1}}
@media (max-width:640px){
main{padding:0 14px}.dock{padding:6px 10px 10px}.welcome{padding-top:7vh}
.starters{grid-template-columns:1fr}.kbd,.nav-btn span{display:none}
.msg.user .bubble,.msg.user .bubble.wide{max-width:100%;width:auto}
.msg.bot .avatar{display:none}.item{grid-template-columns:8px minmax(0,1fr)}
.item .line{grid-column:2;justify-self:start}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{
animation-duration:.01ms!important;animation-iteration-count:1!important;
transition-duration:.01ms!important}}
"""

SCRIPT = r"""
const $ = (id) => document.getElementById(id);
const SEV_ORDER = {error: 0, warn: 1, info: 2};
const SEV_LABEL = {error: "Error", warn: "Warning", info: "Tip"};
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const thread = $("thread");
const input = $("input");
let inflight = null;
let previous = null;  // the last draft result, to say what changed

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

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function grade(score) {
  return score >= 90 ? "good" : score >= 70 ? "mid" : "bad";
}

function reveal(node, block = "end") {
  node.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block});
}

function addMessage(who, ...children) {
  document.body.classList.add("chatting");
  const msg = el("div", `msg ${who} rise`);
  if (who === "bot") {
    const avatar = el("span", "avatar");
    avatar.setAttribute("aria-hidden", "true");
    avatar.append(icon("shield"));
    msg.append(avatar);
  }
  const bubble = el("div", "bubble");
  bubble.append(...children);
  msg.append(bubble);
  thread.append(msg);
  reveal(msg);
  return {msg, bubble};
}

function guessTitle(text, lines) {
  const fm = text.match(/^title:\s*["']?(.+?)["']?\s*$/m);
  if (fm) return fm[1];
  const heading = lines.find((l) => /^#\s+/.test(l));
  if (heading) return heading.replace(/^#\s+/, "");
  const tag = text.match(/<title>([^<]+)</i);
  if (tag) return tag[1].trim();
  return (lines.find((l) => l.trim()) || "Draft").trim().slice(0, 80);
}

function draftCard(text) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const words = (text.match(/\S+/g) || []).length;
  const head = el("div", "doc-head");
  const info = el("div", "doc-info");
  info.append(el("span", "doc-name", guessTitle(text, lines)),
              el("span", "doc-meta", `${plural(lines.length, "line")} · ${words} words`));
  const toggle = el("button", "link", "Show draft");
  toggle.type = "button";
  head.append(icon("file"), info, toggle);
  const body = el("div", "doc-body");
  body.hidden = true;
  const code = el("div", "code");
  lines.forEach((line, i) => {
    const row = el("div", "row");
    row.append(el("span", "no", String(i + 1)), el("span", "tx", line || " "));
    code.append(row);
  });
  body.append(code);
  toggle.addEventListener("click", () => {
    body.hidden = !body.hidden;
    toggle.textContent = body.hidden ? "Show draft" : "Hide draft";
  });
  const card = el("div", "doc");
  card.append(head, body);
  return {card, body, code, toggle, text};
}

function goToLine(doc, n) {
  const row = doc.code.children[n - 1];
  if (!row) return;
  doc.body.hidden = false;
  doc.toggle.textContent = "Hide draft";
  for (const r of doc.code.querySelectorAll(".row.hl")) r.classList.remove("hl");
  row.classList.add("hl");
  doc.body.scrollTop = Math.max(0, row.offsetTop - doc.body.clientHeight / 3);
  reveal(doc.card, "center");
}

function copyChip(iconName, label, text) {
  const chip = el("button", "chip");
  chip.type = "button";
  const span = el("span", "", label);
  chip.append(icon(iconName), span);
  chip.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text());
    span.textContent = "Copied";
    setTimeout(() => { span.textContent = label; }, 1500);
  });
  return chip;
}

function section(title, items, doc, open) {
  if (!items.length) return null;
  const details = el("details", "sec");
  details.open = open;
  const summary = el("summary", "", title + " ");
  summary.append(el("span", "", String(items.length)));
  const list = el("ul", "items");
  for (const f of items) {
    const item = el("li", "item " + f.severity);
    item.title = f.check;
    const dot = el("span", "dot");
    dot.setAttribute("aria-label", SEV_LABEL[f.severity]);
    const body = el("div");
    body.append(el("p", "m", f.message));
    if (f.fix) body.append(el("p", "f", f.fix));
    item.append(dot, body);
    if (f.line && doc) {
      const jump = el("button", "line", `Line ${f.line}`);
      jump.type = "button";
      jump.title = "Show this line in your draft";
      jump.addEventListener("click", () => goToLine(doc, f.line));
      item.append(jump);
    } else if (f.line) {
      item.append(el("span", "line", `HTML line ${f.line}`));
    }
    list.append(item);
  }
  details.append(summary, list);
  return details;
}

function leadText(result, errors, warns) {
  if (!result.findings.length) return "Ready to publish. Nothing to fix.";
  if (result.passed) {
    return "Ready to publish. No errors" +
      (warns ? `, but ${plural(warns, "warning")} ${warns === 1 ? "is" : "are"} worth a look.`
             : ".");
  }
  const verb = errors === 1 ? "blocks" : "block";
  return `Not ready to publish. ${plural(errors, "error")} ${verb} it` +
    (warns ? `, and ${plural(warns, "warning")} ${warns === 1 ? "is" : "are"} worth a look.`
           : ".");
}

function reply(slot, result, doc, kind, before) {
  const b = slot.bubble;
  b.replaceChildren();
  const by = {error: [], warn: [], info: []};
  for (const f of [...result.findings].sort((x, y) => (x.line || 1e9) - (y.line || 1e9))) {
    by[f.severity].push(f);
  }
  const lead = el("p", "lead");
  lead.append(el("span", "score " + grade(result.score), `${result.score}/100`),
              document.createTextNode(leadText(result, by.error.length, by.warn.length)));
  b.append(lead);

  if (before) {
    const diff = result.score - before.score;
    const fixed = before.errors - result.errors;
    const compare = el("p", "compare");
    if (diff) {
      compare.append(el("b", diff > 0 ? "up" : "down",
                        `${diff > 0 ? "Up" : "Down"} ${Math.abs(diff)} points`),
                     document.createTextNode(" since your last version."));
    } else {
      compare.append(document.createTextNode("Same score as your last version."));
    }
    if (fixed > 0) compare.append(document.createTextNode(` ${plural(fixed, "error")} fixed.`));
    b.append(compare);
  }

  const meter = el("div", "meter");
  meter.setAttribute("aria-hidden", "true");
  const fill = el("i", grade(result.score));
  meter.append(fill);
  b.append(meter);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    fill.style.transform = `scaleX(${result.score / 100})`;
  }));
  const page = [`${result.word_count} words`];
  if (result.title) page.unshift(`"${result.title}"`);
  b.append(el("p", "page", page.join(" · ")));

  if (!result.findings.length) b.append(el("p", "clean", "All clear."));
  for (const node of [section("Fix before publishing", by.error, doc, true),
                      section("Worth a look", by.warn, doc, true),
                      section("Tips", by.info, doc, false)]) {
    if (node) b.append(node);
  }

  if (doc) {  // mark the lines that have findings in the draft view
    for (const f of result.findings) {
      const row = f.line && doc.code.children[f.line - 1];
      if (!row) continue;
      const worst = ["error", "warn", "info"].find((s) =>
        s === f.severity || row.classList.contains("m-" + s));
      row.classList.remove("m-error", "m-warn", "m-info");
      row.classList.add("m-" + worst);
    }
  }

  const chips = el("div", "chips");
  chips.append(copyChip("copy", "Copy as Markdown", () => asMarkdown(result)));
  if (kind === "draft") {
    const edit = el("button", "chip");
    edit.type = "button";
    edit.append(icon("edit"), el("span", "", "Edit and re-check"));
    edit.addEventListener("click", () => {
      input.value = doc.text;
      autosize();
      input.focus();
      input.setSelectionRange(0, 0);
      input.scrollTop = 0;
    });
    chips.append(edit);
  } else {
    chips.append(copyChip("link", "Copy share link", () => {
      const link = new URL(location.href);
      link.search = new URLSearchParams({url: result.source}).toString();
      return link.toString();
    }));
  }
  b.append(chips);
  reveal(slot.msg, "start");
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

function typing() {
  const dots = el("div", "typing");
  dots.setAttribute("aria-label", "Checking");
  dots.append(el("i"), el("i"), el("i"));
  return addMessage("bot", dots);
}

function hint(text) {
  $("hint").textContent = text;
  $("fine").hidden = Boolean(text);
}

function isUrl(text) {
  return /^https?:\/\/\S+$/i.test(text.trim());
}

async function send(raw) {
  const value = raw ?? input.value;
  const text = value.trim();
  if (!text) { hint("Paste a draft or a URL first."); input.focus(); return; }
  if (inflight) return;
  hint("");
  const kind = isUrl(text) ? "url" : "draft";
  let doc = null;
  if (kind === "url") {
    const card = el("div", "url-card");
    card.append(icon("globe"), el("span", "", text));
    addMessage("user", card);
  } else {
    doc = draftCard(value);
    addMessage("user", doc.card).bubble.classList.add("wide");
  }
  if (raw === undefined) { input.value = ""; autosize(); }
  const slot = typing();
  const payload = kind === "url" ? {url: text} : {content: value};
  if (kind === "draft" && $("format").value) payload.format = $("format").value;
  inflight = new AbortController();
  $("send").disabled = true;
  try {
    const res = await fetch("api/try", {method: "POST", signal: inflight.signal,
      headers: {"content-type": "application/json"}, body: JSON.stringify(payload)});
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "The check failed (HTTP " + res.status + ").");
    reply(slot, data, doc, kind, kind === "draft" ? previous : null);
    if (kind === "draft") previous = data;
  } catch (err) {
    slot.bubble.replaceChildren(el("p", "err", err.message));
  } finally {
    inflight = null;
    syncSend();
  }
}

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, innerHeight * 0.4) + "px";
  syncSend();
}

function syncSend() {
  $("send").disabled = Boolean(inflight) || !input.value.trim();
}

input.addEventListener("input", () => { autosize(); if (input.value.trim()) hint(""); });
input.addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  if (e.ctrlKey || e.metaKey || (!e.shiftKey && isUrl(input.value) &&
                                 !input.value.trim().includes("\n"))) {
    e.preventDefault();
    send();
  }
});
$("send").addEventListener("click", () => send());
$("example").addEventListener("click", () => send($("example-text").content.textContent));
$("new").addEventListener("click", () => {
  thread.replaceChildren();
  previous = null;
  document.body.classList.remove("chatting");
  history.replaceState(null, "", location.pathname);
  input.focus();
});
for (const starter of document.querySelectorAll("[data-start]")) {
  starter.addEventListener("click", () => {
    const what = starter.dataset.start;
    if (what === "example") send($("example-text").content.textContent);
    else if (what === "rules") explainRules();
    else send(what);
  });
}

function explainRules() {
  addMessage("user", el("p", "", "What does it check?"));
  const intro = el("p", "", "About 30 rules in six areas. Errors block publishing; " +
                            "warnings and tips are worth a look.");
  const list = el("ul", "areas");
  for (const [name, what] of [
    ["Search basics", "title and description length, one H1, heading order, slug"],
    ["Structured data", "valid schema.org JSON-LD for articles and FAQs"],
    ["AI search", "an answer-first opening, question headings, sourced statistics"],
    ["Links", "empty, vague or http links, and pages with no internal links"],
    ["Accessibility", "images without alt text"],
    ["Content", "thin pages and leftover TODOs"],
  ]) {
    const li = el("li");
    li.append(el("b", "", name + ": "), document.createTextNode(what));
    list.append(li);
  }
  addMessage("bot", intro, list);
}

autosize();
const shared = new URLSearchParams(location.search).get("url");
if (shared) send(shared);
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
    "shield": '<path d="M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6z"/>'
              '<path d="m9 12 2 2 4-4"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
            '<path d="M14 3v5h5M9 13h6M9 17h4"/>',
    "globe": '<circle cx="12" cy="12" r="9"/>'
             '<path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/>'
            '<path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13 7 4 4"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
            '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "chart": '<path d="M4 20V11M10 20V5M16 20v-6M21 20H3"/>',
    "code": '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18'
             'M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    "help": '<circle cx="12" cy="12" r="9"/>'
            '<path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01"/>',
}


def _icon(name: str, attr: str = "") -> str:
    return f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"{attr}>{_ICONS[name]}</svg>'


_TEMPLATE_ICONS = "".join(_icon(n, f' data-i="{n}"')
                          for n in ("shield", "file", "globe", "copy", "edit", "link"))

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
<header class="top"><div class="top-in">
<a class="brand" href="./">{_icon("shield")}geo-gate</a>
<button class="nav-btn" id="new" type="button">{_icon("plus")}<span>New check</span></button>
<a class="nav-btn" href="report">{_icon("chart")}<span>Weekly report</span></a>
<a class="nav-btn" href="https://github.com/laavanjan/geo-gate">{_icon("code")}<span>GitHub</span></a>
</div></header>

<main>
<section class="welcome">
<div class="mark">{_icon("shield")}</div>
<h1>Is this draft ready to publish?</h1>
<p>Paste a blog post, press release or page URL. You get a score and a plain fix for every
SEO, structured data, accessibility and AI-search issue.</p>
</section>
<div class="thread" id="thread" role="log" aria-live="polite" aria-label="Checks"></div>
</main>

<div class="dock">
<div class="composer">
<textarea id="input" rows="1" spellcheck="false" aria-label="Draft or URL to check"
 placeholder="Paste a draft (Markdown or HTML) or a page URL"></textarea>
<div class="c-row">
<button class="tool" id="example" type="button">{_icon("spark")}Example</button>
<select id="format" aria-label="Format"><option value="">Auto format</option>
<option value="markdown">Markdown</option><option value="html">HTML</option></select>
<span class="spacer"></span>
<span class="kbd">Ctrl + Enter</span>
<button class="send" id="send" type="button" aria-label="Check" disabled>{_icon("up")}</button>
</div>
</div>
<p class="fine"><span id="fine">Rule checks only, no AI model. Nothing you paste is
stored.</span><span id="hint" role="alert"></span></p>
<div class="starters">
<button class="starter" type="button" data-start="example">{_icon("spark")}<span>
<b>Try a draft with problems</b><small>See what it catches</small></span></button>
<button class="starter" type="button" data-start="https://h2o.ai/">{_icon("globe")}<span>
<b>Check h2o.ai</b><small>A live page, fetched now</small></span></button>
<button class="starter" type="button" data-start="https://www.python.org/">{_icon("globe")}<span>
<b>Check python.org</b><small>Another live page</small></span></button>
<button class="starter" type="button" data-start="rules">{_icon("help")}<span>
<b>What does it check?</b><small>The six areas, in brief</small></span></button>
</div>
</div>

<template id="example-text">{_escape(EXAMPLE_DRAFT)}</template>
<template id="icons">{_TEMPLATE_ICONS}</template>
<script>{SCRIPT}</script>
</body>
</html>
"""
