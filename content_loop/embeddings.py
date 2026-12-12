"""Embedding models. ``HashingEmbedder`` works offline; ``OpenAIEmbedder`` is the production one."""

from __future__ import annotations

import hashlib
import math
import os
import re
from itertools import pairwise
from typing import Protocol

from .http import JsonTransport, urllib_transport


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class HashingEmbedder:
    """Deterministic bag-of-words + bigram hashing vectors. No network, no model download.

    Good enough for tests and offline use. Cosine scores run lower than with a neural model,
    so lower the similarity threshold (for example 0.3) when you use it.
    """

    def __init__(self, dim: int = 512):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        words = re.findall(r"[a-z0-9]+", text.lower())
        vec = [0.0] * self.dim
        for gram in [*words, *(f"{a} {b}" for a, b in pairwise(words))]:
            h = int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big")
            vec[h % self.dim] += 1.0 if h & (1 << 63) else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class OpenAIEmbedder:
    """``text-embedding-3-small`` by default. Any OpenAI-compatible endpoint works via ``url``."""

    def __init__(
        self,
        model: str = "text-embedding-3-small",
        api_key: str | None = None,
        url: str = "https://api.openai.com/v1/embeddings",
        transport: JsonTransport = urllib_transport,
    ):
        self.model, self._key, self._url, self._transport = model, api_key, url, transport

    def embed(self, texts: list[str]) -> list[list[float]]:
        key = self._key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("set OPENAI_API_KEY, or use --embedder hashing for offline use")
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            data = self._transport(
                "POST",
                self._url,
                {"authorization": f"Bearer {key}"},
                {"model": self.model, "input": [t[:8000] for t in texts[i : i + 64]]},
            )
            out += [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
        return out


def make_embedder(name: str) -> Embedder:
    if name == "hashing":
        return HashingEmbedder()
    if name == "openai":
        return OpenAIEmbedder()
    raise ValueError(f"unknown embedder {name!r} (hashing or openai)")
