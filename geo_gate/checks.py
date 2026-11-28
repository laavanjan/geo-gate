"""Rule-based pre-publish checks: SEO basics, structured data and GEO readiness.

Each check returns ``Finding`` objects. Any finding with severity "error"
fails the gate; warnings lower the score but do not block publishing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

from .content import Document

ERROR, WARN, INFO = "error", "warn", "info"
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

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    word_count: int = 0
    title: str = ""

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

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "passed": self.passed,
            "score": self.score,
            "word_count": self.word_count,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "findings": [f.to_dict() for f in self.findings],
        }


CheckFn = Callable[[Document], list[Finding]]
_CHECKS: list[CheckFn] = []


def check(fn: CheckFn) -> CheckFn:
    _CHECKS.append(fn)
    return fn


# --------------------------------------------------------------------------- SEO basics


@check
def title_check(doc: Document) -> list[Finding]:
    if not doc.title:
        return [Finding("seo.title", ERROR, "The page has no title.",
                        "Add `title:` to the front matter or a <title> tag.")]
    n = len(doc.title)
    if n < 30 or n > 60:
        return [Finding("seo.title_length", WARN,
                        f"Title is {n} characters; search results show about 30-60.",
                        "Rewrite the title to 30-60 characters with the main topic first.")]
    return []


@check
def description_check(doc: Document) -> list[Finding]:
    if not doc.description:
        return [Finding("seo.description", ERROR, "The page has no meta description.",
                        "Add `description:` (70-160 characters) that answers the reader's "
                        "question.")]
    n = len(doc.description)
    if n < 70 or n > 160:
        return [Finding("seo.description_length", WARN,
                        f"Meta description is {n} characters; aim for 70-160.",
                        "Shorten or expand the description to 70-160 characters.")]
    return []


@check
def h1_check(doc: Document) -> list[Finding]:
    if doc.h1_count == 0:
        return [Finding("seo.h1", ERROR, "The page has no H1 heading.",
                        "Give the page exactly one H1 (in Markdown, the front-matter title).")]
    if doc.h1_count > 1:
        fix = ("Remove the `# ` heading from the body; the front-matter title is already the H1."
               if doc.source_format == "markdown" and doc.front_matter.get("title")
               else "Keep one H1 and turn the others into H2s.")
        return [Finding("seo.h1", ERROR, f"The page has {doc.h1_count} H1 headings.", fix)]
    return []


@check
def heading_order_check(doc: Document) -> list[Finding]:
    findings = []
    previous = 1
    for level, text in doc.headings:
        if level > previous + 1:
            findings.append(Finding(
                "seo.heading_order", WARN,
                f"Heading '{text}' jumps from H{previous} to H{level}.",
                f"Make it an H{previous + 1} so the outline has no gaps.",
            ))
        previous = level
    return findings


@check
def length_check(doc: Document) -> list[Finding]:
    if doc.word_count < 300:
        return [Finding("content.length", WARN,
                        f"Only {doc.word_count} words; thin pages rarely rank or get cited.",
                        "Expand to at least 300 words, or merge into a related page.")]
    return []


@check
def placeholder_check(doc: Document) -> list[Finding]:
    hits = sorted({m.group(0) for m in PLACEHOLDERS.finditer(doc.text)}, key=str.lower)
    if hits:
        return [Finding("content.placeholder", ERROR,
                        f"Draft placeholders left in the text: {', '.join(hits)}.",
                        "Replace or remove every placeholder before publishing.")]
    return []


@check
def url_check(doc: Document) -> list[Finding]:
    findings = []
    slug = str(doc.front_matter.get("slug") or "").strip()
    if slug and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        findings.append(Finding("seo.slug", WARN, f"Slug '{slug}' is not lowercase-with-hyphens.",
                                "Use lowercase words joined by hyphens, e.g. "
                                "'what-is-sovereign-ai'."))
    if slug and len(slug) > 75:
        findings.append(Finding("seo.slug_length", WARN, f"Slug is {len(slug)} characters.",
                                "Keep slugs under 75 characters."))
    if doc.source_format == "html":
        if not doc.canonical:
            findings.append(Finding("seo.canonical", WARN, "No canonical URL.",
                                    "Add <link rel=\"canonical\" href=\"https://...\"> so "
                                    "copies of the page don't compete with it."))
        elif not urlparse(doc.canonical).scheme:
            findings.append(Finding("seo.canonical", WARN,
                                    f"Canonical URL '{doc.canonical}' is relative.",
                                    "Use the full https:// URL."))
    return findings


# --------------------------------------------------------------------------- Links and images


@check
def link_check(doc: Document) -> list[Finding]:
    findings = []
    for link in doc.links:
        href = link.href.strip()
        label = link.text or href
        if not href or href == "#":
            findings.append(Finding("links.empty", ERROR, f"Link '{label}' has no target.",
                                    "Point it at a real URL or remove it."))
            continue
        if href.lower().startswith("http://"):
            findings.append(Finding("links.insecure", WARN, f"Link uses http: {href}",
                                    "Use the https:// version of the URL."))
        if not link.text:
            findings.append(Finding("links.no_text", WARN, f"Link to {href} has no anchor text.",
                                    "Add descriptive anchor text."))
        elif link.text.lower().strip(" .") in VAGUE_ANCHORS:
            findings.append(Finding("links.vague_text", WARN,
                                    f"Anchor text '{link.text}' says nothing about {href}.",
                                    "Describe the destination, e.g. 'H2O.ai case study'."))
    internal = [ln for ln in doc.links if _is_internal(ln.href)]
    if doc.links and not internal:
        findings.append(Finding("links.no_internal", INFO, "No internal links.",
                                "Link to at least one related page on your own site."))
    return findings


def _is_internal(href: str) -> bool:
    parsed = urlparse(href)
    return not parsed.scheme and not parsed.netloc and not href.startswith("mailto:")


@check
def image_alt_check(doc: Document) -> list[Finding]:
    missing = [img.src for img in doc.images if not img.alt and not img.decorative]
    if missing:
        return [Finding("a11y.image_alt", WARN,
                        f"{len(missing)} image(s) have no alt text: {', '.join(missing[:5])}",
                        "Describe each image in its alt text.")]
    return []


# --------------------------------------------------------------------------- Structured data


@check
def jsonld_check(doc: Document) -> list[Finding]:
    if not doc.jsonld_raw:
        return [Finding("schema.missing", WARN, "No JSON-LD structured data.",
                        "Add a schema.org Article/BlogPosting block (front matter `schema:`).")]
    findings: list[Finding] = []
    for i, raw in enumerate(doc.jsonld_raw, 1):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            findings.append(Finding("schema.invalid_json", ERROR,
                                    f"JSON-LD block {i} is not valid JSON ({exc.msg}, "
                                    f"line {exc.lineno}).", "Fix the JSON syntax."))
            continue
        for node in _nodes(data):
            findings.extend(_check_node(node, i))
    return findings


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
        findings.append(Finding("schema.context", ERROR,
                                f"JSON-LD block {block} has @context '{context}'.",
                                "Use \"@context\": \"https://schema.org\"."))
    types = node.get("@type")
    types = set(types) if isinstance(types, list) else {types}
    if None in types:
        findings.append(Finding("schema.type", ERROR, f"JSON-LD block {block} has no @type.",
                                "Set @type, e.g. \"BlogPosting\"."))
        return findings
    if types & ARTICLE_TYPES:
        for prop in ("headline", "datePublished", "author"):
            if not node.get(prop):
                findings.append(Finding("schema.article_field", ERROR,
                                        f"{'/'.join(sorted(types))} is missing '{prop}'.",
                                        f"Add '{prop}' to the JSON-LD."))
        headline = str(node.get("headline", ""))
        if len(headline) > 110:
            findings.append(Finding("schema.headline_length", WARN,
                                    f"headline is {len(headline)} characters; Google truncates "
                                    "after 110.", "Shorten the headline."))
        if not node.get("image"):
            findings.append(Finding("schema.article_image", WARN,
                                    "Article JSON-LD has no 'image'.",
                                    "Add an image URL; rich results need one."))
    if "FAQPage" in types and not node.get("mainEntity"):
        findings.append(Finding("schema.faq", ERROR, "FAQPage has no mainEntity questions.",
                                "Add Question/Answer pairs under mainEntity."))
    return findings


# --------------------------------------------------------------------------- GEO readiness


@check
def answer_first_check(doc: Document) -> list[Finding]:
    """AI answers quote short, self-contained passages; lead with one."""
    if not doc.paragraphs:
        return []
    first = doc.paragraphs[0]
    words = len(first.split())
    if words > 80:
        return [Finding("geo.answer_first", INFO,
                        f"Opening paragraph is {words} words.",
                        "Open with a 40-80 word summary that answers the main question "
                        "directly; AI search tends to quote passages like that.")]
    return []


@check
def question_heading_check(doc: Document) -> list[Finding]:
    subheads = [t for level, t in doc.headings if level >= 2]
    if len(subheads) >= 3 and not any(t.rstrip().endswith("?") for t in subheads):
        return [Finding("geo.question_headings", INFO, "No sub-heading is phrased as a question.",
                        "Phrase one or two H2s as the questions buyers actually ask.")]
    return []


@check
def entity_check(doc: Document) -> list[Finding]:
    """Numbers without a nearby source are what AI answers skip or get wrong."""
    stat = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent\b|x\b|times\b)", re.IGNORECASE)
    unsourced = [
        p for p, has_link in zip(doc.paragraphs, doc.paragraph_has_link, strict=True)
        if stat.search(p) and not has_link
    ]
    if unsourced:
        sample = unsourced[0][:90] + ("..." if len(unsourced[0]) > 90 else "")
        return [Finding("geo.unsourced_stats", WARN,
                        f"{len(unsourced)} paragraph(s) state statistics with no source link, "
                        f"e.g. \"{sample}\"",
                        "Link each statistic to its source (study, report, customer story) "
                        "in the same paragraph.")]
    return []


def run_checks(doc: Document) -> Report:
    report = Report(word_count=doc.word_count, title=doc.title)
    for fn in _CHECKS:
        report.findings.extend(fn(doc))
    order = {ERROR: 0, WARN: 1, INFO: 2}
    report.findings.sort(key=lambda f: order[f.severity])
    return report
