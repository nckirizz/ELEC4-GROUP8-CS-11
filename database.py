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
    if "phone" not in {row["name"] for row in conn.execute("PRAGMA table_info(users)")}:
        conn.execute("ALTER TABLE users ADD COLUMN phone TEXT NOT NULL DEFAULT ''")
    if "area" not in {row["name"] for row in conn.execute("PRAGMA table_info(users)")}:
        conn.execute("ALTER TABLE users ADD COLUMN area TEXT NOT NULL DEFAULT ''")
    # Routes got a collection time later; older databases get the default 06:00.
    if "collection_time" not in {row["name"] for row in conn.execute("PRAGMA table_info(routes)")}:
        conn.execute("ALTER TABLE routes ADD COLUMN collection_time TEXT NOT NULL DEFAULT '06:00'")
    if "path" not in {row["name"] for row in conn.execute("PRAGMA table_info(routes)")}:
        conn.execute("ALTER TABLE routes ADD COLUMN path TEXT NOT NULL DEFAULT ''")


SAMPLE_BARANGAYS = ("Maniboc", "Poblacion", "Libsong East", "Pangapisan North")
PUROKS_PER_SAMPLE_BARANGAY = 8


def _columns(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _is_old_layout(conn):
    """Earlier versions kept collections per purok with no barangay above it, or per barangay with
    no purok. They only ever held demo data, so such a database is rebuilt."""
    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "puroks" in tables and "barangay_id" not in _columns(conn, "puroks"):
        return True
    return "collections" in tables and "purok_id" not in _columns(conn, "collections")


def init_db(path=None):
    with closing(get_connection(path)) as conn:
        if _is_old_layout(conn):
            conn.executescript("PRAGMA foreign_keys = OFF; DROP TABLE IF EXISTS pipeline_rejects; "
                               "DROP TABLE IF EXISTS pipeline_runs; DROP TABLE IF EXISTS violations; "
                               "DROP TABLE IF EXISTS collections; DROP TABLE IF EXISTS routes; "
                               "DROP TABLE IF EXISTS users; DROP TABLE IF EXISTS puroks; "
                               "DROP TABLE IF EXISTS barangays;")
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.executemany("INSERT OR IGNORE INTO barangays (name, municipality) VALUES (?, ?)",
                         [(name, MUNICIPALITY) for name in BARANGAYS])
        # Each sample barangay starts with Purok 1 to 8. Officers can add more puroks later.
        for name in SAMPLE_BARANGAYS:
            barangay_id = conn.execute("SELECT id FROM barangays WHERE name = ?", (name,)).fetchone()["id"]
            conn.executemany("INSERT OR IGNORE INTO puroks (barangay_id, name) VALUES (?, ?)",
                             [(barangay_id, f"Purok {n}") for n in range(1, PUROKS_PER_SAMPLE_BARANGAY + 1)])
        _add_missing_columns(conn)
        conn.commit()
