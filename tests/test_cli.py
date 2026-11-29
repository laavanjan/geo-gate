"""The geo-gate commands end to end, with the tracker's model call faked."""

from geo_gate import cli
from geo_gate.llm import SearchAnswer


def test_import_ga4_then_report_html(tmp_path, root, capsys):
    db = str(tmp_path / "g.db")
    assert cli.main(["import-ga4", str(root / "examples" / "ga4-sample.csv"), "--db", db]) == 0
    assert "Imported" in capsys.readouterr().out
    out = tmp_path / "r" / "report.html"
    assert cli.main(["report", "--db", db, "--format", "html", "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "Traffic from AI assistants" in page and "class='chart'" in page


def test_import_ga4_needs_exactly_one_source(tmp_path, capsys):
    assert cli.main(["import-ga4", "--db", str(tmp_path / "g.db")]) == 2
    assert "CSV file or --property" in capsys.readouterr().err


def test_import_ga4_reports_bad_csv(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("Foo\n1\n", encoding="utf-8")
    assert cli.main(["import-ga4", str(bad), "--db", str(tmp_path / "g.db")]) == 1
    assert "no column" in capsys.readouterr().err


def test_track_and_markdown_report(tmp_path, root, monkeypatch, capsys):
    class FakeLLM:
        model = "claude-opus-5-5"

        def search_answer(self, question, system, max_searches=3):
            return SearchAnswer(text="Teams often pick H2O.ai or DataRobot.", searches=1)

    monkeypatch.setattr("geo_gate.visibility.LLM", FakeLLM)
    db = str(tmp_path / "g.db")
    cfg = str(root / "config" / "tracker.yaml")
    assert cli.main(["track", "--config", cfg, "--db", db, "--limit", "2"]) == 0
    assert cli.main(["report", "--db", db]) == 0
    out = capsys.readouterr().out
    assert "Run 1 saved" in out and "100.0%" in out


def test_check_logs_to_db_and_fail_on_warn(tmp_path, root):
    db = tmp_path / "g.db"
    post = str(root / "content" / "sovereign-ai-guide.md")
    assert cli.main(["check", post, "--db", str(db)]) == 0
    assert db.exists()
    draft = tmp_path / "warn.md"
    draft.write_text("---\ntitle: Short\ndescription: " + "d" * 100 + "\n---\n\nText.\n",
                     encoding="utf-8")
    assert cli.main(["check", str(draft), "--fail-on", "warn"]) == 1


def test_min_score(root, capsys):
    bad = str(root / "examples" / "bad-draft.md")
    good = str(root / "content" / "sovereign-ai-guide.md")
    assert cli.main(["check", good, "--min-score", "95"]) == 0
    assert cli.main(["check", bad, "--min-score", "0"]) == 1  # still fails on errors
    assert "below --min-score" not in capsys.readouterr().out


def test_min_score_alone_can_fail(tmp_path, capsys):
    draft = tmp_path / "warn.md"
    draft.write_text("---\ntitle: Short\ndescription: " + "d" * 100 + "\n---\n\nText.\n",
                     encoding="utf-8")
    assert cli.main(["check", str(draft)]) == 0
    assert cli.main(["check", str(draft), "--min-score", "95"]) == 1
    assert "below --min-score 95" in capsys.readouterr().out


def test_check_missing_file_and_no_targets(capsys):
    assert cli.main(["check"]) == 2
    assert cli.main(["check", "does-not-exist.md"]) == 1
    assert "does-not-exist.md" in capsys.readouterr().err


def test_github_annotations(root, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    cli.main(["check", str(root / "examples" / "bad-draft.md")])
    out = capsys.readouterr().out
    assert "::error file=" in out and "::warning file=" in out
