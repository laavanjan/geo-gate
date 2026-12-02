"""Property-based tests: the parser and checks hold up on arbitrary input.

The public API accepts any text from anyone, so "it never crashes" and "line numbers
always point inside the draft" have to hold for inputs no one thought to write down.
"""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from geo_gate.checks import run_checks
from geo_gate.content import parse
from geo_gate.rules import BY_ID

# Markdown-ish building blocks, so generated drafts reach the interesting code paths.
_PIECES = st.sampled_from(
    [
        "# ",
        "## ",
        "#### ",
        "\n",
        "\n\n",
        "---\n",
        "title: x\n",
        "slug: A_b\n",
        "[a](",
        ")",
        "[click here](http://x.io)",
        "![](",
        "<img src='a.png'>",
        "<a href='#'>x</a>",
        "**",
        "`",
        "```\n",
        "TODO ",
        "90% ",
        "10x ",
        "?",
        "<!-- geo-gate-ignore: content.length -->",
        '<script type="application/ld+json">{"@type": "BlogPosting"}</script>',
        "{",
        "}",
        "|---|",
        "> ",
        "- ",
        "1. ",
        "&amp;",
        "é",
        chr(0x2019),  # curly apostrophe
        "\t",
        "\r\n",
    ]
)
_DRAFTS = st.one_of(
    st.text(max_size=400),
    st.lists(st.one_of(_PIECES, st.text(max_size=12)), max_size=60).map("".join),
)
_HTML = st.lists(
    st.one_of(
        st.sampled_from(
            [
                "<html>",
                "<head>",
                "<title>",
                "</title>",
                "<h1>",
                "</h1>",
                "<h3>",
                "</h3>",
                "<p>",
                "</p>",
                "<a href='http://e.io'>",
                "</a>",
                "<img src=x alt=''>",
                "<script>",
                "</script>",
                "<meta name=description content='d'>",
                "<link rel=canonical href='/x'>",
                "<svg>",
                "</svg>",
                "<!--",
                "-->",
            ]
        ),
        st.text(max_size=20),
    ),
    max_size=50,
).map("".join)

_FAST = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _check_invariants(source: str, fmt: str | None) -> None:
    try:
        doc = parse(source, fmt)
    except ValueError:
        return  # bad front matter is reported to the caller as a 400, by design
    report = run_checks(doc)
    lines = source.replace("\r\n", "\n").count("\n") + 1
    assert 0 <= report.score <= 100
    assert report.passed == (not report.errors)
    for finding in report.findings:
        assert finding.check in BY_ID
        assert finding.severity in ("error", "warn", "info")
        assert finding.line is None or 1 <= finding.line <= lines, (finding, lines)
    severities = [f.severity for f in report.findings]
    order = {"error": 0, "warn": 1, "info": 2}
    assert severities == sorted(severities, key=order.__getitem__)


@_FAST
@given(_DRAFTS)
def test_markdown_never_crashes_and_lines_stay_in_range(source):
    _check_invariants(source, "markdown")


@_FAST
@given(_HTML)
def test_html_never_crashes_and_lines_stay_in_range(source):
    _check_invariants(source, "html")


@_FAST
@given(st.text(max_size=300))
def test_format_detection_never_crashes(source):
    _check_invariants(source, None)


@_FAST
@given(st.lists(st.sampled_from(["word", "Word.", "it's", "x-y", "  ", "\n"]), max_size=80))
def test_word_count_is_stable_under_trailing_whitespace(words):
    text = "# T\n\n" + " ".join(words)
    assert parse(text).word_count == parse(text + "   \n\n").word_count
