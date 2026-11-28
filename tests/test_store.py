import json

import pytest

from geo_gate.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "nested" / "geo.db")  # parent folder is created on demand
    yield s
    s.close()


def test_ga4_upsert_replaces_existing_rows(store):
    row = {"date": "2026-11-20", "page_path": "/a", "source": "chatgpt.com", "sessions": 5}
    assert store.upsert_ga4([row]) == 1
    store.upsert_ga4([{**row, "sessions": 9, "key_events": 2}])
    rows = store.query("SELECT sessions, key_events FROM ga4_daily")
    assert rows == [{"sessions": 9, "key_events": 2}]


def test_finish_run_ignores_unknown_columns(store):
    run_id = store.start_run("claude-opus-5-5", "H2O.ai")
    store.finish_run(run_id, prompts=3, errors=1, bogus=99)
    run = store.latest_runs(1)[0]
    assert (run["prompts"], run["errors"], run["brand"]) == (3, 1, "H2O.ai")
    assert run["finished_at"]


def test_unfinished_runs_are_not_reported(store):
    store.start_run("m")
    assert store.latest_runs() == []


def test_failed_transaction_rolls_back(store):
    run_id = store.start_run("m")
    with pytest.raises(Exception):  # noqa: B017 - any DB error must roll back
        store.add_answer(run_id, "q", "t", "a", None,
                         mentions=[{"entity": "X", "is_brand": 0, "position": 1}],  # no "cited"
                         citations=[])
    assert store.query("SELECT COUNT(*) AS n FROM answers")[0]["n"] == 0


def test_log_check(store):
    store.log_check({"title": "T", "score": 80, "passed": True, "errors": 0, "warnings": 4,
                     "findings": [{"check": "seo.title"}]})
    row = store.query("SELECT * FROM content_checks")[0]
    assert row["passed"] == 1 and json.loads(row["findings"]) == [{"check": "seo.title"}]
