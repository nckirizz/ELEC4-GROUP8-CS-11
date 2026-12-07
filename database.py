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


def init_db(path=None):
    with closing(get_connection(path)) as conn:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()
