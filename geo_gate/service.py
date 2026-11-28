"""One entry point for checking content, shared by the CLI, MCP server and Lambda API."""

from __future__ import annotations

import logging

from .checks import Report, run_checks
from .content import parse
from .fetch import fetch

log = logging.getLogger(__name__)


def check_content(
    content: str | None = None,
    url: str | None = None,
    fmt: str | None = None,
    use_llm: bool = False,
    llm=None,
) -> dict:
    """Check a draft (``content``) or a live page (``url``) and return a JSON-ready report."""
    if bool(content) == bool(url):
        raise ValueError("Pass exactly one of 'content' or 'url'.")
    if url:
        content = fetch(url)
        fmt = "html"
    doc = parse(content or "", fmt)
    report: Report = run_checks(doc)
    summary = ""
    llm_error = None
    if use_llm:
        from .claims import review_claims
        from .llm import LLMError

        try:
            claim_findings, summary = review_claims(doc, llm)
            report.findings.extend(claim_findings)
            order = {"error": 0, "warn": 1, "info": 2}
            report.findings.sort(key=lambda f: order[f.severity])
        except (LLMError, ValueError) as exc:
            # The rule checks still stand; report the reviewer failure next to them.
            log.warning("claim review failed: %s", exc)
            llm_error = str(exc)
    result = report.to_dict()
    result["source"] = url or "inline"
    if use_llm:
        result["claim_review"] = {"summary": summary, "error": llm_error}
    return result
