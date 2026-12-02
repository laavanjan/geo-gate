"""Offline evaluation of the Claude claim review against hand-labelled drafts.

Prompt or model changes are judged by numbers, not by eye:

* **precision**: of the claims the reviewer flagged, how many a human flagged too;
* **recall**: of the claims a human flagged, how many the reviewer found;
* **kind accuracy** and **risk agreement** on the claims both flagged;
* **clean-draft false positives**: claims raised on drafts a human found nothing in.

A predicted claim matches a labelled one when one quote contains the other, or when
they share most of their words (the model may quote a little more or less). Matching is
one-to-one and greedy by overlap.

Run with ``geo-gate eval`` (needs a model; about $0.10-0.30 for the bundled cases).
``--min-f1`` turns it into a regression gate.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .claims import Claim, extract_claims
from .content import Document, parse

MATCH_OVERLAP = 0.6  # share of the shorter quote's words both quotes must have
_WORD = re.compile(r"[a-z0-9%]+")


@dataclass(frozen=True)
class Expected:
    quote: str
    kind: str
    risk: str


@dataclass(frozen=True)
class Case:
    id: str
    draft: str
    expected: tuple[Expected, ...]


@dataclass
class CaseResult:
    id: str
    expected: int
    predicted: int
    matched: int
    kind_correct: int
    risk_correct: int
    missed: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    seconds: float = 0.0
    error: str | None = None


@dataclass
class EvalReport:
    cases: list[CaseResult]

    def _sum(self, attr: str) -> int:
        return sum(int(getattr(c, attr)) for c in self.cases if c.error is None)

    @property
    def precision(self) -> float:
        predicted = self._sum("predicted")
        return self._sum("matched") / predicted if predicted else 1.0

    @property
    def recall(self) -> float:
        expected = self._sum("expected")
        return self._sum("matched") / expected if expected else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    @property
    def kind_accuracy(self) -> float:
        matched = self._sum("matched")
        return self._sum("kind_correct") / matched if matched else 0.0

    @property
    def risk_agreement(self) -> float:
        matched = self._sum("matched")
        return self._sum("risk_correct") / matched if matched else 0.0

    @property
    def clean_false_positives(self) -> int:
        return sum(c.predicted for c in self.cases if c.expected == 0 and c.error is None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "precision": round(self.precision, 3),
            "recall": round(self.recall, 3),
            "f1": round(self.f1, 3),
            "kind_accuracy": round(self.kind_accuracy, 3),
            "risk_agreement": round(self.risk_agreement, 3),
            "clean_false_positives": self.clean_false_positives,
            "errors": sum(1 for c in self.cases if c.error),
            "cases": [asdict(c) for c in self.cases],
        }


def load_cases(path: str | Path) -> list[Case]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    cases = []
    seen: set[str] = set()
    for item in raw.get("cases") or []:
        case_id = str(item["id"])
        if case_id in seen:
            raise ValueError(f"{path}: duplicate case id {case_id!r}")
        seen.add(case_id)
        expected = tuple(
            Expected(str(e["quote"]), str(e["kind"]), str(e["risk"]))
            for e in item.get("expected") or []
        )
        cases.append(Case(case_id, str(item["draft"]), expected))
    if not cases:
        raise ValueError(f"{path}: no cases")
    return cases


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def overlap(a: str, b: str) -> float:
    """How much two quotes agree, 0-1: containment counts as 1."""
    na, nb = " ".join(_words(a)), " ".join(_words(b))
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    wa, wb = Counter(_words(a)), Counter(_words(b))
    shared = sum((wa & wb).values())
    return shared / min(sum(wa.values()), sum(wb.values()))


def match(expected: tuple[Expected, ...], predicted: list[Claim]) -> list[tuple[int, int]]:
    """One-to-one (expected index, predicted index) pairs, best overlaps first."""
    pairs = sorted(
        (
            (overlap(e.quote, p.quote), i, j)
            for i, e in enumerate(expected)
            for j, p in enumerate(predicted)
        ),
        reverse=True,
    )
    used_e: set[int] = set()
    used_p: set[int] = set()
    out = []
    for score, i, j in pairs:
        if score < MATCH_OVERLAP:
            break
        if i in used_e or j in used_p:
            continue
        used_e.add(i)
        used_p.add(j)
        out.append((i, j))
    return out


Reviewer = Callable[[Document], list[Claim]]


def _default_reviewer(doc: Document) -> list[Claim]:
    return extract_claims(doc)[0]


def score_case(case: Case, predicted: list[Claim], seconds: float = 0.0) -> CaseResult:
    pairs = match(case.expected, predicted)
    hit_e = {i for i, _ in pairs}
    hit_p = {j for _, j in pairs}
    return CaseResult(
        id=case.id,
        expected=len(case.expected),
        predicted=len(predicted),
        matched=len(pairs),
        kind_correct=sum(case.expected[i].kind == predicted[j].kind for i, j in pairs),
        risk_correct=sum(case.expected[i].risk == predicted[j].risk for i, j in pairs),
        missed=[e.quote for i, e in enumerate(case.expected) if i not in hit_e],
        extra=[p.quote for j, p in enumerate(predicted) if j not in hit_p],
        seconds=round(seconds, 2),
    )


def run_eval(cases: list[Case], reviewer: Reviewer | None = None) -> EvalReport:
    from .llm import LLMError

    review = reviewer or _default_reviewer
    results = []
    for case in cases:
        started = time.perf_counter()
        try:
            predicted = review(parse(case.draft, "markdown"))
        except (LLMError, ValueError) as exc:
            results.append(CaseResult(case.id, len(case.expected), 0, 0, 0, 0, error=str(exc)))
            continue
        results.append(score_case(case, predicted, time.perf_counter() - started))
    return EvalReport(results)


def format_report(report: EvalReport) -> str:
    lines = [
        f"{'case':<28} {'expected':>8} {'found':>6} {'matched':>8}  seconds",
    ]
    for c in report.cases:
        if c.error:
            lines.append(f"{c.id:<28} ERROR {c.error}")
            continue
        lines.append(f"{c.id:<28} {c.expected:>8} {c.predicted:>6} {c.matched:>8}  {c.seconds:>7}")
        lines += [f"    missed: {q}" for q in c.missed]
        lines += [f"    extra:  {q}" for q in c.extra]
    lines += [
        "",
        f"precision {report.precision:.2f}   recall {report.recall:.2f}   F1 {report.f1:.2f}",
        f"kind accuracy {report.kind_accuracy:.2f}   risk agreement {report.risk_agreement:.2f}",
        f"claims raised on clean drafts: {report.clean_false_positives}",
    ]
    return "\n".join(lines)
