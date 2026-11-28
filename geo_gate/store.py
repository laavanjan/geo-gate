"""SQLite storage for tracker runs, GA4 traffic and content-check history.

SQLite keeps the project free to run: locally it is a file, and on AWS the
Lambda copies the file from S3, updates it and writes it back (see aws/).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    model         TEXT,
    brand         TEXT,
    prompts      INTEGER DEFAULT 0,
    errors        INTEGER DEFAULT 0,
    input_tokens  INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    searches      INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS answers (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id   INTEGER NOT NULL REFERENCES runs(id),
    prompt   TEXT NOT NULL,
    topic    TEXT,
    answer   TEXT,
    error    TEXT
);
CREATE TABLE IF NOT EXISTS mentions (
    answer_id INTEGER NOT NULL REFERENCES answers(id),
    run_id    INTEGER NOT NULL REFERENCES runs(id),
    entity    TEXT NOT NULL,
    is_brand  INTEGER NOT NULL,
    position  INTEGER NOT NULL,
    cited     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS citations (
    answer_id INTEGER NOT NULL REFERENCES answers(id),
    run_id    INTEGER NOT NULL REFERENCES runs(id),
    url       TEXT NOT NULL,
    domain    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ga4_daily (
    date             TEXT NOT NULL,
    page_path        TEXT NOT NULL,
    source           TEXT NOT NULL,
    sessions         INTEGER NOT NULL DEFAULT 0,
    engaged_sessions INTEGER NOT NULL DEFAULT 0,
    key_events       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date, page_path, source)
);
CREATE TABLE IF NOT EXISTS content_checks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    title      TEXT,
    score      INTEGER,
    passed     INTEGER,
    errors     INTEGER,
    warnings   INTEGER,
    findings   TEXT
);
CREATE INDEX IF NOT EXISTS idx_mentions_run ON mentions(run_id, entity);
CREATE INDEX IF NOT EXISTS idx_citations_run ON citations(run_id, domain);
"""


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self):
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def query(self, sql: str, params: Iterable = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, tuple(params))]

    # ----------------------------------------------------------------- tracker runs

    def start_run(self, model: str, brand: str = "") -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO runs (started_at, model, brand) VALUES (?, ?, ?)",
                            (now(), model, brand))
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, **totals: int) -> None:
        allowed = {"prompts", "errors", "input_tokens", "output_tokens", "searches"}
        cols = {k: v for k, v in totals.items() if k in allowed}
        sets = ", ".join(f"{k} = ?" for k in cols)
        with self.tx() as c:
            c.execute(
                f"UPDATE runs SET finished_at = ?{', ' + sets if sets else ''} WHERE id = ?",
                (now(), *cols.values(), run_id),
            )

    def add_answer(
        self,
        run_id: int,
        prompt: str,
        topic: str,
        answer: str | None,
        error: str | None,
        mentions: list[dict],
        citations: list[dict],
    ) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO answers (run_id, prompt, topic, answer, error) VALUES (?,?,?,?,?)",
                (run_id, prompt, topic, answer, error),
            )
            answer_id = int(cur.lastrowid)
            c.executemany(
                "INSERT INTO mentions (answer_id, run_id, entity, is_brand, position, cited) "
                "VALUES (?,?,?,?,?,?)",
                [(answer_id, run_id, m["entity"], int(m["is_brand"]), m["position"],
                  int(m["cited"])) for m in mentions],
            )
            c.executemany(
                "INSERT INTO citations (answer_id, run_id, url, domain) VALUES (?,?,?,?)",
                [(answer_id, run_id, x["url"], x["domain"]) for x in citations],
            )
            return answer_id

    def latest_runs(self, n: int = 2) -> list[dict]:
        return self.query(
            "SELECT * FROM runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)
        )

    # ----------------------------------------------------------------- GA4

    def upsert_ga4(self, rows: Iterable[dict]) -> int:
        data = [
            (r["date"], r["page_path"], r["source"], int(r.get("sessions", 0)),
             int(r.get("engaged_sessions", 0)), int(r.get("key_events", 0)))
            for r in rows
        ]
        with self.tx() as c:
            c.executemany(
                "INSERT INTO ga4_daily (date, page_path, source, sessions, engaged_sessions, "
                "key_events) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(date, page_path, source) DO UPDATE SET "
                "sessions=excluded.sessions, engaged_sessions=excluded.engaged_sessions, "
                "key_events=excluded.key_events",
                data,
            )
        return len(data)

    # ----------------------------------------------------------------- content checks

    def log_check(self, report: dict) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO content_checks (checked_at, title, score, passed, errors, warnings, "
                "findings) VALUES (?,?,?,?,?,?,?)",
                (now(), report.get("title"), report.get("score"), int(report.get("passed", 0)),
                 report.get("errors"), report.get("warnings"),
                 json.dumps(report.get("findings", []))),
            )
