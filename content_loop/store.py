"""Vector store shared by both agents. File-backed so it needs no server; swap for Qdrant,
Chroma or pgvector by implementing :class:`VectorStore`."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

from .embeddings import cosine


@dataclass
class Doc:
    url: str
    slug: str
    title: str
    body: str  # Markdown
    keywords: list[str] = field(default_factory=list)
    content_hash: str = ""
    vector: list[float] = field(default_factory=list)


class VectorStore(Protocol):
    def upsert(self, doc: Doc) -> None: ...
    def get(self, url: str) -> Doc | None: ...
    def all(self) -> list[Doc]: ...
    def search(
        self, vector: list[float], k: int = 10, exclude: set[str] | None = None
    ) -> list[tuple[Doc, float]]: ...


class JsonStore:
    """Brute-force cosine search over a JSON file: fine up to a few thousand articles."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self._docs: dict[str, Doc] = {}
        if self.path and self.path.exists():
            self._docs = {d["url"]: Doc(**d) for d in json.loads(self.path.read_text("utf-8"))}

    def upsert(self, doc: Doc) -> None:
        self._docs[doc.url] = doc

    def get(self, url: str) -> Doc | None:
        return self._docs.get(url)

    def all(self) -> list[Doc]:
        return list(self._docs.values())

    def search(
        self, vector: list[float], k: int = 10, exclude: set[str] | None = None
    ) -> list[tuple[Doc, float]]:
        skip = exclude or set()
        scored = [(d, cosine(vector, d.vector)) for d in self._docs.values() if d.url not in skip]
        return sorted(scored, key=lambda p: p[1], reverse=True)[:k]

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps([asdict(d) for d in self._docs.values()]), "utf-8")
