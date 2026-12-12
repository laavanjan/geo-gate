"""Linking agent steps 2 and 3: bi-directional semantic matching, anchor text, insertion snippet."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .embeddings import Embedder, cosine
from .gaps import tokens
from .indexer import embed_text, slug_for
from .llm import LLM, parse_json
from .models import LinkSuggestion
from .store import Doc, VectorStore

DEFAULT_THRESHOLD = 0.78  # cosine similarity with a neural embedder
GENERIC_ANCHORS = {
    "click here", "here", "read more", "learn more", "this", "this article", "this post",
    "this page", "link", "more", "see more", "this guide", "check it out",
}  # fmt: skip
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)[^)]*\)")

SYSTEM = (
    "You place one internal link in a paragraph. Choose natural, descriptive anchor text that "
    "already appears word for word in the paragraph. Never use generic anchors like 'click here' "
    "or 'read more'. Do not reuse an anchor already used for this target."
)


def linked_slugs(body: str) -> set[str]:
    """Slugs this document already links to (Markdown links and raw ``href`` attributes)."""
    targets = [m[2] for m in _LINK.finditer(body)]
    targets += re.findall(r'href=["\']([^"\']+)["\']', body)
    return {slug_for(t) for t in targets if not t.startswith(("#", "mailto:"))}


def paragraphs(body: str, min_words: int = 12) -> list[str]:
    """Prose paragraphs only: no headings, code, tables, quotes or lists."""
    out, in_code = [], False
    for block in re.split(r"\n\s*\n", body):
        lines = block.strip().splitlines()
        if not lines:
            continue
        fence = sum(1 for line in lines if line.startswith("```"))
        if in_code or fence:
            if fence % 2:
                in_code = not in_code
            continue
        if lines[0].lstrip().startswith(("#", "|", ">", "- ", "* ", "+ ", "<")) or re.match(
            r"\d+\.\s", lines[0]
        ):
            continue
        text = block.strip()
        if len(text.split()) >= min_words:
            out.append(text)
    return out


def _protected_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(r"\[[^\]]*\]\([^)]*\)|`[^`]*`|<[^>]+>", text)]


def usable_anchor(paragraph: str, anchor: str) -> bool:
    a = anchor.strip()
    if not a or a.lower() in GENERIC_ANCHORS or len(a.split()) > 7 or "\n" in a:
        return False
    if len(a.split()) < 2 and len(a) < 7:
        return False
    idx = paragraph.find(a)
    if idx == -1:
        return False
    spans = _protected_spans(paragraph)
    return not any(s < idx + len(a) and idx < e for s, e in spans)


def heuristic_anchor(paragraph: str, target: Doc, avoid: set[str]) -> str | None:
    """Best 2-5 word phrase in the paragraph that overlaps the target's title and keywords."""
    want = tokens(f"{target.title} {' '.join(target.keywords)}")
    words = paragraph.split()
    best, best_score = None, 0.0
    for n in range(2, 6):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i : i + n]).strip(".,;:!?()\"'")
            if phrase.lower() in {a.lower() for a in avoid} or not usable_anchor(paragraph, phrase):
                continue
            t = tokens(phrase)
            if len(t & want) < 1 or not re.match(r"\w", phrase) or not re.search(r"\w$", phrase):
                continue
            score = len(t & want) / (len(t) or 1) + 0.1 * len(t & want)
            if score > best_score:
                best, best_score = phrase, score
    return best


def _summary(doc: Doc, limit: int = 300) -> str:
    first = next(iter(paragraphs(doc.body, min_words=8)), "")
    return first[:limit]


def choose_anchor(
    source: Doc, target: Doc, embedder: Embedder, llm: LLM | None, avoid: set[str]
) -> tuple[str, str] | None:
    """(paragraph, anchor) for the best insertion point, or ``None`` if nothing reads naturally."""
    paras = [p for p in paragraphs(source.body) if target.slug not in linked_slugs(p)]
    if not paras:
        return None
    vecs = embedder.embed([*paras, embed_text(target)])
    ranked = sorted(
        zip(paras, vecs, strict=False), key=lambda p: cosine(p[1], vecs[-1]), reverse=True
    )
    for para, _ in ranked[:3]:
        if llm is not None:
            prompt = (
                f"Target page: {target.title}\nTarget summary: {_summary(target)}\n"
                f"Anchors already used for this target: {sorted(avoid) or 'none'}\n\n"
                f"Paragraph:\n{para}\n\n"
                'Reply with JSON only: {"anchor": "<exact words from the paragraph>"} '
                'or {"anchor": null} if no natural link fits.'
            )
            data = parse_json(llm.complete(SYSTEM, prompt, max_tokens=200))
            anchor = data.get("anchor") if isinstance(data, dict) else None
            if isinstance(anchor, str) and anchor not in avoid and usable_anchor(para, anchor):
                return para, anchor
            continue
        anchor = heuristic_anchor(para, target, avoid)
        if anchor:
            return para, anchor
    return None


def insert_link(paragraph: str, anchor: str, target_slug: str) -> str:
    return paragraph.replace(anchor, f"[{anchor}]({target_slug})", 1)


@dataclass
class LinkAgent:
    store: VectorStore
    embedder: Embedder
    llm: LLM | None = None
    threshold: float = DEFAULT_THRESHOLD
    k: int = 8
    max_per_page: int = 5
    _used: dict[str, set[str]] = field(default_factory=dict)

    def suggest(self, doc: Doc) -> list[LinkSuggestion]:
        """Run both searches for ``doc`` (new or just-updated) against everything else indexed."""
        if not doc.vector:
            doc.vector = self.embedder.embed([embed_text(doc)])[0]
        self.store.upsert(doc)
        out: list[LinkSuggestion] = []
        out_links, in_links = 0, 0
        out_have = linked_slugs(doc.body)
        for other, score in self.store.search(doc.vector, self.k, exclude={doc.url}):
            if score < self.threshold:
                break
            if other.slug not in out_have and out_links < self.max_per_page:
                s = self._one(doc, other, "outbound", score)
                if s:
                    out.append(s)
                    out_links += 1
            if doc.slug not in linked_slugs(other.body) and in_links < self.max_per_page:
                s = self._one(other, doc, "inbound", score)
                if s:
                    out.append(s)
                    in_links += 1
        return out

    def _one(self, source: Doc, target: Doc, direction: str, score: float) -> LinkSuggestion | None:
        avoid = self._used.setdefault(target.url, set())
        picked = choose_anchor(source, target, self.embedder, self.llm, avoid)
        if not picked:
            return None
        para, anchor = picked
        avoid.add(anchor)
        return LinkSuggestion(
            source.url,
            target.url,
            direction,
            anchor,
            para,
            insert_link(para, anchor, target.slug),
            score,
        )


def apply_suggestions(body: str, suggestions: list[LinkSuggestion]) -> str:
    for s in suggestions:
        if body.count(s.before) == 1:
            body = body.replace(s.before, s.after)
    return body
