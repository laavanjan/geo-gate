import datetime as dt

import pytest

from content_loop import web
from content_loop.gaps import analyze, missing_subtopics, outdated_facts
from content_loop.web import UnsafeUrl, html_to_page, markdown_to_page

COMP = """<html><head><title>T</title></head><body><nav>menu</nav>
<h1>Vector Databases</h1><p>A vector database stores embeddings for similarity search.</p>
<h2>Pricing comparison</h2><table><tr><td>x</td></tr></table>
<h2>How indexing works</h2><ul><li>HNSW</li></ul><pre>pip install qdrant-client</pre>
<script>evil()</script><footer>f</footer></body></html>"""

OURS = (
    "# Vector Databases\n\n"
    + "Long dense prose about storing things. " * 20
    + "\n\n## Overview\n\nText.\n"
)


def test_html_cleaning():
    p = html_to_page(COMP, "https://c.example/a")
    assert p.title == "Vector Databases"
    assert [(h.level, h.text) for h in p.headings][:2] == [
        (1, "Vector Databases"),
        (2, "Pricing comparison"),
    ]
    assert p.has_table and p.has_code and p.list_count == 1
    assert "evil" not in p.markdown and "menu" not in p.markdown
    assert "## How indexing works" in p.markdown


def test_gap_analysis():
    comps = [html_to_page(COMP, f"https://c{i}.example") for i in range(3)]
    ours = markdown_to_page(OURS, "/a")
    report = analyze(ours, comps, dt.date(2026, 6, 1))
    assert "Pricing comparison" in report.missing_subtopics
    assert "How indexing works" in report.missing_subtopics
    assert any("table" in f for f in report.format_mismatches)
    assert any("code" in f for f in report.format_mismatches)


def test_covered_subtopic_not_reported():
    comps = [html_to_page(COMP, f"https://c{i}.example") for i in range(3)]
    ours = markdown_to_page("# V\n\n## Pricing comparison of tools\n\ntext\n", "/a")
    assert "Pricing comparison" not in missing_subtopics(ours, comps)


def test_outdated_facts():
    page = markdown_to_page(
        "# T\n\nIn 2021, 63% of teams used it.\n\nThe best tools in 2022 are listed.\n\n"
        "This API is deprecated.\n\nCopyright 2026 and growth of 40% in 2026.\n",
        "/a",
    )
    found = outdated_facts(page, dt.date(2026, 6, 1))
    reasons = {o.reason.split()[0] for o in found}
    assert len(found) == 3 and "statistic" in reasons
    assert not any("2026" in o.text for o in found)


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://x.com", "http://127.0.0.1/", "http://localhost/"]
)
def test_ssrf_blocked(url):
    with pytest.raises(UnsafeUrl):
        web.check_public_url(url)


def test_scrape_skips_failures():
    def fetcher(url):
        if "bad" in url:
            raise OSError("down")
        return COMP

    pages = web.scrape(["https://good.example", "https://bad.example"], fetcher)
    assert [p.url for p in pages] == ["https://good.example"]
