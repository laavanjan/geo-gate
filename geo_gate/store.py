"""SQLite storage for tracker runs, GA4 traffic and content-check history.

SQLite keeps the project free to run: locally it is a file, and on AWS the
Lambda copies the file from S3, updates it and writes it back (see aws_lambda.py).

The schema is versioned with ``PRAGMA user_version``. Opening a database applies any
migrations it has not seen yet, each in its own transaction, so an old file from S3
upgrades itself on the next run and a failed migration leaves it untouched.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_V1 = """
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

# Each entry moves the schema up one version. Never edit one that has shipped: add one.
MIGRATIONS: tuple[str, ...] = (
    # v1: the original tables. IF NOT EXISTS, so files made before versioning upgrade.
    SCHEMA_V1,
    # v2: record what was checked, and index the per-run answer lookups the report makes.
    """
    ALTER TABLE content_checks ADD COLUMN source TEXT;
    CREATE INDEX IF NOT EXISTS idx_answers_run ON answers(run_id, error);
    """,
)
SCHEMA_VERSION = len(MIGRATIONS)


class SchemaError(RuntimeError):
    """The database was written by a newer geo-gate."""


def _rowid(cursor: sqlite3.Cursor) -> int:
    if cursor.lastrowid is None:  # pragma: no cover - only after a non-INSERT
        raise RuntimeError("INSERT did not return a row id.")
    return cursor.lastrowid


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
        try:
            self.migrate()
        except Exception:
            self.conn.close()
            raise

    @property
    def version(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def migrate(self) -> None:
        current = self.version
        if current > SCHEMA_VERSION:
            raise SchemaError(
                f"{self.path} uses schema v{current}, newer than this geo-gate "
                f"(v{SCHEMA_VERSION}); upgrade geo-gate."
            )
        for version in range(current + 1, SCHEMA_VERSION + 1):
            script = MIGRATIONS[version - 1]
            try:
                self.conn.executescript(f"BEGIN;{script};PRAGMA user_version = {version};COMMIT;")
            except sqlite3.Error:
                if self.conn.in_transaction:
                    self.conn.rollback()
                raise

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(sql, tuple(params))]

    # ----------------------------------------------------------------- tracker runs

    def start_run(self, model: str, brand: str = "") -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO runs (started_at, model, brand) VALUES (?, ?, ?)",
                (now(), model, brand),
            )
            return _rowid(cur)

    def finish_run(self, run_id: int, **totals: int) -> None:
        allowed = {"prompts", "errors", "input_tokens", "output_tokens", "searches"}
        cols = {k: v for k, v in totals.items() if k in allowed}
        sets = ", ".join(f"{k} = ?" for k in cols)
        with self.tx() as c:
            # Column names come from the allow-list above; values are bound parameters.
            c.execute(
                f"UPDATE runs SET finished_at = ?{', ' + sets if sets else ''} WHERE id = ?",  # noqa: S608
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
            answer_id = _rowid(cur)
            c.executemany(
                "INSERT INTO mentions (answer_id, run_id, entity, is_brand, position, cited) "
                "VALUES (?,?,?,?,?,?)",
                [
                    (
                        answer_id,
                        run_id,
                        m["entity"],
                        int(m["is_brand"]),
                        m["position"],
                        int(m["cited"]),
                    )
                    for m in mentions
                ],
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
            (
                r["date"],
                r["page_path"],
                r["source"],
                int(r.get("sessions", 0)),
                int(r.get("engaged_sessions", 0)),
                int(r.get("key_events", 0)),
            )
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

    def log_check(self, report: dict[str, Any], source: str | None = None) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO content_checks (checked_at, source, title, score, passed, errors, "
                "warnings, findings) VALUES (?,?,?,?,?,?,?,?)",
                (
                    now(),
                    source or report.get("source"),
                    report.get("title"),
                    report.get("score"),
                    int(report.get("passed", 0)),
                    report.get("errors"),
                    report.get("warnings"),
                    json.dumps(report.get("findings", [])),
                ),
            )
