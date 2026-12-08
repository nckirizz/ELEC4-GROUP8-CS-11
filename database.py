"""SQLite helpers. Always use ? placeholders in queries, never string joining."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

MUNICIPALITY = "Lingayen"
# The 32 barangays of Lingayen, Pangasinan (PhilAtlas / PSA list). This is reference data:
# it is loaded every time the database is created, because collections can only be
# recorded for a barangay that is on this list.
BARANGAYS = ("Aliwekwek", "Baay", "Balangobong", "Balococ", "Bantayan", "Basing", "Capandanan",
             "Domalandan Center", "Domalandan East", "Domalandan West", "Dorongan", "Dulag",
             "Estanza", "Lasip", "Libsong East", "Libsong West", "Malawa", "Malimpuec", "Maniboc",
             "Matalava", "Naguelguel", "Namolan", "Pangapisan North", "Pangapisan Sur", "Poblacion",
             "Quibaol", "Rosario", "Sabangan", "Talogtog", "Tonton", "Tumbar", "Wawa")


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


def _is_old_layout(conn):
    """Earlier versions used a table called puroks. It only ever held demo data."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'puroks'").fetchone()


def init_db(path=None):
    with closing(get_connection(path)) as conn:
        if _is_old_layout(conn):
            conn.executescript("PRAGMA foreign_keys = OFF; DROP TABLE IF EXISTS pipeline_rejects; "
                               "DROP TABLE IF EXISTS pipeline_runs; DROP TABLE IF EXISTS violations; "
                               "DROP TABLE IF EXISTS collections; DROP TABLE IF EXISTS routes; "
                               "DROP TABLE IF EXISTS users; DROP TABLE IF EXISTS puroks;")
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.executemany("INSERT OR IGNORE INTO barangays (name, municipality) VALUES (?, ?)",
                         [(name, MUNICIPALITY) for name in BARANGAYS])
        _add_missing_columns(conn)
        conn.commit()
