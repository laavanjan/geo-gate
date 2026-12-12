"""One small LLM interface. Everything that needs a model takes an ``LLM``; none is required."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"


class LLM(Protocol):
    def complete(self, system: str, prompt: str, max_tokens: int = 2000) -> str: ...


class AnthropicLLM:
    def __init__(self, model: str | None = None, client: Any = None):
        self.model = model or os.environ.get("CONTENT_LOOP_MODEL", DEFAULT_MODEL)
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self._client = client

    def complete(self, system: str, prompt: str, max_tokens: int = 2000) -> str:
        msg = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def parse_json(text: str) -> Any:
    """Pull the first JSON object or array out of a model reply; ``None`` if there isn't one."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None
