"""Step 4: surgical, diff-based draft generation. Never rewrites the whole article."""

from __future__ import annotations

import datetime as dt
import difflib
import re

from .gaps import heading_tree
from .llm import LLM, parse_json
from .models import DecayFinding, Edit, GapReport, Page

SYSTEM = (
    "You are an SEO editor making minimal, factual updates to an existing article. "
    "Never rewrite the article. Propose only surgical edits. Do not invent statistics, "
    "quotes or sources: if you cannot support a number from the material given, leave it out."
)

PROMPT = """Page URL: {url}
Why it is decaying: {reason}
Declining queries: {queries}

Current page outline:
{outline}

Competitor outlines (current top results):
{competitors}

Gaps found:
- Missing subtopics: {missing}
- Possibly outdated: {outdated}
- Format mismatches: {formats}

Return ONLY a JSON array of edits. Each edit is one of:
{{"kind":"insert_after","anchor":"<exact heading text or empty>","new_text":"<markdown section>","note":"why"}}
{{"kind":"replace","anchor":"<exact old text>","new_text":"<replacement>","note":"why"}}
{{"kind":"title","anchor":"","new_text":"<new title, under 60 chars>","note":"why"}}
{{"kind":"meta_description","anchor":"","new_text":"<new description, 120-155 chars>","note":"why"}}
Use title/meta_description only when the problem is snippet fatigue. At most 6 edits."""


def propose_edits(
    finding: DecayFinding,
    page: Page,
    competitors: list[Page],
    gaps: GapReport,
    llm: LLM | None = None,
) -> list[Edit]:
    if llm is None:
        return skeleton_edits(page, gaps)
    prompt = PROMPT.format(
        url=finding.url,
        reason=finding.reason,
        queries=", ".join(q.query for q in finding.queries) or "n/a",
        outline=heading_tree(page.headings),
        competitors="\n\n".join(f"{c.url}\n{heading_tree(c.headings)}" for c in competitors),
        missing="; ".join(gaps.missing_subtopics) or "none",
        outdated="; ".join(f"{o.text} ({o.reason})" for o in gaps.outdated_facts) or "none",
        formats="; ".join(gaps.format_mismatches) or "none",
    )
    data = parse_json(llm.complete(SYSTEM, prompt, max_tokens=3000))
    return [
        Edit(item["kind"], item.get("anchor", ""), item["new_text"], item.get("note", ""))
        for item in (data if isinstance(data, list) else [])
        if isinstance(item, dict) and item.get("kind") and item.get("new_text")
    ]


def skeleton_edits(page: Page, gaps: GapReport) -> list[Edit]:
    """No-LLM fallback: stub sections for missing subtopics, clearly marked for a human to write."""
    return [
        Edit(
            "insert_after",
            "",
            f"## {topic}\n\n<!-- TODO(content-loop): write this section -->",
            "missing subtopic",
        )
        for topic in gaps.missing_subtopics
    ]


# --------------------------------------------------------------------------- applying edits


def _split_front_matter(md: str) -> tuple[str, str]:
    m = re.match(r"\A---\n.*?\n---\n", md, re.S)
    return (md[: m.end()], md[m.end() :]) if m else ("", md)


def _set_front_matter(fm: str, key: str, value: str) -> str:
    line = f'{key}: "{value.replace(chr(34), chr(39))}"'
    if not fm:
        return f"---\n{line}\n---\n"
    if re.search(rf"^{key}:.*$", fm, re.M):
        return re.sub(rf"^{key}:.*$", lambda _: line, fm, count=1, flags=re.M)
    return fm[: -len("---\n")] + line + "\n---\n"


def _find_heading(lines: list[str], text: str) -> int | None:
    for i, line in enumerate(lines):
        if (m := re.match(r"(#{1,6})\s+(.*\S)", line)) and m[2] == text:
            return i
    return None


def _section_end(lines: list[str], start: int, level: int) -> int:
    """Index just past the section whose heading is at ``start`` (stops at same or higher level)."""
    in_code = False
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("```"):
            in_code = not in_code
        elif not in_code and (m := re.match(r"(#{1,6})\s", lines[i])) and len(m[1]) <= level:
            return i
    return len(lines)


def apply_edits(md: str, edits: list[Edit]) -> tuple[str, list[tuple[Edit, str]]]:
    """Apply edits that match the document; return the new text and the edits that were skipped."""
    fm, body = _split_front_matter(md)
    skipped: list[tuple[Edit, str]] = []
    for e in edits:
        if e.kind == "replace":
            if body.count(e.anchor) != 1 or not e.anchor:
                skipped.append((e, "old text not found exactly once"))
            else:
                body = body.replace(e.anchor, e.new_text)
        elif e.kind == "insert_after":
            lines = body.split("\n")
            idx = _find_heading(lines, e.anchor)
            if e.anchor and idx is None:
                skipped.append((e, f"heading not found: {e.anchor!r}"))
                continue
            end = (
                len(lines) if idx is None else _section_end(lines, idx, len(lines[idx].split()[0]))
            )
            while end > 0 and not lines[end - 1].strip():
                end -= 1
            lines[end:end] = ["", *e.new_text.strip("\n").split("\n")]
            body = "\n".join(lines)
            if not body.endswith("\n"):
                body += "\n"
        elif e.kind == "title":
            if re.search(r"^# .*$", body, re.M):
                new_h1 = f"# {e.new_text}".replace("\\", "\\\\")
                body = re.sub(r"^# .*$", new_h1, body, count=1, flags=re.M)
            else:
                fm = _set_front_matter(fm, "title", e.new_text)
        elif e.kind == "meta_description":
            fm = _set_front_matter(fm, "description", e.new_text)
        else:
            skipped.append((e, f"unknown edit kind {e.kind!r}"))
    return fm + body, skipped


def unified_diff(old: str, new: str, path: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    )


def review_markdown(
    finding: DecayFinding,
    gaps: GapReport,
    edits: list[Edit],
    diff: str,
    today: dt.date | None = None,
) -> str:
    """PR-description style summary for the human reviewer."""
    lines = [
        f"# Content refresh: {finding.url}",
        "",
        f"**Why:** {finding.kind.replace('_', ' ')}: {finding.reason}",
        "",
        "**Declining queries**",
        *(
            f"- `{q.query}`: clicks {q.previous.clicks:.0f} -> {q.current.clicks:.0f}, "
            f"position {q.previous.position:.1f} -> {q.current.position:.1f}"
            for q in finding.queries
        ),
        "",
        "**Gaps**",
        *(f"- Missing: {s}" for s in gaps.missing_subtopics),
        *(f"- Outdated: {o.text} ({o.reason})" for o in gaps.outdated_facts),
        *(f"- Format: {f}" for f in gaps.format_mismatches),
        "",
        "**Proposed edits**",
        *(f"- `{e.kind}` {e.anchor[:60]!r}: {e.note}" for e in edits),
        "",
        "After merging: publish, then request re-indexing in Search Console.",
        "",
        "```diff",
        diff.rstrip(),
        "```",
    ]
    return "\n".join(lines) + "\n"
