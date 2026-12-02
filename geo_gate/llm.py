"""Thin wrapper over the Anthropic SDK used by the claim review and the tracker.

Two calls are needed:
* ``json``: one request whose reply must match a JSON schema (structured outputs).
* ``search_answer``: answer a buyer question with the web search tool on, the
  way an AI search engine would, and return the answer text and cited URLs.

Both opt in to server-side refusal fallbacks, so a request a safety classifier
declines is retried on a fallback model inside the same call.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import anthropic

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    """The model did not return a usable answer."""


@dataclass
class SearchAnswer:
    text: str
    cited_urls: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0


def _model() -> str:
    return os.environ.get("GEO_GATE_MODEL", DEFAULT_MODEL)


PROVIDERS = ("anthropic", "aws", "none")


def provider() -> str:
    """Which Claude endpoint to use.

    GEO_GATE_PROVIDER wins when set: "anthropic" (API key), "aws" (Claude Platform on
    AWS) or "none" (model features off). Otherwise "aws" when a workspace ID is set,
    else "anthropic".
    """
    explicit = os.environ.get("GEO_GATE_PROVIDER", "").strip().lower()
    if explicit:
        if explicit not in PROVIDERS:
            raise LLMError(f"GEO_GATE_PROVIDER must be one of {', '.join(PROVIDERS)}.")
        return explicit
    return "aws" if os.environ.get("ANTHROPIC_AWS_WORKSPACE_ID") else "anthropic"


def model_enabled() -> bool:
    return provider() != "none"


def make_client() -> Any:
    if provider() == "none":
        raise LLMError("No model is configured for this deployment (GEO_GATE_PROVIDER=none).")
    if provider() == "aws":
        # Claude Platform on AWS: SigV4 with the caller's AWS credentials (the Lambda
        # role in production), billed through AWS Marketplace. Region comes from
        # AWS_REGION and the workspace from ANTHROPIC_AWS_WORKSPACE_ID.
        return anthropic.AnthropicAWS(timeout=180.0, max_retries=3)
    return anthropic.Anthropic(timeout=180.0, max_retries=3)


class LLM:
    def __init__(self, client: Any | None = None, model: str | None = None) -> None:
        self.client = client or make_client()
        self.model = model or _model()

    def _create(self, **kwargs: Any) -> Any:
        try:
            return self.client.beta.messages.create(
                model=self.model,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                **kwargs,
            )
        except anthropic.AuthenticationError as exc:
            hint = (
                "AWS credentials or ANTHROPIC_AWS_WORKSPACE_ID"
                if provider() == "aws"
                else "ANTHROPIC_API_KEY"
            )
            raise LLMError(f"Claude rejected the credentials; check {hint}.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMError(
                "Claude denied the request (403). On Claude Platform on AWS, check the IAM "
                "actions, the workspace ID and its region, and that outbound web identity "
                f"federation is enabled. Details: {exc.message}"
            ) from exc
        except anthropic.BadRequestError as exc:
            raise LLMError(f"Request rejected by the API: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Rate limited by the Anthropic API; try again later.") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Could not reach the Anthropic API.") from exc

    @staticmethod
    def _check_stop(response: Any) -> None:
        if response.stop_reason == "refusal":
            category = getattr(getattr(response, "stop_details", None), "category", None)
            raise LLMError(f"The model declined this request (category: {category}).")
        if response.stop_reason == "max_tokens":
            raise LLMError("The reply hit max_tokens before finishing.")

    def json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        effort: str = "medium",
        max_tokens: int = 16000,
    ) -> dict[str, Any]:
        response = self._create(
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )
        self._check_stop(response)
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError("The model returned text that is not valid JSON.") from exc
        if not isinstance(data, dict):
            raise LLMError("The model returned JSON that is not an object.")
        return data

    def search_answer(
        self,
        question: str,
        system: str,
        max_searches: int = 3,
        effort: str = "low",
        max_tokens: int = 8000,
        max_continuations: int = 3,
    ) -> SearchAnswer:
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}]
        messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
        answer = SearchAnswer(text="", model=self.model)
        texts: list[str] = []

        for _ in range(max_continuations + 1):
            response = self._create(
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                tools=tools,
                output_config={"effort": effort},
            )
            answer.model = getattr(response, "model", self.model)
            answer.input_tokens += response.usage.input_tokens
            answer.output_tokens += response.usage.output_tokens
            for block in response.content:
                if block.type == "text":
                    texts.append(block.text)
                    for cite in getattr(block, "citations", None) or []:
                        url = getattr(cite, "url", None)
                        if url and url not in answer.cited_urls:
                            answer.cited_urls.append(url)
                elif block.type == "server_tool_use":
                    answer.searches += 1
                elif block.type == "web_search_tool_result":
                    content = block.content
                    if isinstance(content, list):  # an error result is a single object
                        for result in content:
                            url = getattr(result, "url", None)
                            if url and url not in answer.source_urls:
                                answer.source_urls.append(url)
                    else:
                        log.warning("web search failed: %s", getattr(content, "error_code", "?"))
            if response.stop_reason != "pause_turn":
                self._check_stop(response)
                break
            # Long server-tool turns pause; send the partial turn back to continue it.
            messages.append({"role": "assistant", "content": response.content})
        else:
            raise LLMError("The search turn did not finish after several continuations.")

        answer.text = "".join(texts).strip()
        if not answer.text:
            raise LLMError("The model returned no answer text.")
        return answer
