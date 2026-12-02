"""LLM review of the claims in a draft: what a careful editor or legal reviewer flags."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from .checks import ERROR, INFO, WARN, Finding, line_of_text
from .content import Document
from .llm import LLM

log = logging.getLogger(__name__)

SYSTEM = """You review B2B marketing drafts before they are published.
Find the factual claims a careful editor would question: statistics, customer results,
comparisons with competitors, superlatives ("the first", "the only", "the fastest"),
security or compliance claims, and product capabilities stated as fact.
For each claim, say what makes it risky and how to fix it, for example by adding a
source, naming the customer story, or softening the wording.
Only report claims that are actually in the text. Quote each one exactly.
Risk levels: high = could be false, misleading or a legal problem as written;
medium = needs a source or qualifier; low = fine but could be stronger.
If the draft has no risky claims, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "quote": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": [
                            "statistic",
                            "customer_result",
                            "comparison",
                            "superlative",
                            "security_compliance",
                            "capability",
                            "other",
                        ],
                    },
                    "risk": {"type": "string", "enum": ["high", "medium", "low"]},
                    "issue": {"type": "string"},
                    "suggestion": {"type": "string"},
                },
                "required": ["quote", "kind", "risk", "issue", "suggestion"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["claims", "summary"],
    "additionalProperties": False,
}

_SEVERITY = {"high": ERROR, "medium": WARN, "low": INFO}
MAX_CHARS = 60_000


# Curly quotes (U+2019, U+201C, U+201D) normalised to straight ones before matching.
_QUOTES = str.maketrans({0x2019: "'", 0x201C: '"', 0x201D: '"'})


def _norm(text: str) -> str:
    text = text.lower().translate(_QUOTES)
    return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", text)).strip(" \"'.")


@dataclass(frozen=True)
class Claim:
    quote: str
    kind: str
    risk: str
    issue: str
    suggestion: str


def extract_claims(doc: Document, llm: LLM | None = None) -> tuple[list[Claim], str]:
    """Ask the model for the draft's risky claims; keep only quotes really in the draft.

    Returns the claims plus the reviewer's one-paragraph summary. ``evaluation.py``
    scores this function against labelled drafts.
    """
    llm = llm or LLM()
    body = doc.text
    if len(body) > MAX_CHARS:
        raise ValueError(
            f"Draft is {len(body):,} characters; the claim review accepts up to {MAX_CHARS:,}. "
            "Split it into sections and review each one."
        )
    prompt = "\n".join([f"Title: {doc.title}", "", "<draft>", body, "</draft>"])
    result = llm.json(SYSTEM, prompt, SCHEMA, effort="medium")
    haystack = _norm(body)
    claims = []
    for raw in result.get("claims", []):
        quote = raw["quote"].strip()
        # Drop anything the model did not actually quote from the draft.
        if not quote or _norm(quote)[:60] not in haystack:
            log.info("dropped a claim whose quote is not in the draft: %r", quote[:80])
            continue
        claims.append(Claim(quote, raw["kind"], raw["risk"], raw["issue"], raw["suggestion"]))
    return claims, str(result.get("summary", ""))


def review_claims(doc: Document, llm: LLM | None = None) -> tuple[list[Finding], str]:
    """Return claim findings plus the reviewer's one-paragraph summary."""
    claims, summary = extract_claims(doc, llm)
    findings = [
        Finding(
            check=f"claims.{c.kind}",
            severity=_SEVERITY.get(c.risk, WARN),
            message=f'"{c.quote}" - {c.issue}',
            fix=c.suggestion,
            line=line_of_text(doc, c.quote),
        )
        for c in claims
    ]
    return findings, summary
