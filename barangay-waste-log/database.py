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

# Centre (latitude, longitude) and 2020 population of each barangay, from its PhilAtlas page
# (https://www.philatlas.com/luzon/r01/pangasinan/lingayen.html). The route map starts each
# sample line at the centre, and the demo data gives bigger barangays more puroks.
BARANGAY_FACTS = {
    "Aliwekwek": (15.9661, 120.2527, 1549), "Baay": (16.0097, 120.2245, 5818),
    "Balangobong": (16.0178, 120.2016, 1294), "Balococ": (15.9975, 120.2242, 2286),
    "Bantayan": (15.9849, 120.2180, 1226), "Basing": (15.9753, 120.2579, 3029),
    "Capandanan": (16.0242, 120.2010, 2517), "Domalandan Center": (16.0069, 120.1978, 2066),
    "Domalandan East": (16.0076, 120.2032, 2441), "Domalandan West": (16.0074, 120.1821, 2685),
    "Dorongan": (16.0182, 120.2144, 336), "Dulag": (15.9912, 120.2522, 1874),
    "Estanza": (16.0217, 120.1761, 4105), "Lasip": (15.9409, 120.2541, 2089),
    "Libsong East": (16.0313, 120.2437, 6467), "Libsong West": (16.0291, 120.2360, 5285),
    "Malawa": (15.9564, 120.2741, 2158), "Malimpuec": (16.0169, 120.1898, 3872),
    "Maniboc": (16.0283, 120.2211, 8149), "Matalava": (16.0095, 120.2521, 2931),
    "Naguelguel": (16.0023, 120.2475, 3011), "Namolan": (16.0175, 120.2500, 2627),
    "Pangapisan North": (16.0240, 120.2150, 8502), "Pangapisan Sur": (16.0214, 120.2205, 1791),
    "Poblacion": (16.0202, 120.2313, 12855), "Quibaol": (16.0030, 120.2316, 3259),
    "Rosario": (15.9449, 120.2671, 2521), "Sabangan": (16.0268, 120.1523, 1575),
    "Talogtog": (15.9948, 120.2371, 773), "Tonton": (16.0265, 120.2494, 4788),
    "Tumbar": (15.9857, 120.2464, 1794), "Wawa": (15.9529, 120.2533, 2055),
}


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
        # The first four sample barangays start with Purok 1 to 8 (the demo data in seed.py gives
        # the other 28 their puroks). Officers can add more puroks later.
        for name in SAMPLE_BARANGAYS:
            barangay_id = conn.execute("SELECT id FROM barangays WHERE name = ?", (name,)).fetchone()["id"]
            conn.executemany("INSERT OR IGNORE INTO puroks (barangay_id, name) VALUES (?, ?)",
                             [(barangay_id, f"Purok {n}") for n in range(1, PUROKS_PER_SAMPLE_BARANGAY + 1)])
        _add_missing_columns(conn)
        conn.commit()
