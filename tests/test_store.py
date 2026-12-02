import json
import sqlite3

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
    with pytest.raises(KeyError):  # a mention without "cited" fails half way through
        store.add_answer(
            run_id,
            "q",
            "t",
            "a",
            None,
            mentions=[{"entity": "X", "is_brand": 0, "position": 1}],  # no "cited"
            citations=[],
        )
    assert store.query("SELECT COUNT(*) AS n FROM answers")[0]["n"] == 0


def test_log_check(store):
    store.log_check(
        {
            "title": "T",
            "score": 80,
            "passed": True,
            "errors": 0,
            "warnings": 4,
            "findings": [{"check": "seo.title"}],
        }
    )
    row = store.query("SELECT * FROM content_checks")[0]
    assert row["passed"] == 1 and json.loads(row["findings"]) == [{"check": "seo.title"}]


# --------------------------------------------------------------------------- migrations


def test_new_database_is_at_the_latest_schema(store):
    from geo_gate.store import SCHEMA_VERSION

    assert store.version == SCHEMA_VERSION
    columns = {r["name"] for r in store.query("PRAGMA table_info(content_checks)")}
    assert "source" in columns


def test_pre_versioning_database_upgrades_in_place(tmp_path):
    """A v0 file (made before versioning) gets the v2 column and keeps its rows."""
    import sqlite3

    from geo_gate.store import SCHEMA_V1, SCHEMA_VERSION

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_V1)
    conn.execute("INSERT INTO content_checks (checked_at, title) VALUES ('2026-11-01', 'old')")
    conn.commit()
    conn.close()

    store = Store(path)
    try:
        assert store.version == SCHEMA_VERSION
        assert store.query("SELECT title, source FROM content_checks") == [
            {"title": "old", "source": None}
        ]
        store.log_check({"title": "new", "score": 90, "passed": True}, source="a.md")
        assert store.query("SELECT source FROM content_checks WHERE title = 'new'") == [
            {"source": "a.md"}
        ]
    finally:
        store.close()


def test_failed_migration_leaves_the_file_untouched(tmp_path, monkeypatch):
    import geo_gate.store as store_module

    path = tmp_path / "geo.db"
    Store(path).close()
    monkeypatch.setattr(
        store_module, "MIGRATIONS", (*store_module.MIGRATIONS, "CREATE TABLE t (x); NOT SQL")
    )
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", len(store_module.MIGRATIONS))
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    reopened = sqlite3.connect(path)
    try:
        assert reopened.execute("PRAGMA user_version").fetchone()[0] == 2
        tables = {r[0] for r in reopened.execute("SELECT name FROM sqlite_master")}
        assert "t" not in tables
    finally:
        reopened.close()


def test_refuses_a_database_from_a_newer_version(tmp_path):
    from geo_gate.store import SchemaError

    path = tmp_path / "future.db"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 99")
    conn.close()
    with pytest.raises(SchemaError, match="newer than this geo-gate"):
        Store(path)
