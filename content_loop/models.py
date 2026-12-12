"""Plain data types shared by both agents."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Metrics:
    clicks: float = 0.0
    impressions: float = 0.0
    position: float = 0.0  # impressions-weighted average

    @property
    def ctr(self) -> float:
        return self.clicks / self.impressions if self.impressions else 0.0


@dataclass(frozen=True)
class QueryChange:
    query: str
    current: Metrics
    previous: Metrics

    @property
    def clicks_lost(self) -> float:
        return self.previous.clicks - self.current.clicks


@dataclass(frozen=True)
class DecayFinding:
    url: str
    kind: str  # "snippet_fatigue" or "staleness"
    current: Metrics
    previous: Metrics
    queries: tuple[QueryChange, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class Heading:
    level: int
    text: str


@dataclass
class Page:
    url: str
    title: str = ""
    markdown: str = ""
    headings: list[Heading] = field(default_factory=list)
    has_table: bool = False
    has_code: bool = False
    list_count: int = 0
    entities: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SerpResult:
    position: int
    title: str
    url: str
    snippet: str = ""


@dataclass(frozen=True)
class OutdatedFact:
    text: str
    reason: str


@dataclass(frozen=True)
class GapReport:
    missing_subtopics: tuple[str, ...] = ()
    outdated_facts: tuple[OutdatedFact, ...] = ()
    format_mismatches: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.missing_subtopics or self.outdated_facts or self.format_mismatches)


@dataclass(frozen=True)
class Edit:
    """One surgical change to a Markdown document."""

    kind: str  # "insert_after", "replace", "title", "meta_description"
    anchor: str  # heading text (insert_after) or exact old text (replace)
    new_text: str
    note: str = ""


@dataclass(frozen=True)
class LinkSuggestion:
    source_url: str
    target_url: str
    direction: str  # "outbound" (new -> existing) or "inbound" (existing -> new)
    anchor: str
    before: str
    after: str
    score: float
