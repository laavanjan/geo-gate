from datetime import date

import pytest

from geo_gate import ga4
from geo_gate.llm import LLMError, SearchAnswer
from geo_gate.report import build_report, to_html, to_markdown
from geo_gate.store import Store
from geo_gate.visibility import Entity, Prompt, TrackerConfig, analyze, load_config, run_tracker

BRAND = Entity("H2O.ai", ["h2oGPTe"], ["h2o.ai"], is_brand=True)
DR = Entity("DataRobot", [], ["datarobot.com"])
DB = Entity("Databricks", ["Mosaic AI"], ["databricks.com"])


def test_repo_config_loads(root):
    cfg = load_config(root / "config" / "tracker.yaml")
    assert cfg.brand.name == "H2O.ai" and len(cfg.prompts) >= 20
    assert all(p.text for p in cfg.prompts)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("prompts: [a]", "needs a 'brand'"),
        ("brand: {name: B}\nprompts: [a, ' A ']", "duplicate prompt"),
        ("brand: {name: B}\nprompts: ['']", "empty"),
        ("brand: {name: B}\nprompts: [a]\nsettings: {max_searches: 50}", "max_searches"),
        ("brand: {name: B}\nprompts: [a]\nsettings: {workers: 0}", "workers"),
        ("brand: {name: B}\ncompetitors: [{name: b}]\nprompts: [a]", "distinct names"),
        ("brand: {aliases: [x]}\nprompts: [a]", "needs a 'name'"),
    ],
)
def test_config_validation(tmp_path, body, message):
    path = tmp_path / "t.yaml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_analyze_order_and_citations():
    answer = SearchAnswer(
        text="Options include DataRobot, Mosaic AI and h2oGPTe from H2O.ai.",
        cited_urls=["https://www.h2o.ai/platform", "https://docs.databricks.com/x"],
    )
    found = analyze(answer, [BRAND, DR, DB])
    by = {m["entity"]: m for m in found.mentions}
    assert [m["entity"] for m in found.mentions] == ["DataRobot", "Databricks", "H2O.ai"]
    assert by["H2O.ai"]["cited"] and by["Databricks"]["cited"] and not by["DataRobot"]["cited"]
    assert {c["domain"] for c in found.citations} == {"h2o.ai", "docs.databricks.com"}


def test_alias_needs_word_boundary():
    found = analyze(SearchAnswer(text="The DataRobots are coming"), [DR])
    assert found.mentions == []


class FakeLLM:
    model = "claude-opus-5-5"

    def __init__(self, answers):
        self.answers = answers

    def search_answer(self, question, system, max_searches=3):
        value = self.answers[question]
        if isinstance(value, Exception):
            raise value
        return value


def make_store(answers_by_run):
    store = Store(":memory:")
    cfg = TrackerConfig(
        brand=BRAND,
        competitors=[DR, DB],
        prompts=[Prompt("q1", "agents"), Prompt("q2", "agents"), Prompt("q3", "rag")],
        workers=1,
    )
    for answers in answers_by_run:
        run_tracker(cfg, store, llm=FakeLLM(answers))
    return store


def test_run_and_report_end_to_end():
    run1 = {
        "q1": SearchAnswer(text="DataRobot only", searches=1),
        "q2": SearchAnswer(text="Databricks", searches=1),
        "q3": LLMError("boom"),
    }
    run2 = {
        "q1": SearchAnswer(
            text="H2O.ai and DataRobot",
            cited_urls=["https://h2o.ai/a"],
            input_tokens=1000,
            output_tokens=500,
            searches=2,
        ),
        "q2": SearchAnswer(text="Databricks and DataRobot", searches=1),
        "q3": SearchAnswer(text="h2oGPTe", searches=1),
    }
    store = make_store([run1, run2])
    store.upsert_ga4(
        [
            {
                "date": "2026-11-20",
                "page_path": "/blog/a",
                "source": "chatgpt.com",
                "sessions": 30,
                "engaged_sessions": 20,
                "key_events": 2,
            },
            {"date": "2026-11-21", "page_path": "/blog/a", "source": "google", "sessions": 70},
            {
                "date": "2026-11-12",
                "page_path": "/blog/a",
                "source": "perplexity.ai",
                "sessions": 10,
            },
        ]
    )
    data = build_report(store, today=date(2026, 11, 28))
    v = data["visibility"]
    assert v["brand"] == "H2O.ai"
    assert v["answered"] == 3
    assert v["brand_rate"] == 66.7
    assert v["brand_change"] is None  # brand absent from run 1
    dr = next(s for s in v["share"] if s["entity"] == "DataRobot")
    assert dr["change"] == round(66.7 - 50.0, 1)
    assert (
        v["gaps"] == [{"prompt": "q2", "competitors": "Databricks, DataRobot"}]
        or v["gaps"][0]["prompt"] == "q2"
    )
    assert v["cost_usd"] > 0
    t = data["traffic"]
    assert t["current"]["ai_sessions"] == 30 and t["current"]["sessions"] == 100
    assert t["previous"]["ai_sessions"] == 10

    md = to_markdown(data)
    assert "66.7%" in md and "chatgpt.com" in md
    assert v["small_sample"] and "only 3 answers" in md and "33 points" in md
    html = to_html(data)
    assert html.startswith("<!doctype html>") and "H2O.ai" in html
    assert "Small sample" in html


def test_all_failures_raise():
    store = Store(":memory:")
    cfg = TrackerConfig(brand=BRAND, competitors=[], prompts=[Prompt("q1")], workers=1)
    try:
        run_tracker(cfg, store, llm=FakeLLM({"q1": LLMError("down")}))
    except LLMError:
        pass
    else:
        raise AssertionError("expected LLMError")


def test_empty_report_renders():
    data = build_report(Store(":memory:"))
    assert "No tracker runs yet" in to_markdown(data)
    assert "No GA4 data" in to_html(data)
    assert "Note:" not in to_html(data) and "<nav>" not in to_html(data)


def test_notice_and_navigation():
    data = build_report(Store(":memory:"), notice="Sample <data> only")
    data["home"] = "./"
    page = to_html(data)
    assert "Sample &lt;data&gt; only" in page  # escaped
    assert "<a href='./'>" in page and "Try the checker</a>" in page
    assert "> **Note:** Sample <data> only" in to_markdown(data)


def test_ga4_csv_export(tmp_path):
    csv_text = (
        "# ----------------------------------------\n# Explorations\n#\n"
        "Date,Landing page,Session source,Sessions,Engaged sessions,Key events\n"
        '20261120,/blog/a,chatgpt.com,"1,200",800,5\n'
        "20261120,/blog/b,google,10,5,0\n\nTotals,,,,\n"
    )
    path = tmp_path / "ga4.csv"
    path.write_text(csv_text, encoding="utf-8")
    rows = list(ga4.read_csv(path))
    assert rows[0] == {
        "date": "2026-11-20",
        "page_path": "/blog/a",
        "source": "chatgpt.com",
        "sessions": 1200,
        "engaged_sessions": 800,
        "key_events": 5,
    }
    assert len(rows) == 2
    assert ga4.is_ai_source("chatgpt.com / referral") and not ga4.is_ai_source("google")


def test_ga4_csv_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("Foo,Bar\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no column for 'date'"):
        list(ga4.read_csv(path))
