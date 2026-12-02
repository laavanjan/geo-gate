"""MCP server so Claude Code, Claude Desktop or any MCP client can use geo-gate as tools.

Run with ``geo-gate mcp`` (stdio). Checks use the project's settings file
(``geo-gate.toml`` or ``[tool.geo-gate]``), found from ``GEO_GATE_ROOT`` upwards.
"""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import config
from .service import check_content

DB = os.environ.get("GEO_GATE_DB", "data/geo_gate.db")
ROOT = Path(os.environ.get("GEO_GATE_ROOT", ".")).resolve()

server = MCPServer(
    name="geo-gate",
    instructions=(
        "Pre-publish checks for marketing content (SEO, structured data, GEO readiness, "
        "risky claims) and the weekly AI-search visibility report. Run check_draft before "
        "suggesting a draft is ready to publish, and fix every error it reports."
    ),
)


@server.tool()
def check_draft(content: str, format: str = "markdown", review_claims: bool = False) -> dict:
    """Check a draft passed as text. format is "markdown" or "html".

    review_claims=True also asks Claude to flag unsupported statistics, comparisons
    and superlatives (needs ANTHROPIC_API_KEY; costs a few cents).
    """
    return check_content(
        content=content, fmt=format, use_llm=review_claims, settings=config.load(start=ROOT)
    )


@server.tool()
def check_file(path: str, review_claims: bool = False) -> dict:
    """Check a Markdown or HTML file inside the project folder."""
    target = (ROOT / path).resolve()
    if not target.is_relative_to(ROOT):
        raise ValueError("Only files inside the project folder can be checked.")
    fmt = "html" if target.suffix.lower() in (".html", ".htm") else "markdown"
    return check_content(
        content=target.read_text(encoding="utf-8"),
        fmt=fmt,
        use_llm=review_claims,
        settings=config.load(start=target.parent),
    )


@server.tool()
def check_url(url: str, review_claims: bool = False) -> dict:
    """Check a live public web page."""
    return check_content(url=url, use_llm=review_claims, settings=config.load(start=ROOT))


@server.tool()
def weekly_report() -> str:
    """Return the latest GEO weekly report (AI-search share of voice and GA4 AI traffic)
    as Markdown."""
    from .report import build_report, to_markdown
    from .store import Store

    store = Store(DB)
    try:
        return to_markdown(build_report(store))
    finally:
        store.close()


@server.tool()
def visibility_gaps(limit: int = 10) -> list[dict]:
    """Buyer questions from the latest tracker run where competitors were named and the
    brand was not: the best candidates for new or updated content."""
    from .report import build_report
    from .store import Store

    store = Store(DB)
    try:
        visibility = build_report(store)["visibility"]
    finally:
        store.close()
    gaps: list[dict] = (visibility or {}).get("gaps", [])
    return gaps[:limit]


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
