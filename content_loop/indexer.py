"""Linking agent step 1: sitemap or Markdown repository -> embeddings -> vector store."""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from pathlib import Path

import yaml

from .embeddings import Embedder
from .store import Doc, VectorStore
from .web import Fetcher, fetch_html, html_to_page

_MD_SUFFIXES = {".md", ".mdx", ".markdown"}


def sitemap_urls(xml: str) -> list[str]:
    """``<loc>`` entries from a sitemap. A regex, not an XML parser: no entity-expansion risk."""
    return [u.strip() for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)]


def slug_for(url_or_path: str) -> str:
    path = urllib.parse.urlsplit(url_or_path).path if "://" in url_or_path else url_or_path
    return "/" + path.strip("/").removesuffix("/index").removesuffix(".html").strip("/")


def parse_front_matter(text: str) -> tuple[dict[str, object], str]:
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m[1])
    except yaml.YAMLError:
        meta = None
    return (meta if isinstance(meta, dict) else {}), text[m.end() :]


def _title(meta: dict[str, object], body: str, fallback: str) -> str:
    if isinstance(meta.get("title"), str):
        return str(meta["title"])
    m = re.search(r"^#\s+(.*\S)", body, re.M)
    return m[1] if m else fallback


def keywords_from(meta: dict[str, object]) -> list[str]:
    raw = meta.get("keywords") or meta.get("tags") or []
    if isinstance(raw, str):
        raw = [k.strip() for k in raw.split(",")]
    return [str(k) for k in raw] if isinstance(raw, list) else []


def embed_text(doc: Doc) -> str:
    """What gets embedded: title and keywords weigh in alongside the opening of the body."""
    return f"{doc.title}\n{' '.join(doc.keywords)}\n{doc.body[:6000]}"


def docs_from_markdown_dir(root: str | Path, base_url: str = "") -> list[Doc]:
    root = Path(root)
    docs = []
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() not in _MD_SUFFIXES or not path.is_file():
            continue
        text = path.read_text("utf-8")
        meta, body = parse_front_matter(text)
        rel = path.relative_to(root).with_suffix("").as_posix()
        slug = str(meta.get("slug") or slug_for(rel))
        slug = "/" + slug.strip("/")
        docs.append(
            Doc(
                url=base_url.rstrip("/") + slug if base_url else slug,
                slug=slug,
                title=_title(meta, body, path.stem),
                body=body,
                keywords=keywords_from(meta),
                content_hash=hashlib.sha256(text.encode()).hexdigest(),
            )
        )
    return docs


def docs_from_sitemap(sitemap_xml: str, fetcher: Fetcher = fetch_html) -> list[Doc]:
    docs = []
    for url in sitemap_urls(sitemap_xml):
        try:
            html = fetcher(url)
        except (OSError, ValueError):
            continue
        page = html_to_page(html, url)
        docs.append(
            Doc(
                url,
                slug_for(url),
                page.title,
                page.markdown,
                [],
                hashlib.sha256(html.encode()).hexdigest(),
            )
        )
    return docs


def index_docs(docs: list[Doc], store: VectorStore, embedder: Embedder) -> int:
    """Embed new and changed docs only. Returns how many were (re)embedded."""
    todo = []
    for d in docs:
        old = store.get(d.url)
        if old and old.content_hash == d.content_hash and old.vector:
            continue
        todo.append(d)
    for d, vec in zip(
        todo, embedder.embed([embed_text(d) for d in todo]) if todo else [], strict=True
    ):
        d.vector = vec
        store.upsert(d)
    return len(todo)
