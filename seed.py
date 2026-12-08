"""Demo data. Runs automatically when the users table is empty.

Render's free plan has no permanent disk, so the database starts empty after
every restart. This script refills it with the same demo data each time.
All demo accounts share one password (DEMO_PASSWORD). Demo only.
"""
import random
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from itertools import product

from auth import hash_password
from database import BARANGAYS, MUNICIPALITY, get_connection

DEMO_PASSWORD = "waste2026"
USERS_PER_ROLE = 20
VIOLATION_COUNT = 60
ROUTE_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
WEEKDAY = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}

FIRST = ["Mark", "Angelica", "Jose", "Maria", "Ramon", "Lorna", "Carlo", "Grace",
         "Dennis", "Joy", "Ricardo", "Elena", "Paolo", "Rosa", "Arnel", "Cherry",
         "Noel", "Liza", "Rey", "Tessa"]
LAST = ["Santos", "Reyes", "Cruz", "Bautista", "Ocampo", "Garcia", "Mendoza", "Torres",
        "Flores", "Ramos", "Aquino", "Castro", "Villanueva", "Navarro", "Salazar",
        "Domingo", "Pascual", "Soriano", "Manalo", "Agustin"]

# kg per collection day: (low, high)
WEIGHT_RANGE = {"biodegradable": (90, 160), "recyclable": (25, 70),
                "residual": (60, 130), "special": (2, 15)}
VIOLATIONS = ["Mixed waste", "Unsegregated biodegradable", "Residual in recyclable bin",
              "Improper container", "Burning of waste", "Illegal dumping"]
NOTES = ["Reminded household", "First warning", "Repeat violation", "Reported by collector", ""]


def seed_if_empty(db_path=None):
    """Fill the database with demo data once. Returns True if it seeded."""
    with closing(get_connection(db_path)) as conn:
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            return False
        _seed_all(conn)
        conn.commit()
    _seed_pipeline_run(db_path)
    return True


def _seed_pipeline_run(db_path):
    """Run the real pipeline once on a notebook CSV, so the Pipeline page has a
    run (with rejected rows) to show on a fresh database."""
    from pipeline.run import run_pipeline        # imported here to avoid a circular import
    csv_path = Path(__file__).with_name("data") / "raw" / "notebook_nov_extra.csv"
    run_pipeline(str(csv_path), db_path, source=csv_path.name)


def _seed_all(conn):
    rng = random.Random(2026)            # same data every time
    shared_hash = hash_password(DEMO_PASSWORD)

    names = rng.sample(list(product(FIRST, LAST)), USERS_PER_ROLE * 3)
    ids = {"officer": [], "collector": [], "enro": []}
    for index, role in enumerate(ids):
        for n in range(USERS_PER_ROLE):
            first, last = names[index * USERS_PER_ROLE + n]
            cur = conn.execute(
                "INSERT INTO users (username, full_name, role, password_hash) "
                "VALUES (?, ?, ?, ?)",
                (f"{role}{n + 1:02d}", f"{first} {last}", role, shared_hash))
            ids[role].append(cur.lastrowid)

    barangay_ids = []
    for name in BARANGAYS:
        conn.execute("INSERT OR IGNORE INTO barangays (name, municipality) VALUES (?, ?)",
                     (name, MUNICIPALITY))
        barangay_ids.append(conn.execute("SELECT id FROM barangays WHERE name = ?",
                                         (name,)).fetchone()[0])

    # One collection route per barangay. Days rotate Mon to Sat; each of the 20 collectors
    # covers one or two routes.
    routes = []
    for i, barangay_id in enumerate(barangay_ids):
        day = ROUTE_DAYS[i % len(ROUTE_DAYS)]
        collector_id = ids["collector"][i % USERS_PER_ROLE]
        cur = conn.execute(
            "INSERT INTO routes (name, barangay_id, collection_day, collector_id) "
            "VALUES (?, ?, ?, ?)",
            (f"Route {i + 1}", barangay_id, day, collector_id))
        routes.append((cur.lastrowid, barangay_id, day, collector_id))

    # How well each barangay segregates: above 1 means more compostable/recyclable waste.
    discipline = {bid: rng.uniform(0.55, 1.45) for bid in barangay_ids}

    start = date(2026, 11, 1)
    november = [start + timedelta(days=d) for d in range(30)]
    for route_id, barangay_id, day, collector_id in routes:
        for when in (d for d in november if d.weekday() == WEEKDAY[day]):
            for kind, (low, high) in WEIGHT_RANGE.items():
                factor = discipline[barangay_id]
                if kind in ("biodegradable", "recyclable"):
                    scale = factor
                elif kind == "residual":
                    scale = 2 - factor
                else:
                    scale = 1
                kg = round(rng.uniform(low, high) * scale, 1)
                conn.execute(
                    "INSERT INTO collections "
                    "(collected_on, barangay_id, waste_type, weight_kg, collector_id, route_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (when.isoformat(), barangay_id, kind, kg, collector_id, route_id))

    for _ in range(VIOLATION_COUNT):
        when = rng.choice(november)
        conn.execute(
            "INSERT INTO violations "
            "(recorded_on, barangay_id, violation_type, description, recorded_by, resolved) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (when.isoformat(), rng.choice(barangay_ids), rng.choice(VIOLATIONS),
             rng.choice(NOTES), rng.choice(ids["officer"]), int(rng.random() < 0.4)))
