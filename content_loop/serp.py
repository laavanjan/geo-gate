"""Step 2a: current top-ranking results from a SERP API."""

from __future__ import annotations

import os
from typing import Any, Protocol

from .http import JsonTransport, urllib_transport
from .models import SerpResult


class SerpProvider(Protocol):
    def search(self, query: str, num: int = 5) -> list[SerpResult]: ...


class Serper:
    """serper.dev. Swap in Tavily or DataForSEO by implementing :class:`SerpProvider`."""

    URL = "https://google.serper.dev/search"

    def __init__(self, api_key: str | None = None, transport: JsonTransport = urllib_transport):
        self._key = api_key
        self._transport = transport

    def search(self, query: str, num: int = 5) -> list[SerpResult]:
        key = self._key or os.environ.get("SERPER_API_KEY")
        if not key:
            raise RuntimeError("set SERPER_API_KEY")
        data: Any = self._transport("POST", self.URL, {"x-api-key": key}, {"q": query, "num": num})
        return [
            SerpResult(i, r.get("title", ""), r["link"], r.get("snippet", ""))
            for i, r in enumerate(data.get("organic", [])[:num], start=1)
        ]
