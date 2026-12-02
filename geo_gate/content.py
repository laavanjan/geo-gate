"""Parse Markdown (with YAML front matter) or HTML into one Document shape.

The checks in ``checks.py`` only ever look at a ``Document``, so they work the
same way for a draft in the repo and for a page that is already live.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

import yaml


@dataclass
class Link:
    href: str
    text: str


@dataclass
class Image:
    src: str
    alt: str
    decorative: bool = False  # alt="" or role/aria marks it as decoration: no alt needed


# Attributes lazy-loading scripts use for the real address before the image loads.
_LAZY_SRC = ("src", "data-src", "data-lazy-src", "data-original", "data-delayed-url")


def image_from_attrs(a: dict[str, str]) -> Image | None:
    """Build an Image from <img> attributes, or None for a placeholder with no address.

    Placeholders (no src at all, e.g. lazy-loaded icons in a page template) are not images
    the author added, so they are not reported. An explicit empty alt (alt="") is the
    standard way to mark an image as decorative, which is correct, not missing.
    """
    src = next((a[k].strip() for k in _LAZY_SRC if (a.get(k) or "").strip()), "")
    if not src:
        return None
    decorative = (
        ("alt" in a and not (a["alt"] or "").strip())
        or (a.get("role") or "").lower() in ("presentation", "none")
        or (a.get("aria-hidden") or "").lower() == "true"
    )
    return Image(src=src, alt=(a.get("alt") or "").strip(), decorative=decorative)


@dataclass
class Document:
    source_format: str  # "markdown" or "html"
    title: str = ""
    description: str = ""
    canonical: str = ""
    front_matter: dict[str, Any] = field(default_factory=dict)
    headings: list[tuple[int, str]] = field(default_factory=list)
    h1_count: int = 0
    links: list[Link] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    jsonld_raw: list[str] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    paragraph_has_link: list[bool] = field(default_factory=list)  # parallel to paragraphs
    text: str = ""
    source: str = ""  # the raw input with "\n" line endings, to point findings at lines

    @property
    def word_count(self) -> int:
        return len(re.findall(r"\b[\w'-]+\b", self.text))


# --------------------------------------------------------------------------- Markdown

_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
_FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.DOTALL | re.MULTILINE)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
_IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_HTML_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_LDJSON = re.compile(
    r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_ATTR = re.compile(r"(\w[\w-]*)\s*=\s*(\"[^\"]*\"|'[^']*')")


def _attrs(tag: str) -> dict[str, str]:
    return {k.lower(): v[1:-1] for k, v in _ATTR.findall(tag)}


def _strip_inline_markdown(text: str) -> str:
    text = _IMAGE.sub(lambda m: m.group(1), text)
    text = _LINK.sub(lambda m: m.group(1), text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[*_`~]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_markdown(source: str) -> Document:
    body = source.replace("\r\n", "\n")
    doc = Document(source_format="markdown", source=body)

    match = _FRONT_MATTER.match(body)
    if match:
        try:
            loaded = yaml.safe_load(match.group(1)) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"Front matter is not valid YAML: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError("Front matter must be a YAML mapping (key: value pairs).")
        doc.front_matter = loaded
        body = body[match.end() :]

    fm = doc.front_matter
    doc.description = str(fm.get("description") or fm.get("meta_description") or "").strip()
    doc.canonical = str(fm.get("canonical") or fm.get("canonical_url") or "").strip()

    # JSON-LD can come from front matter (`schema:` mapping) or an inline script tag.
    schema = fm.get("schema") or fm.get("jsonld")
    if isinstance(schema, (dict, list)):
        doc.jsonld_raw.append(json.dumps(schema, default=str))
    elif isinstance(schema, str):
        doc.jsonld_raw.append(schema)
    doc.jsonld_raw.extend(m.strip() for m in _LDJSON.findall(body))
    body = _LDJSON.sub("", body)

    # Code blocks never count as headings, links or prose.
    prose = _FENCE.sub("", body)

    doc.headings = [(len(h), _strip_inline_markdown(t)) for h, t in _HEADING.findall(prose)]
    body_h1 = sum(1 for level, _ in doc.headings if level == 1)
    fm_title = str(fm.get("title") or "").strip()
    if fm_title:
        doc.title = fm_title
        # Site generators render the front-matter title as the page H1.
        doc.h1_count = body_h1 + 1
    else:
        doc.title = next((t for level, t in doc.headings if level == 1), "")
        doc.h1_count = body_h1

    doc.images = [Image(src=src, alt=alt.strip()) for alt, src in _IMAGE.findall(prose)]
    for tag in _HTML_IMG.findall(prose):
        image = image_from_attrs(_attrs(tag))
        if image:
            doc.images.append(image)
    doc.links = [
        Link(href=href, text=_strip_inline_markdown(text)) for text, href in _LINK.findall(prose)
    ]

    for block in re.split(r"\n\s*\n", prose):
        block = block.strip()
        if not block or re.match(r"^(#{1,6}\s|\||<|>|[-*+]\s|\d+\.\s|!\[)", block):
            continue
        text = _strip_inline_markdown(block)
        if text:
            doc.paragraphs.append(text)
            doc.paragraph_has_link.append(bool(_LINK.search(block)))

    text_lines = [
        _strip_inline_markdown(line)
        for line in prose.splitlines()
        if not re.match(r"^\s*(#{1,6}\s|\|?\s*:?-{3,})", line)
    ]
    doc.text = " ".join(t for t in text_lines if t)
    return doc


# --------------------------------------------------------------------------- HTML


class _PageParser(HTMLParser):
    _SKIP = frozenset({"script", "style", "noscript", "template", "svg"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.doc = Document(source_format="html")
        self._stack: list[str] = []
        self._skip_depth = 0
        self._capture: list[str] | None = None
        self._capture_tag = ""
        self._link_href: str | None = None
        self._link_text: list[str] = []
        self._link_label = ""
        self._ldjson: list[str] | None = None
        self._title: list[str] | None = None
        self._text: list[str] = []
        self._p_link = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._ldjson = []
        if tag in self._SKIP:
            self._skip_depth += 1
            return
        if tag == "title":
            self._title = []
        elif tag == "meta" and a.get("name", "").lower() == "description":
            self.doc.description = a.get("content", "").strip()
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.doc.canonical = a.get("href", "").strip()
        elif tag == "img":
            image = image_from_attrs(a)
            if image:
                self.doc.images.append(image)
            alt = (a.get("alt") or "").strip()
            if self._link_href is not None and alt:
                self._link_text.append(f" {alt} ")  # an image link is named by its alt text
        elif tag == "a" and "href" in a:
            self._link_href = a["href"]
            self._link_text = []
            # Icon links are often named only by aria-label or title.
            self._link_label = (a.get("aria-label") or a.get("title") or "").strip()
            if self._capture_tag == "p":
                self._p_link = True
        elif re.fullmatch(r"h[1-6]|p", tag):
            self._capture = []
            self._capture_tag = tag

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            if tag == "script" and self._ldjson is not None:
                self.doc.jsonld_raw.append("".join(self._ldjson).strip())
                self._ldjson = None
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag == "title" and self._title is not None:
            self.doc.title = " ".join("".join(self._title).split())
            self._title = None
        elif tag == "a" and self._link_href is not None:
            text = " ".join("".join(self._link_text).split()) or self._link_label
            self.doc.links.append(Link(href=self._link_href, text=text))
            self._link_href = None
        elif tag == self._capture_tag and self._capture is not None:
            text = " ".join("".join(self._capture).split())
            if tag == "p":
                if text:
                    self.doc.paragraphs.append(text)
                    self.doc.paragraph_has_link.append(self._p_link)
                self._p_link = False
            else:
                self.doc.headings.append((int(tag[1]), text))
            self._capture = None
            self._capture_tag = ""

    def handle_data(self, data: str) -> None:
        if self._ldjson is not None:
            self._ldjson.append(data)
            return
        if self._skip_depth:
            return
        if self._title is not None:
            self._title.append(data)
            return
        if self._link_href is not None:
            self._link_text.append(data)
        if self._capture is not None:
            self._capture.append(data)
        self._text.append(data)


def parse_html(source: str) -> Document:
    parser = _PageParser()
    parser.feed(source)
    parser.close()
    doc = parser.doc
    doc.source = source.replace("\r\n", "\n")
    doc.h1_count = sum(1 for level, _ in doc.headings if level == 1)
    doc.text = " ".join(" ".join(parser._text).split())
    return doc


def parse(source: str, fmt: str | None = None) -> Document:
    """Parse ``source``; ``fmt`` is "markdown", "html" or None to guess."""
    if fmt is None:
        head = source.lstrip()[:500].lower()
        fmt = "html" if head.startswith(("<!doctype html", "<html")) else "markdown"
    if fmt == "html":
        return parse_html(source)
    if fmt == "markdown":
        return parse_markdown(source)
    raise ValueError(f"Unknown format {fmt!r}; use 'markdown' or 'html'.")
