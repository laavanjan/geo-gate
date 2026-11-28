import pytest

from geo_gate.content import parse

MD = """---
title: A Practical Guide to Testing LLM Apps Today
description: How to test LLM applications.
schema:
  "@context": https://schema.org
  "@type": BlogPosting
---

Intro paragraph with a [link](/docs) and ![chart](img.png).

## Section one

```python
# not a heading
print("[not a link](x)")
```

### Sub

<script type="application/ld+json">{"@type": "FAQPage"}</script>
"""


def test_markdown_front_matter_and_structure():
    doc = parse(MD)
    assert doc.source_format == "markdown"
    assert doc.title.startswith("A Practical Guide")
    assert doc.description == "How to test LLM applications."
    assert doc.h1_count == 1  # front-matter title only
    assert doc.headings == [(2, "Section one"), (3, "Sub")]  # code comment ignored
    assert [ln.href for ln in doc.links] == ["/docs"]
    assert doc.images[0].alt == "chart"
    assert len(doc.jsonld_raw) == 2
    assert doc.paragraphs[0].startswith("Intro paragraph")
    assert "not a link" not in doc.text


def test_markdown_body_h1_counts_twice_with_title():
    doc = parse("---\ntitle: T\n---\n# T again\n\ntext")
    assert doc.h1_count == 2


def test_markdown_without_front_matter_uses_first_h1():
    doc = parse("# Hello world\n\nBody text here.")
    assert doc.title == "Hello world"
    assert doc.h1_count == 1


def test_bad_front_matter_raises():
    with pytest.raises(ValueError):
        parse("---\ntitle: [unclosed\n---\nbody")


def test_html_parse():
    html = """<!doctype html><html><head><title>Page title here</title>
    <meta name="description" content="Desc">
    <link rel="canonical" href="https://example.com/p">
    <script type="application/ld+json">{"@type":"Article"}</script>
    <style>h1{color:red}</style></head>
    <body><h1>Main</h1><p>First <a href="https://x.com">X site</a> para.</p>
    <img src="a.png"><h2>Next</h2><script>var h1 = 1;</script></body></html>"""
    doc = parse(html)
    assert doc.source_format == "html"
    assert doc.title == "Page title here"
    assert doc.description == "Desc"
    assert doc.canonical == "https://example.com/p"
    assert doc.headings == [(1, "Main"), (2, "Next")]
    assert doc.links[0].text == "X site"
    assert doc.images[0].alt == ""
    assert doc.jsonld_raw == ['{"@type":"Article"}']
    assert "var h1" not in doc.text and "color" not in doc.text


def test_placeholder_and_decorative_images():
    doc = parse(
        "<html><body>"
        '<img alt="">'                                  # placeholder: no address at all
        '<img data-delayed-url="https://x/a.png">'      # lazy-loaded: real address, no alt
        '<img src="b.png" alt="">'                      # decorative by design
        '<img src="c.png" role="presentation">'         # decorative by role
        '<img src="d.png" aria-hidden="true">'          # hidden from screen readers
        '<img src="e.png" alt="Chart of results">'      # described
        '<img src="f.png">'                             # missing alt: the real problem
        "</body></html>"
    )
    images = {img.src: img for img in doc.images}
    assert set(images) == {"https://x/a.png", "b.png", "c.png", "d.png", "e.png", "f.png"}
    assert [s for s, img in images.items() if img.decorative] == ["b.png", "c.png", "d.png"]


def test_image_alt_check_ignores_placeholders_and_decorative_images():
    from geo_gate.checks import run_checks

    page = ('<html><body><img><img alt=""><img src="x.png" alt="">'
            '<img src="y.png"></body></html>')
    [finding] = [f for f in run_checks(parse(page)).findings if f.check == "a11y.image_alt"]
    assert finding.message == "1 image(s) have no alt text: y.png"


def test_html_icon_links_use_accessible_names():
    doc = parse('<html><body><a href="/gh" aria-label="GitHub"><svg></svg></a>'
                '<a href="/x"><img src="x.png" alt="X profile"></a><a href="/e"></a></body></html>')
    assert [ln.text for ln in doc.links] == ["GitHub", "X profile", ""]
