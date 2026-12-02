"""Track whether AI search answers mention and cite the brand or its competitors.

For each buyer question in the tracker config, Claude answers with the web
search tool on (standing in for an AI search engine). The answer is then
scanned for brand and competitor names and for links to their domains.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml

from .llm import LLM, LLMError, SearchAnswer
from .store import Store

log = logging.getLogger(__name__)

SYSTEM = """You are an AI search assistant. A business buyer asks a question.
Search the web, then answer in 150-300 words the way a helpful AI search engine would:
name the specific vendors, products or approaches that fit, explain briefly why,
and cite your sources. Be neutral; do not favour any vendor."""


@dataclass
class Entity:
    name: str
    aliases: list[str]
    domains: list[str]
    is_brand: bool = False

    def pattern(self) -> re.Pattern[str]:
        names = sorted({self.name, *self.aliases}, key=len, reverse=True)
        alts = "|".join(re.escape(n) for n in names)
        return re.compile(rf"(?<![\w.-])(?:{alts})(?![\w-])", re.IGNORECASE)


@dataclass
class Prompt:
    text: str
    topic: str = "general"


@dataclass
class TrackerConfig:
    brand: Entity
    competitors: list[Entity]
    prompts: list[Prompt]
    max_searches: int = 3
    workers: int = 4

    @property
    def entities(self) -> list[Entity]:
        return [self.brand, *self.competitors]


def _entity(raw: dict, is_brand: bool) -> Entity:
    if not raw.get("name"):
        raise ValueError("Every brand and competitor needs a 'name'.")
    return Entity(
        name=raw["name"],
        aliases=list(raw.get("aliases") or []),
        domains=[d.lower().removeprefix("www.") for d in raw.get("domains") or []],
        is_brand=is_brand,
    )


def load_config(path: str | Path) -> TrackerConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if "brand" not in raw or not raw.get("prompts"):
        raise ValueError(f"{path}: needs a 'brand' and at least one entry under 'prompts'.")
    prompts = [
        Prompt(text=p) if isinstance(p, str) else Prompt(text=p["text"], topic=p.get("topic", ""))
        for p in raw["prompts"]
    ]
    seen: set[str] = set()
    for p in prompts:
        key = " ".join(p.text.lower().split())
        if not key:
            raise ValueError(f"{path}: a prompt is empty.")
        if key in seen:
            raise ValueError(f"{path}: duplicate prompt: {p.text!r}")
        seen.add(key)

    settings = raw.get("settings") or {}
    max_searches = int(settings.get("max_searches", 3))
    workers = int(settings.get("workers", 4))
    if not 1 <= max_searches <= 10:
        raise ValueError(f"{path}: settings.max_searches must be 1-10 (each search is billed).")
    if not 1 <= workers <= 16:
        raise ValueError(f"{path}: settings.workers must be 1-16.")

    brand = _entity(raw["brand"], True)
    competitors = [_entity(c, False) for c in raw.get("competitors") or []]
    names = [e.name.lower() for e in (brand, *competitors)]
    if len(names) != len(set(names)):
        raise ValueError(f"{path}: the brand and competitors need distinct names.")
    return TrackerConfig(
        brand=brand,
        competitors=competitors,
        prompts=prompts,
        max_searches=max_searches,
        workers=workers,
    )


def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def _owns(domain: str, owned: list[str]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in owned)


@dataclass
class Analysis:
    mentions: list[dict] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)


def analyze(answer: SearchAnswer, entities: list[Entity]) -> Analysis:
    """Find which entities an answer names (and in what order) and which it cites."""
    result = Analysis()
    cited = answer.cited_urls or answer.source_urls
    domains = [domain_of(u) for u in cited]
    result.citations = [{"url": u, "domain": d} for u, d in zip(cited, domains, strict=True) if d]

    first_seen: list[tuple[int, Entity]] = []
    for entity in entities:
        match = entity.pattern().search(answer.text)
        is_cited = any(_owns(d, entity.domains) for d in domains)
        if match or is_cited:
            first_seen.append((match.start() if match else len(answer.text) + 1, entity))
    first_seen.sort(key=lambda pair: pair[0])
    for position, (_, entity) in enumerate(first_seen, 1):
        result.mentions.append(
            {
                "entity": entity.name,
                "is_brand": entity.is_brand,
                "position": position,
                "cited": any(_owns(d, entity.domains) for d in domains),
            }
        )
    return result


def run_tracker(
    config: TrackerConfig,
    store: Store,
    llm: LLM | None = None,
    limit: int | None = None,
) -> int:
    """Ask every prompt, store the answers, and return the run id."""
    llm = llm or LLM()
    prompts = config.prompts[:limit] if limit else config.prompts
    run_id = store.start_run(llm.model, config.brand.name)
    totals = {
        "prompts": len(prompts),
        "errors": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "searches": 0,
    }

    def ask(prompt: Prompt) -> tuple[Prompt, SearchAnswer | None, str | None]:
        try:
            return prompt, llm.search_answer(prompt.text, SYSTEM, config.max_searches), None
        except LLMError as exc:
            return prompt, None, str(exc)

    with ThreadPoolExecutor(max_workers=max(1, config.workers)) as pool:
        futures = [pool.submit(ask, p) for p in prompts]
        for future in as_completed(futures):
            prompt, answer, error = future.result()
            if answer is None:
                totals["errors"] += 1
                log.error("prompt failed: %s: %s", prompt.text, error)
                store.add_answer(run_id, prompt.text, prompt.topic, None, error, [], [])
                continue
            totals["input_tokens"] += answer.input_tokens
            totals["output_tokens"] += answer.output_tokens
            totals["searches"] += answer.searches
            found = analyze(answer, config.entities)
            store.add_answer(
                run_id,
                prompt.text,
                prompt.topic,
                answer.text,
                None,
                found.mentions,
                found.citations,
            )
            log.info("answered: %s (%d mentions)", prompt.text, len(found.mentions))

    store.finish_run(run_id, **totals)
    if totals["errors"] == len(prompts):
        raise LLMError(f"All {len(prompts)} prompts failed in run {run_id}; see the answers table.")
    return run_id
