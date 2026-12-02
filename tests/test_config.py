"""Settings files, rule selection, severity overrides, limits and inline suppressions."""

from __future__ import annotations

import re

import pytest

from geo_gate import config
from geo_gate.checks import run_checks
from geo_gate.content import parse
from geo_gate.rules import BY_ID, RULES, expand, matches
from geo_gate.service import check_content

SHORT = "---\ntitle: Short\n---\n\nOne line of text.\n"


def ids(result):
    return {f["check"] for f in result["findings"]}


def test_defaults_when_no_file(tmp_path):
    (tmp_path / ".git").mkdir()  # stop the search at this fake repository root
    assert config.load(start=tmp_path) == config.DEFAULT


@pytest.mark.parametrize("name", ["geo-gate.toml", ".geo-gate.toml"])
def test_finds_a_settings_file_in_a_parent_folder(tmp_path, name):
    (tmp_path / ".git").mkdir()
    (tmp_path / name).write_text('ignore = ["geo"]\n', encoding="utf-8")
    nested = tmp_path / "content" / "blog"
    nested.mkdir(parents=True)
    settings = config.load(start=nested)
    assert settings.source.endswith(name)
    assert {"geo.answer_first", "geo.unsourced_stats"} <= settings.ignore


def test_reads_tool_table_from_pyproject(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[tool.geo-gate]\nmin-score = 80\n[tool.geo-gate.severity]\n"seo.h1" = "warning"\n',
        encoding="utf-8",
    )
    settings = config.load(start=tmp_path)
    assert settings.min_score == 80 and settings.severity["seo.h1"] == "warn"


def test_pyproject_without_the_table_is_skipped(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    assert config.load(start=tmp_path) is config.DEFAULT


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('ignroe = ["geo"]', "unknown setting"),
        ('ignore = ["seo.tilte"]', "matches no rule"),
        ('ignore = "geo"', "list of strings"),
        ('[severity]\n"seo.h1" = "fatal"', "not a severity"),
        ('severity = "error"', "must be a table"),
        ("[limits]\ntitle-length = [60, 30]", "min <= max"),
        ("[limits]\nmin-words = 0", "at least 1"),
        ("[limits]\nmax-words = 10", "unknown limit"),
        ('fail-on = "info"', "fail-on"),
        ("min-score = 101", "0 to 100"),
        ("min-score = true", "0 to 100"),
        ("not toml at all [", "not valid TOML"),
    ],
)
def test_invalid_settings_are_errors(tmp_path, text, message):
    path = tmp_path / "geo-gate.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(config.ConfigError, match=re.escape(message)):
        config.load(path)


def test_missing_explicit_file(tmp_path):
    with pytest.raises(config.ConfigError, match="does not exist"):
        config.load(tmp_path / "nope.toml")


def test_selectors():
    assert matches("geo", "geo.answer_first") and matches("geo.*", "geo.answer_first")
    assert matches("seo.h1", "seo.h1") and not matches("seo.h", "seo.h1")
    assert set(expand("claims")) == {r.id for r in RULES if r.area == "Claims"}
    assert expand("nothing") == []


def test_ignore_and_severity_change_the_result():
    baseline = check_content(content=SHORT)
    assert "content.length" in ids(baseline)

    settings = config.parse(
        {"ignore": ["content.length"], "severity": {"schema.missing": "error", "seo.slug": "off"}}
    )
    result = check_content(content=SHORT, settings=settings)
    assert "content.length" not in ids(result)
    assert result["suppressed"] >= 1
    missing = next(f for f in result["findings"] if f["check"] == "schema.missing")
    assert missing["severity"] == "error" and result["passed"] is False


def test_limits_move_thresholds():
    doc = parse("---\ntitle: A title of exactly thirty-five chars\n---\n\n" + "word " * 120)
    default = {f.check for f in run_checks(doc).findings}
    assert "content.length" in default and "seo.title_length" not in default
    tight = config.parse({"limits": {"min-words": 100, "title-length": [10, 20]}})
    findings = run_checks(doc, tight).findings
    assert "content.length" not in {f.check for f in findings}
    title = next(f for f in findings if f.check == "seo.title_length")
    assert "10-20" in title.message


def test_inline_ignore_comment():
    text = SHORT + "\n<!-- geo-gate-ignore: content.length, schema -->\n"
    result = check_content(content=text)
    assert not ids(result) & {"content.length", "schema.missing"}
    assert result["suppressed"] == 2


def test_unknown_name_in_ignore_comment_is_reported():
    result = check_content(content=SHORT + "\n<!-- geo-gate-ignore: content.lenght -->\n")
    problem = next(f for f in result["findings"] if f["check"] == "suppress.unknown")
    assert "content.lenght" in problem["message"] and problem["line"] == 7


def test_settings_apply_to_claim_findings_too():
    class FakeLLM:
        model = "m"

        def json(self, *args, **kwargs):
            return {
                "claims": [
                    {
                        "quote": "One line of text",
                        "kind": "statistic",
                        "risk": "high",
                        "issue": "i",
                        "suggestion": "s",
                    },
                    {
                        "quote": "One line",
                        "kind": "superlative",
                        "risk": "low",
                        "issue": "i",
                        "suggestion": "s",
                    },
                ],
                "summary": "two claims",
            }

    settings = config.parse({"ignore": ["claims.superlative"]})
    result = check_content(content=SHORT, use_llm=True, llm=FakeLLM(), settings=settings)
    assert "claims.statistic" in ids(result) and "claims.superlative" not in ids(result)


def test_every_emitted_rule_is_registered(root):
    """A check that reports an unregistered id would dodge config, SARIF and the docs."""
    seen = set()
    for path in [root / "examples" / "bad-draft.md", root / "content" / "sovereign-ai-guide.md"]:
        seen |= ids(check_content(content=path.read_text(encoding="utf-8")))
    html = "<html><head><title>x</title></head><body><h1>a</h1><h1>b</h1><a href='#'>here</a>"
    seen |= ids(check_content(content=html, fmt="html"))
    assert seen and seen <= set(BY_ID), seen - set(BY_ID)


def test_readme_rule_table_matches_the_registry(root):
    readme = (root / "README.md").read_text(encoding="utf-8")
    table = readme.split("## The rules", 1)[1].split("\n## ", 1)[0]
    documented = set(re.findall(r"`((?:seo|content|links|a11y|schema|geo|suppress)\.\w+)`", table))
    registered = {r.id for r in RULES if r.area != "Claims"}
    assert documented == registered, {
        "missing from README": registered - documented,
        "not in the code": documented - registered,
    }
