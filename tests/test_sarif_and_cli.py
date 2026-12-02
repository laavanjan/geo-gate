"""SARIF output and the newer CLI commands: folders, rules, settings, --version, eval."""

from __future__ import annotations

import json

import pytest

from geo_gate import __version__, cli
from geo_gate.rules import RULES
from geo_gate.sarif import to_sarif


def test_sarif_structure(root, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(root)
    out = tmp_path / "out" / "geo.sarif"
    code = cli.main(["check", "examples/bad-draft.md", "--format", "sarif", "-o", str(out)])
    assert code == 1
    sarif = json.loads(out.read_text(encoding="utf-8"))
    assert sarif["version"] == "2.1.0"
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["version"] == __version__
    assert len(run["tool"]["driver"]["rules"]) == len(RULES)
    result = run["results"][0]
    location = result["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == "examples/bad-draft.md"
    assert location["region"]["startLine"] >= 1
    assert result["level"] in ("error", "warning", "note")
    assert run["tool"]["driver"]["rules"][result["ruleIndex"]]["id"] == result["ruleId"]
    assert "Wrote sarif" in capsys.readouterr().out


def test_sarif_for_urls_and_absolute_paths(tmp_path):
    finding = {"check": "seo.h1", "severity": "error", "message": "m", "fix": "", "line": None}
    sarif = to_sarif(
        {
            "https://example.com/": {"findings": [finding]},
            str(tmp_path / "x.md"): {"findings": [dict(finding, check="claims.unknown_kind")]},
        }
    )
    uris = [
        r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        for r in sarif["runs"][0]["results"]
    ]
    assert uris[0] == "https://example.com/" and uris[1].startswith("file:")
    assert "ruleIndex" not in sarif["runs"][0]["results"][1]


def test_check_a_folder(tmp_path, capsys):
    (tmp_path / "blog").mkdir()
    (tmp_path / "blog" / "a.md").write_text("# A\n\nText.\n", encoding="utf-8")
    (tmp_path / "b.html").write_text("<html><title>B</title><h1>B</h1></html>", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    assert cli.main(["check", str(tmp_path), "--format", "json"]) == 1
    results = json.loads(capsys.readouterr().out)
    assert sorted(p.replace("\\", "/").rsplit("/", 1)[-1] for p in results) == ["a.md", "b.html"]


def test_settings_file_drives_the_exit_code(tmp_path, capsys):
    draft = tmp_path / "d.md"
    draft.write_text("---\ntitle: Short\n---\n\nText.\n", encoding="utf-8")
    loose = tmp_path / "loose.toml"
    loose.write_text('ignore = ["seo", "schema"]\n', encoding="utf-8")
    strict = tmp_path / "strict.toml"
    strict.write_text('ignore = ["seo", "schema"]\nfail-on = "warn"\n', encoding="utf-8")
    assert cli.main(["check", str(draft), "--settings", str(loose)]) == 0
    assert cli.main(["check", str(draft), "--settings", str(strict)]) == 1
    # A flag beats the file.
    assert cli.main(["check", str(draft), "--settings", str(strict), "--fail-on", "error"]) == 0
    bad = tmp_path / "bad.toml"
    bad.write_text("ignore = ['nope']", encoding="utf-8")
    assert cli.main(["check", str(draft), "--settings", str(bad)]) == 2
    assert "matches no rule" in capsys.readouterr().err


def test_rules_command(capsys):
    assert cli.main(["rules"]) == 0
    text = capsys.readouterr().out
    assert "seo.title_length" in text and "Search basics" in text
    assert cli.main(["rules", "--json"]) == 0
    rules = json.loads(capsys.readouterr().out)
    assert {r["id"] for r in rules} == {r.id for r in RULES}


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_:
        cli.main(["--version"])
    assert exit_.value.code == 0 and __version__ in capsys.readouterr().out


def test_check_needs_a_target(capsys):
    assert cli.main(["check"]) == 2


def test_eval_command_with_a_fake_reviewer(root, monkeypatch, capsys):
    import geo_gate.evaluation as evaluation
    from geo_gate.claims import Claim

    def perfect(doc):  # returns exactly the labels of whichever case it is given
        for case in evaluation.load_cases(root / "evals" / "claims.yaml"):
            if case.draft.splitlines()[0].lstrip("# ") == doc.title:
                return [Claim(e.quote, e.kind, e.risk, "", "") for e in case.expected]
        raise AssertionError(doc.title)

    monkeypatch.setattr(evaluation, "_default_reviewer", perfect)
    cases = str(root / "evals" / "claims.yaml")
    assert cli.main(["eval", "--cases", cases, "--min-f1", "0.99"]) == 0
    assert "F1 1.00" in capsys.readouterr().out
    assert cli.main(["eval", "--cases", cases, "--json", "--limit", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["f1"] == 1.0

    monkeypatch.setattr(evaluation, "_default_reviewer", lambda doc: [])
    assert cli.main(["eval", "--cases", cases, "--min-f1", "0.5"]) == 1
