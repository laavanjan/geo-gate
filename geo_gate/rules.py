"""Every rule geo-gate can report, in one place.

The registry drives ``geo-gate rules``, config validation (a typo in a rule id is an
error, not a silent no-op), SARIF rule metadata, and a test that keeps the README's
rule table in sync with the code.
"""

from __future__ import annotations

from dataclasses import dataclass

ERROR, WARN, INFO = "error", "warn", "info"
SEVERITIES = (ERROR, WARN, INFO)
DOCS_URL = "https://github.com/laavanjan/geo-gate#the-rules"


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # the default; config can raise, lower or turn it off
    area: str
    summary: str


RULES: tuple[Rule, ...] = (
    # Search basics
    Rule("seo.title", ERROR, "Search basics", "The page has a title"),
    Rule("seo.title_length", WARN, "Search basics", "Title is 30-60 characters"),
    Rule("seo.description", ERROR, "Search basics", "The page has a meta description"),
    Rule("seo.description_length", WARN, "Search basics", "Description is 70-160 characters"),
    Rule("seo.h1", ERROR, "Search basics", "Exactly one H1"),
    Rule("seo.heading_order", WARN, "Search basics", "Headings don't skip levels"),
    Rule("seo.slug", WARN, "Search basics", "Slug is lowercase-with-hyphens"),
    Rule("seo.slug_length", WARN, "Search basics", "Slug is under 75 characters"),
    Rule("seo.canonical", WARN, "Search basics", "HTML pages have a full https canonical URL"),
    # Content
    Rule("content.length", WARN, "Content", "At least 300 words"),
    Rule("content.placeholder", ERROR, "Content", "No TODO, TBD, lorem ipsum or similar"),
    # Links
    Rule("links.empty", ERROR, "Links", "Every link has a target"),
    Rule("links.insecure", WARN, "Links", "Links use https"),
    Rule("links.no_text", WARN, "Links", "Every link has anchor text"),
    Rule("links.vague_text", WARN, "Links", "Anchor text says where the link goes"),
    Rule("links.no_internal", INFO, "Links", "At least one link to your own site"),
    # Accessibility
    Rule("a11y.image_alt", WARN, "Accessibility", "Images have alt text"),
    # Structured data
    Rule("schema.missing", WARN, "Structured data", "The page has JSON-LD"),
    Rule("schema.invalid_json", ERROR, "Structured data", "The JSON-LD parses"),
    Rule("schema.context", ERROR, "Structured data", "JSON-LD uses schema.org"),
    Rule("schema.type", ERROR, "Structured data", "Every JSON-LD node has an @type"),
    Rule(
        "schema.article_field",
        ERROR,
        "Structured data",
        "Articles have headline, datePublished and author",
    ),
    Rule("schema.headline_length", WARN, "Structured data", "headline is 110 characters or fewer"),
    Rule("schema.article_image", WARN, "Structured data", "Articles have an image"),
    Rule("schema.faq", ERROR, "Structured data", "FAQPage has questions"),
    # AI search
    Rule("geo.unsourced_stats", WARN, "AI search (GEO)", "Statistics link to a source"),
    Rule("geo.answer_first", INFO, "AI search (GEO)", "Opening paragraph is 80 words or fewer"),
    Rule(
        "geo.question_headings", INFO, "AI search (GEO)", "With 3+ sub-headings, one is a question"
    ),
    # Claim review (Claude). The default severity follows the risk the reviewer assigns.
    Rule("claims.statistic", WARN, "Claims", "Statistics need a source"),
    Rule("claims.customer_result", WARN, "Claims", "Customer results name the customer story"),
    Rule("claims.comparison", WARN, "Claims", "Comparisons with competitors are supported"),
    Rule("claims.superlative", WARN, "Claims", '"First", "only", "fastest" are supported'),
    Rule("claims.security_compliance", WARN, "Claims", "Security and compliance claims are exact"),
    Rule("claims.capability", WARN, "Claims", "Product capabilities are not overstated"),
    Rule("claims.other", WARN, "Claims", "Other claims an editor would question"),
    # Suppression comments
    Rule("suppress.unknown", WARN, "Config", "geo-gate-ignore comments name real rules"),
)

BY_ID: dict[str, Rule] = {r.id: r for r in RULES}


def matches(selector: str, rule_id: str) -> bool:
    """``selector`` is a rule id, an area prefix ("geo", "geo.") or a glob ("geo.*")."""
    selector = selector.strip().removesuffix("*").removesuffix(".")
    return rule_id == selector or rule_id.startswith(selector + ".")


def expand(selector: str) -> list[str]:
    """The rule ids a selector covers; empty when it covers none (usually a typo)."""
    return [r.id for r in RULES if matches(selector, r.id)]
