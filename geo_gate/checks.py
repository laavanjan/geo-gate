"""Rule-based pre-publish checks: SEO basics, structured data and GEO readiness.

Each check returns ``Finding`` objects whose ids are registered in ``rules.py``. Any
finding with severity "error" fails the gate; warnings lower the score but do not
block publishing. ``Settings`` (see ``config.py``) can turn rules off, change their
severity and move their limits; a draft can opt out of rules with a
``<!-- geo-gate-ignore: rule.id -->`` comment.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse

from .config import DEFAULT, Settings
from .content import _FRONT_MATTER, Document
from .rules import ERROR, INFO, WARN

__all__ = ["ERROR", "INFO", "WARN", "Finding", "Report", "apply_settings", "run_checks"]

_PENALTY = {ERROR: 15, WARN: 5, INFO: 0}

ARTICLE_TYPES = {"Article", "BlogPosting", "NewsArticle", "TechArticle", "PressRelease"}
PLACEHOLDERS = re.compile(
    r"\b(TODO|TBD|FIXME|XXX|lorem ipsum|insert (?:link|quote|stat)|\[link\]|\[citation needed\])",
    re.IGNORECASE,
)
VAGUE_ANCHORS = {"click here", "here", "read more", "this", "link", "this link", "learn more"}


@dataclass
class Finding:
    check: str
    severity: str
    message: str
    fix: str = ""
    line: int | None = None  # 1-based line in the source the finding points at, if known

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    word_count: int = 0
    title: str = ""
    suppressed: int = 0  # findings turned off by settings or ignore comments
    ignored: set[str] = field(default_factory=set)  # rule ids the draft's comments turn off

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARN]

    @property
    def passed(self) -> bool:
        return not self.errors

    @property
    def score(self) -> int:
        return max(0, 100 - sum(_PENALTY[f.severity] for f in self.findings))

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "passed": self.passed,
            "score": self.score,
            "word_count": self.word_count,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "suppressed": self.suppressed,
            "findings": [f.to_dict() for f in self.findings],
        }


CheckFn = Callable[[Document, Settings], list[Finding]]
_CHECKS: list[CheckFn] = []


def check(fn: CheckFn) -> CheckFn:
    _CHECKS.append(fn)
    return fn


# --------------------------------------------------------------------------- Locating lines

_FLAGS = re.IGNORECASE | re.MULTILINE
# What may sit between two words of plain text in the source: spaces, punctuation,
# Markdown emphasis, a link target "](...)" or an HTML tag.
_GAP = r"(?:\]\([^)\s]*\)|<[^>]*>|[\W_])+"


def _line_at(doc: Document, index: int) -> int:
    return doc.source.count("\n", 0, index) + 1


def _search(
    doc: Document, pattern: str, start: int = 0, end: int | None = None
) -> re.Match[str] | None:
    if not doc.source:
        return None
    return re.compile(pattern, _FLAGS).search(
        doc.source, start, len(doc.source) if end is None else end
    )


def _line(doc: Document, pattern: str, start: int = 0, end: int | None = None) -> int | None:
    match = _search(doc, pattern, start, end)
    return _line_at(doc, match.start()) if match else None


def _body_start(doc: Document) -> int:
    if doc.source_format != "markdown":
        return 0
    match = _FRONT_MATTER.match(doc.source)
    return match.end() if match else 0


def _front_matter_line(doc: Document, *keys: str) -> int | None:
    end = _body_start(doc)
    if not end:
        return None
    return _line(doc, rf"^(?:{'|'.join(map(re.escape, keys))})\s*:", 0, end)


def _text_pattern(text: str, words: int) -> str | None:
    found = re.findall(r"[^\W_]+", text)[:words]
    return _GAP.join(re.escape(w) for w in found) if found else None


def _text_match(doc: Document, text: str, start: int = 0) -> re.Match[str] | None:
    for words in (6, 3):
        pattern = _text_pattern(text, words)
        match = _search(doc, pattern, start) if pattern else None
        if match:
            return match
    return None


def line_of_text(doc: Document, text: str) -> int | None:
    """The line where a passage of plain text (markup already stripped) starts."""
    match = _text_match(doc, text, _body_start(doc))
    return _line_at(doc, match.start()) if match else None


# --------------------------------------------------------------------------- SEO basics


@check
def title_check(doc: Document, cfg: Settings) -> list[Finding]:
    if not doc.title:
        return [
            Finding(
                "seo.title",
                ERROR,
                "The page has no title.",
                "Add `title:` to the front matter or a <title> tag.",
            )
        ]
    n = len(doc.title)
    low, high = cfg.title_length
    if n < low or n > high:
        line = (
            _front_matter_line(doc, "title")
            or _line(doc, r"<title\b")
            or _line(doc, r"^#[ \t]", _body_start(doc))
        )
        return [
            Finding(
                "seo.title_length",
                WARN,
                f"Title is {n} characters; search results show about {low}-{high}.",
                f"Rewrite the title to {low}-{high} characters with the main topic first.",
                line,
            )
        ]
    return []


@check
def description_check(doc: Document, cfg: Settings) -> list[Finding]:
    if not doc.description:
        return [
            Finding(
                "seo.description",
                ERROR,
                "The page has no meta description.",
                f"Add `description:` ({cfg.description_length[0]}-{cfg.description_length[1]} "
                "characters) that answers the reader's question.",
            )
        ]
    n = len(doc.description)
    low, high = cfg.description_length
    if n < low or n > high:
        line = _front_matter_line(doc, "description", "meta_description") or _line(
            doc, r"<meta\b[^>]*\bdescription\b"
        )
        return [
            Finding(
                "seo.description_length",
                WARN,
                f"Meta description is {n} characters; aim for {low}-{high}.",
                f"Shorten or expand the description to {low}-{high} characters.",
                line,
            )
        ]
    return []


@check
def h1_check(doc: Document, cfg: Settings) -> list[Finding]:
    if doc.h1_count == 0:
        return [
            Finding(
                "seo.h1",
                ERROR,
                "The page has no H1 heading.",
                "Give the page exactly one H1 (in Markdown, the front-matter title).",
            )
        ]
    if doc.h1_count > 1:
        fm_title = doc.source_format == "markdown" and doc.front_matter.get("title")
        fix = (
            "Remove the `# ` heading from the body; the front-matter title is already the H1."
            if fm_title
            else "Keep one H1 and turn the others into H2s."
        )
        # Point at the extra H1: the first body H1 next to a front-matter title, else the 2nd.
        pattern = r"^#[ \t]" if doc.source_format == "markdown" else r"<h1\b"
        first = _search(doc, pattern, _body_start(doc))
        extra = first if fm_title or not first else _search(doc, pattern, first.end())
        line = _line_at(doc, extra.start()) if extra else None
        return [Finding("seo.h1", ERROR, f"The page has {doc.h1_count} H1 headings.", fix, line)]
    return []


@check
def heading_order_check(doc: Document, cfg: Settings) -> list[Finding]:
    findings = []
    previous = 1
    for level, text in doc.headings:
        if level > previous + 1:
            prefix = (
                rf"^#{{{level}}}[ \t]+"
                if doc.source_format == "markdown"
                else rf"<h{level}\b[^>]*>(?:\s|<[^>]*>)*"
            )
            words = _text_pattern(text, 6)
            findings.append(
                Finding(
                    "seo.heading_order",
                    WARN,
                    f"Heading '{text}' jumps from H{previous} to H{level}.",
                    f"Make it an H{previous + 1} so the outline has no gaps.",
                    _line(doc, prefix + (words or ""), _body_start(doc)),
                )
            )
        previous = level
    return findings


@check
def length_check(doc: Document, cfg: Settings) -> list[Finding]:
    if doc.word_count < cfg.min_words:
        return [
            Finding(
                "content.length",
                WARN,
                f"Only {doc.word_count} words; thin pages rarely rank or get cited.",
                f"Expand to at least {cfg.min_words} words, or merge into a related page.",
            )
        ]
    return []


@check
def placeholder_check(doc: Document, cfg: Settings) -> list[Finding]:
    hits = sorted({m.group(0) for m in PLACEHOLDERS.finditer(doc.text)}, key=str.lower)
    if not hits:
        return []
    body = _body_start(doc)
    lines = {
        hit: sorted(
            {
                _line_at(doc, m.start())
                for m in re.compile(rf"(?<!\w){re.escape(hit)}(?!\w)", re.IGNORECASE).finditer(
                    doc.source, body
                )
            }
        )
        for hit in hits
    }

    def where(hit: str) -> str:
        found = lines[hit]
        if not found:
            return hit
        label = "line" if len(found) == 1 else "lines"
        return f"{hit} ({label} {', '.join(map(str, found[:8]))})"

    known = [n for found in lines.values() for n in found]
    return [
        Finding(
            "content.placeholder",
            ERROR,
            f"Draft placeholders left in the text: {', '.join(map(where, hits))}.",
            "Replace or remove every placeholder before publishing.",
            min(known) if known else None,
        )
    ]


@check
def url_check(doc: Document, cfg: Settings) -> list[Finding]:
    findings = []
    slug = str(doc.front_matter.get("slug") or "").strip()
    if slug and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        findings.append(
            Finding(
                "seo.slug",
                WARN,
                f"Slug '{slug}' is not lowercase-with-hyphens.",
                "Use lowercase words joined by hyphens, e.g. 'what-is-sovereign-ai'.",
                _front_matter_line(doc, "slug"),
            )
        )
    if slug and len(slug) > cfg.slug_length:
        findings.append(
            Finding(
                "seo.slug_length",
                WARN,
                f"Slug is {len(slug)} characters.",
                f"Keep slugs to {cfg.slug_length} characters or fewer.",
                _front_matter_line(doc, "slug"),
            )
        )
    if doc.source_format == "html":
        if not doc.canonical:
            findings.append(
                Finding(
                    "seo.canonical",
                    WARN,
                    "No canonical URL.",
                    'Add <link rel="canonical" href="https://..."> so '
                    "copies of the page don't compete with it.",
                )
            )
        elif not urlparse(doc.canonical).scheme:
            findings.append(
                Finding(
                    "seo.canonical",
                    WARN,
                    f"Canonical URL '{doc.canonical}' is relative.",
                    "Use the full https:// URL.",
                    _line(doc, r"<link\b[^>]*\bcanonical\b"),
                )
            )
    return findings


# --------------------------------------------------------------------------- Links and images


@check
def link_check(doc: Document, cfg: Settings) -> list[Finding]:
    findings = []
    cursor = _body_start(doc)  # links come in source order; repeated hrefs map to later copies
    for link in doc.links:
        href = link.href.strip()
        label = link.text or href
        target = (
            rf"\]\(\s*<?{re.escape(link.href)}"
            if doc.source_format == "markdown"
            else rf"<a\b[^>]*\bhref\s*=\s*[\"']?{re.escape(link.href)}"
        )
        match = _search(doc, target, cursor)
        line = None
        if match:
            line, cursor = _line_at(doc, match.start()), match.end()
        if not href or href == "#":
            findings.append(
                Finding(
                    "links.empty",
                    ERROR,
                    f"Link '{label}' has no target.",
                    "Point it at a real URL or remove it.",
                    line,
                )
            )
            continue
        if href.lower().startswith("http://"):
            findings.append(
                Finding(
                    "links.insecure",
                    WARN,
                    f"Link uses http: {href}",
                    "Use the https:// version of the URL.",
                    line,
                )
            )
        if not link.text:
            findings.append(
                Finding(
                    "links.no_text",
                    WARN,
                    f"Link to {href} has no anchor text.",
                    "Add descriptive anchor text.",
                    line,
                )
            )
        elif link.text.lower().strip(" .") in VAGUE_ANCHORS:
            findings.append(
                Finding(
                    "links.vague_text",
                    WARN,
                    f"Anchor text '{link.text}' says nothing about {href}.",
                    "Describe the destination, e.g. 'H2O.ai case study'.",
                    line,
                )
            )
    internal = [ln for ln in doc.links if _is_internal(ln.href)]
    if doc.links and not internal:
        findings.append(
            Finding(
                "links.no_internal",
                INFO,
                "No internal links.",
                "Link to at least one related page on your own site.",
            )
        )
    return findings


def _is_internal(href: str) -> bool:
    parsed = urlparse(href)
    return not parsed.scheme and not parsed.netloc and not href.startswith("mailto:")


@check
def image_alt_check(doc: Document, cfg: Settings) -> list[Finding]:
    missing = [img.src for img in doc.images if not img.alt and not img.decorative]
    if missing:
        return [
            Finding(
                "a11y.image_alt",
                WARN,
                f"{len(missing)} image(s) have no alt text: {', '.join(missing[:5])}",
                "Describe each image in its alt text.",
                _line(doc, re.escape(missing[0]), _body_start(doc)),
            )
        ]
    return []


# --------------------------------------------------------------------------- Structured data


@check
def jsonld_check(doc: Document, cfg: Settings) -> list[Finding]:
    if not doc.jsonld_raw:
        return [
            Finding(
                "schema.missing",
                WARN,
                "No JSON-LD structured data.",
                "Add a schema.org Article/BlogPosting block (front matter `schema:`).",
            )
        ]
    findings: list[Finding] = []
    lines = _schema_lines(doc)
    for i, raw in enumerate(doc.jsonld_raw, 1):
        line = lines[i - 1] if i <= len(lines) else None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            findings.append(
                Finding(
                    "schema.invalid_json",
                    ERROR,
                    f"JSON-LD block {i} is not valid JSON ({exc.msg}).",
                    "Fix the JSON syntax.",
                    line + exc.lineno - 1 if line else None,
                )
            )
            continue
        for node in _nodes(data):
            for finding in _check_node(node, i):
                finding.line = line
                findings.append(finding)
    return findings


def _schema_lines(doc: Document) -> list[int]:
    """Start line of each JSON-LD block, in the order the parser collected them."""
    lines = []
    fm = _front_matter_line(doc, "schema", "jsonld")
    if fm and (doc.front_matter.get("schema") or doc.front_matter.get("jsonld")):
        lines.append(fm)
    start = _body_start(doc)
    while match := _search(doc, r"<script[^>]*application/ld\+json", start):
        lines.append(_line_at(doc, match.start()))
        start = match.end()
    return lines


def _nodes(data: object) -> list[dict]:
    if isinstance(data, list):
        return [n for item in data for n in _nodes(item)]
    if isinstance(data, dict):
        if "@graph" in data and isinstance(data["@graph"], list):
            return [n for item in data["@graph"] for n in _nodes(item)]
        return [data]
    return []


def _check_node(node: dict, block: int) -> list[Finding]:
    findings = []
    context = str(node.get("@context", ""))
    if context and "schema.org" not in context:
        findings.append(
            Finding(
                "schema.context",
                ERROR,
                f"JSON-LD block {block} has @context '{context}'.",
                'Use "@context": "https://schema.org".',
            )
        )
    types = node.get("@type")
    types = set(types) if isinstance(types, list) else {types}
    if None in types:
        findings.append(
            Finding(
                "schema.type",
                ERROR,
                f"JSON-LD block {block} has no @type.",
                'Set @type, e.g. "BlogPosting".',
            )
        )
        return findings
    if types & ARTICLE_TYPES:
        findings.extend(
            Finding(
                "schema.article_field",
                ERROR,
                f"{'/'.join(sorted(types))} is missing '{prop}'.",
                f"Add '{prop}' to the JSON-LD.",
            )
            for prop in ("headline", "datePublished", "author")
            if not node.get(prop)
        )
        headline = str(node.get("headline", ""))
        if len(headline) > 110:
            findings.append(
                Finding(
                    "schema.headline_length",
                    WARN,
                    f"headline is {len(headline)} characters; Google truncates after 110.",
                    "Shorten the headline.",
                )
            )
        if not node.get("image"):
            findings.append(
                Finding(
                    "schema.article_image",
                    WARN,
                    "Article JSON-LD has no 'image'.",
                    "Add an image URL; rich results need one.",
                )
            )
    if "FAQPage" in types and not node.get("mainEntity"):
        findings.append(
            Finding(
                "schema.faq",
                ERROR,
                "FAQPage has no mainEntity questions.",
                "Add Question/Answer pairs under mainEntity.",
            )
        )
    return findings


# --------------------------------------------------------------------------- GEO readiness


@check
def answer_first_check(doc: Document, cfg: Settings) -> list[Finding]:
    """AI answers quote short, self-contained passages; lead with one."""
    if not doc.paragraphs:
        return []
    first = doc.paragraphs[0]
    words = len(first.split())
    if words > cfg.answer_first_words:
        return [
            Finding(
                "geo.answer_first",
                INFO,
                f"Opening paragraph is {words} words.",
                f"Open with a summary of {cfg.answer_first_words} words or fewer that answers "
                "the main question "
                "directly; AI search tends to quote passages like that.",
                line_of_text(doc, first),
            )
        ]
    return []


@check
def question_heading_check(doc: Document, cfg: Settings) -> list[Finding]:
    subheads = [t for level, t in doc.headings if level >= 2]
    if len(subheads) >= 3 and not any(t.rstrip().endswith("?") for t in subheads):
        return [
            Finding(
                "geo.question_headings",
                INFO,
                "No sub-heading is phrased as a question.",
                "Phrase one or two H2s as the questions buyers actually ask.",
            )
        ]
    return []


@check
def entity_check(doc: Document, cfg: Settings) -> list[Finding]:
    """Numbers without a nearby source are what AI answers skip or get wrong."""
    stat = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent\b|x\b|times\b)", re.IGNORECASE)
    unsourced = [
        p
        for p, has_link in zip(doc.paragraphs, doc.paragraph_has_link, strict=True)
        if stat.search(p) and not has_link
    ]
    if unsourced:
        sample = unsourced[0][:90] + ("..." if len(unsourced[0]) > 90 else "")
        # Point at the first statistic itself, inside the first unsourced paragraph.
        para = _text_match(doc, unsourced[0], _body_start(doc))
        number = para and _search(
            doc, stat.pattern, para.start(), para.start() + 2 * len(unsourced[0]) + 200
        )
        hit = number or para
        return [
            Finding(
                "geo.unsourced_stats",
                WARN,
                f"{len(unsourced)} paragraph(s) state statistics with no source link, "
                f'e.g. "{sample}"',
                "Link each statistic to its source (study, report, customer story) "
                "in the same paragraph.",
                _line_at(doc, hit.start()) if hit else None,
            )
        ]
    return []


# --------------------------------------------------------------------------- Settings

_IGNORE_COMMENT = re.compile(
    r"<!--\s*geo-gate-ignore\s*:?\s*(.*?)\s*-->", re.IGNORECASE | re.DOTALL
)
_ORDER = {ERROR: 0, WARN: 1, INFO: 2}


def ignore_comments(doc: Document) -> tuple[set[str], list[Finding]]:
    """Rule ids a draft turns off with ``<!-- geo-gate-ignore: a.b, c -->`` comments,
    plus a finding for each name that matches no rule (a typo must not pass silently)."""
    from .rules import expand

    ignored: set[str] = set()
    problems: list[Finding] = []
    for match in _IGNORE_COMMENT.finditer(doc.source):
        for name in filter(None, re.split(r"[\s,]+", match.group(1))):
            ids = expand(name)
            if ids:
                ignored.update(ids)
            else:
                problems.append(
                    Finding(
                        "suppress.unknown",
                        WARN,
                        f"geo-gate-ignore names '{name}', which is not a rule.",
                        "Use an id from `geo-gate rules`, e.g. content.length.",
                        _line_at(doc, match.start()),
                    )
                )
    return ignored, problems


def apply_settings(
    findings: Iterable[Finding],
    settings: Settings,
    ignored: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[Finding], int]:
    """Drop findings that are turned off and apply severity overrides.

    Returns the findings that remain, most severe first, and how many were dropped.
    """
    kept: list[Finding] = []
    dropped = 0
    for finding in findings:
        if finding.check in ignored or settings.is_off(finding.check):
            dropped += 1
            continue
        finding.severity = settings.severity_of(finding.check, finding.severity)
        kept.append(finding)
    kept.sort(key=lambda f: _ORDER[f.severity])
    return kept, dropped


def run_checks(doc: Document, settings: Settings = DEFAULT) -> Report:
    report = Report(word_count=doc.word_count, title=doc.title)
    ignored, problems = ignore_comments(doc)
    findings = [f for fn in _CHECKS for f in fn(doc, settings)] + problems
    report.findings, report.suppressed = apply_settings(findings, settings, ignored)
    report.ignored = ignored
    return report
