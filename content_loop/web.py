"""Step 2b: fetch competitor pages safely and clean them into structured Markdown."""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser

from .models import Heading, Page

MAX_BYTES = 2_000_000
Fetcher = Callable[[str], str]  # url -> html


class UnsafeUrl(ValueError):
    pass


def check_public_url(url: str) -> None:
    """Refuse non-http(s) URLs and hosts that resolve to private or loopback addresses (SSRF)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeUrl(f"not an http(s) url: {url}")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeUrl(f"cannot resolve {parts.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeUrl(f"{parts.hostname} resolves to a non-public address")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def fetch_html(url: str, timeout: float = 15, max_redirects: int = 3) -> str:
    """GET a public page, re-checking every redirect hop."""
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(max_redirects + 1):
        check_public_url(url)
        req = urllib.request.Request(  # noqa: S310 - scheme checked in check_public_url
            url, headers={"user-agent": "content-loop/0.1", "accept": "text/html"}
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return str(resp.read(MAX_BYTES).decode(charset, "replace"))
        except urllib.error.HTTPError as err:
            location = err.headers.get("location")
            if err.code in (301, 302, 303, 307, 308) and location:
                url = urllib.parse.urljoin(url, location)
                continue
            raise
    raise UnsafeUrl("too many redirects")


_SKIP = {"script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"}
_STOP_ENTITY = {"The", "This", "That", "These", "When", "What", "How", "Why", "Your", "You", "And"}


class _Cleaner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.headings: list[Heading] = []
        self.title = ""
        self.has_table = False
        self.has_code = False
        self.list_count = 0
        self._skip = 0
        self._buf: list[str] = []
        self._kind = ""  # heading tag, "li", "p", "pre" or "title" while collecting text

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        elif self._skip:
            return
        elif tag in ("h1", "h2", "h3", "h4", "li", "p", "pre", "title"):
            self._flush()
            self._kind = tag
        elif tag == "table":
            self.has_table = True
        elif tag in ("ul", "ol"):
            self.list_count += 1
        elif tag == "code":
            self.has_code = True
        elif tag == "br":
            self._buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
        elif not self._skip and tag == self._kind:
            self._flush()

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._buf.append(data)

    def _flush(self) -> None:
        raw = "".join(self._buf)
        self._buf = []
        kind, self._kind = self._kind, ""
        text = raw.strip() if kind == "pre" else re.sub(r"\s+", " ", raw).strip()
        if not text:
            return
        if kind == "title":
            self.title = text
        elif kind in ("h1", "h2", "h3", "h4"):
            level = int(kind[1])
            self.headings.append(Heading(level, text))
            self.lines += ["", f"{'#' * level} {text}", ""]
        elif kind == "li":
            self.lines.append(f"- {text}")
        elif kind == "pre":
            self.has_code = True
            self.lines += ["", "```", text, "```", ""]
        else:
            self.lines += ["", text, ""]

    def close(self) -> None:
        super().close()
        self._flush()


def extract_entities(text: str, limit: int = 15) -> list[str]:
    """Rough key entities: repeated capitalised phrases (product, tool and company names)."""
    counts: dict[str, int] = {}
    for m in re.finditer(r"\b[A-Z][A-Za-z0-9.+#-]*(?:\s+[A-Z][A-Za-z0-9.+#-]*)*", text):
        phrase = m.group(0)
        if phrase in _STOP_ENTITY or len(phrase) < 3:
            continue
        counts[phrase] = counts.get(phrase, 0) + 1
    ranked = sorted((p for p, n in counts.items() if n >= 2), key=lambda p: -counts[p])
    return ranked[:limit]


def html_to_page(html: str, url: str) -> Page:
    parser = _Cleaner()
    parser.feed(html)
    parser.close()
    md = re.sub(r"\n{3,}", "\n\n", "\n".join(parser.lines)).strip() + "\n"
    first_h1 = next((h.text for h in parser.headings if h.level == 1), "")
    return Page(
        url=url,
        title=first_h1 or parser.title,
        markdown=md,
        headings=parser.headings,
        has_table=parser.has_table,
        has_code=parser.has_code,
        list_count=parser.list_count,
        entities=extract_entities(md),
    )


def markdown_to_page(md: str, url: str) -> Page:
    """Same structure for our own Markdown/MDX source."""
    body = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.S)
    headings: list[Heading] = []
    in_code = False
    for line in body.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and (m := re.match(r"(#{1,4})\s+(.*\S)", line)):
            headings.append(Heading(len(m[1]), m[2]))
    title = next((h.text for h in headings if h.level == 1), "")
    return Page(
        url=url,
        title=title,
        markdown=body,
        headings=headings,
        has_table=bool(re.search(r"^\s*\|.*\|\s*\n\s*\|[\s:|-]+\|", body, re.M)),
        has_code="```" in body,
        list_count=1 if re.search(r"^\s*(?:[-*+]|\d+\.)\s", body, re.M) else 0,
        entities=extract_entities(body),
    )


def scrape(urls: list[str], fetcher: Fetcher = fetch_html) -> list[Page]:
    """Fetch and clean each URL; pages that fail are skipped so one bad host never stops a run."""
    pages = []
    for url in urls:
        try:
            pages.append(html_to_page(fetcher(url), url))
        except (OSError, UnsafeUrl, ValueError):
            continue
    return pages
