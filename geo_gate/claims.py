"""LLM review of the claims in a draft: what a careful editor or legal reviewer flags."""

from __future__ import annotations

import re

from .checks import ERROR, INFO, WARN, Finding, line_of_text
from .content import Document
from .llm import LLM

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
                        "enum": ["statistic", "customer_result", "comparison", "superlative",
                                 "security_compliance", "capability", "other"],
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


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", text)).strip(" \"'.")


def review_claims(doc: Document, llm: LLM | None = None) -> tuple[list[Finding], str]:
    """Return claim findings plus the reviewer's one-paragraph summary."""
    llm = llm or LLM()
    body = doc.text
    if len(body) > MAX_CHARS:
        raise ValueError(
            f"Draft is {len(body):,} characters; the claim review accepts up to {MAX_CHARS:,}. "
            "Split it into sections and review each one."
        )
    prompt = f"Title: {doc.title}\n\n<draft>\n{body}\n</draft>"
    result = llm.json(SYSTEM, prompt, SCHEMA, effort="medium")
    findings = []
    haystack = _norm(body)
    for claim in result.get("claims", []):
        quote = claim["quote"].strip()
        # Drop anything the model did not actually quote from the draft.
        if not quote or _norm(quote)[:60] not in haystack:
            continue
        findings.append(Finding(
            check=f"claims.{claim['kind']}",
            severity=_SEVERITY.get(claim["risk"], WARN),
            message=f"\"{quote}\" - {claim['issue']}",
            fix=claim["suggestion"],
            line=line_of_text(doc, quote),
        ))
    return findings, result.get("summary", "")
