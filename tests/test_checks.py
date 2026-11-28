from geo_gate.checks import run_checks
from geo_gate.content import parse


def ids(report):
    return {f.check for f in report.findings}


def test_sample_post_passes(root):
    doc = parse((root / "content" / "sovereign-ai-guide.md").read_text(encoding="utf-8"))
    report = run_checks(doc)
    assert report.passed, [f.message for f in report.errors]
    assert report.score >= 90


def test_bad_draft_fails_with_expected_findings(root):
    doc = parse((root / "examples" / "bad-draft.md").read_text(encoding="utf-8"))
    report = run_checks(doc)
    assert not report.passed
    found = ids(report)
    for expected in [
        "seo.title_length", "seo.description", "seo.h1", "seo.heading_order",
        "content.placeholder", "content.length", "links.empty", "links.insecure",
        "links.vague_text", "a11y.image_alt", "schema.invalid_json", "geo.unsourced_stats",
    ]:
        assert expected in found, expected
    # errors sort first
    severities = [f.severity for f in report.findings]
    assert severities == sorted(severities, key={"error": 0, "warn": 1, "info": 2}.get)


def test_article_schema_requires_fields():
    md = ("---\ntitle: A title that is long enough to pass the check\n"
          "description: " + "d" * 100 + "\nschema:\n  \"@context\": https://schema.org\n"
          "  \"@type\": BlogPosting\n---\n\n" + "word " * 400)
    report = run_checks(parse(md))
    missing = {f.message for f in report.findings if f.check == "schema.article_field"}
    assert any("headline" in m for m in missing)
    assert any("author" in m for m in missing)


def test_wrong_context_and_graph():
    md = ('---\ntitle: x\nschema: \'{"@context": "https://example.org", "@graph": '
          '[{"@type": "FAQPage"}]}\'\n---\nbody')
    found = ids(run_checks(parse(md)))
    assert "schema.faq" in found


def test_slug_rules():
    found = ids(run_checks(parse("---\ntitle: x\nslug: My_Post Title\n---\nbody")))
    assert "seo.slug" in found
    assert "seo.slug" not in ids(run_checks(parse("---\ntitle: x\nslug: my-post\n---\nb")))


def test_html_canonical():
    no_canonical = "<html><head><title>t</title></head><body><h1>x</h1></body></html>"
    relative = no_canonical.replace("<title>", "<link rel='canonical' href='/p'><title>")
    absolute = no_canonical.replace("<title>",
                                    "<link rel='canonical' href='https://x.com/p'><title>")
    messages = [
        [f.message for f in run_checks(parse(page)).findings if f.check == "seo.canonical"]
        for page in (no_canonical, relative, absolute)
    ]
    assert messages[0] == ["No canonical URL."]
    assert "relative" in messages[1][0]
    assert messages[2] == []


def test_score_floor():
    report = run_checks(parse(""))
    assert 0 <= report.score <= 100
    assert not report.passed
