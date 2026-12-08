"""SQLite helpers. Always use ? placeholders in queries, never string joining."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def get_connection(path=None):
    conn = sqlite3.connect(path or os.getenv("DATABASE_PATH", "waste.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# Columns added to pipeline_runs after the first version. Fixed names, no user input.
NEW_RUN_COLUMNS = {
    "run_id": "TEXT",
    "source": "TEXT NOT NULL DEFAULT ''",
    "rejected": "INTEGER NOT NULL DEFAULT 0",
}


def _add_missing_columns(conn):
    have = {row["name"] for row in conn.execute("PRAGMA table_info(pipeline_runs)")}
    for name, definition in NEW_RUN_COLUMNS.items():
        if name not in have:
            conn.execute(f"ALTER TABLE pipeline_runs ADD COLUMN {name} {definition}")


def init_db(path=None):
    with closing(get_connection(path)) as conn:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        _add_missing_columns(conn)
        conn.commit()
