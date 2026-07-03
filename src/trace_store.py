"""Sqlite ledger that keeps the latest replay result per trace id."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS replay_results (
    trace_id TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    status INTEGER,
    ok INTEGER NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

UPSERT = """
INSERT INTO replay_results (trace_id, attempts, status, ok, error)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(trace_id) DO UPDATE SET
    attempts = excluded.attempts,
    status = excluded.status,
    ok = excluded.ok,
    error = excluded.error,
    recorded_at = datetime('now')
"""


def connect(path):
    """Open the ledger, creating parent directories and the schema as needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def record(connection, results):
    """Insert or update one row per replay result."""
    rows = [
        (result.trace_id, result.attempts, result.status, int(result.ok), result.error)
        for result in results
    ]
    with connection:
        connection.executemany(UPSERT, rows)


def summary(connection):
    """Return total, passed and failed counters for the whole ledger."""
    row = connection.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(ok), 0) AS passed FROM replay_results"
    ).fetchone()
    total = int(row["total"])
    passed = int(row["passed"])
    return {"total": total, "passed": passed, "failed": total - passed}
