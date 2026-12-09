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
from database import get_connection

DEMO_PASSWORD = "waste2026"
USERS_PER_ROLE = 20
VIOLATION_COUNT = 90
ROUTE_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
ROUTE_TIMES = ["05:30", "06:00", "06:30", "07:00", "07:30", "08:00"]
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
# Each collector covers barangays that are close to each other: collectors 01-10 work Maniboc and
# Pangapisan North, collectors 11-20 work Libsong East and Poblacion.
AREAS = [("Maniboc", "Pangapisan North"), ("Libsong East", "Poblacion")]

# Street names per sample barangay, as listed by a Lingayen resident from Google Maps (checked
# against the BIR zonal-value listing). Which purok a street falls in is NOT known, so every route
# lists streets of its barangay (a long street can cross a barangay boundary).
STREETS = {
    "Maniboc": ["Maniboc Street", "Salvacion Street", "Don Roman Street", "Vila Street", "Mayor Street",
                "Senior San Roque Street", "Camanggaan Street", "Dike Road", "Castillo Street"],
    "Pangapisan North": ["Pangapisan North Street", "Congressman Street", "Don Claudio Street",
                         "Sitio Aplaya"],
    "Libsong East": ["Sagrado Street", "Maramba Boulevard", "Sta. Rosa Street", "Libsong Road",
                     "Casaclang Street", "Leytc Road", "Sacred Heart"],
    "Poblacion": ["Avenida Rizal West", "Avenida Rizal East", "Alvear II", "Bengson Street",
                  "Guilig Street", "Soriano Street", "Padilla Street", "Ramos Street",
                  "Torres-Bugallon Street", "Panfilo Lopez Street", "P. Moran Street",
                  "Sto. Nino Street", "Solis Street", "Jimenez Street", "Primicias Street",
                  "New Street", "Jacoba Street"],
}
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
                "INSERT INTO users (username, full_name, role, password_hash, phone, area) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (f"{role}{n + 1:02d}", f"{first} {last}", role, shared_hash,
                 f"0900 000 {index * USERS_PER_ROLE + n + 1:04d}",
                 ",".join(AREAS[n * len(AREAS) // USERS_PER_ROLE]) if role == "collector" else ""))
            ids[role].append(cur.lastrowid)

    # Puroks come from database.init_db (Purok 1 to 8 in each of the four sample barangays).
    purok_ids = [r["id"] for r in conn.execute(
        "SELECT p.id FROM puroks p JOIN barangays b ON b.id = p.barangay_id ORDER BY b.name, p.id")]
    barangay_of = {r["id"]: r["name"] for r in conn.execute(
        "SELECT p.id, b.name FROM puroks p JOIN barangays b ON b.id = p.barangay_id")}

    # One collection route per purok. Days rotate Mon to Sat; each of the 20 collectors covers
    # one or two routes. A route lists the streets the collector passes (real street names of that barangay).
    routes = []
    per_group = USERS_PER_ROLE // len(AREAS)
    used = {g: 0 for g in range(len(AREAS))}
    for i, purok_id in enumerate(purok_ids):
        day = ROUTE_DAYS[i % len(ROUTE_DAYS)]
        group = next(g for g, names in enumerate(AREAS) if barangay_of[purok_id] in names)
        collector_id = ids["collector"][group * per_group + used[group] % per_group]   # a collector of that area
        used[group] += 1
        streets = STREETS[barangay_of[purok_id]]
        stops = "; ".join(streets[(i + k) % len(streets)] for k in range(min(3, len(streets))))
        cur = conn.execute(
            "INSERT INTO routes (name, purok_id, stops, collection_day, collector_id, collection_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (f"Route {i + 1}", purok_id, stops, day, collector_id, ROUTE_TIMES[i % len(ROUTE_TIMES)]))
        routes.append((cur.lastrowid, purok_id, day, collector_id))

    # How well each purok segregates: above 1 means more compostable/recyclable waste.
    discipline = {pid: rng.uniform(0.55, 1.45) for pid in purok_ids}

    start = date(2026, 10, 1)                     # October and November
    season = [start + timedelta(days=d) for d in range(61)]
    for route_id, purok_id, day, collector_id in routes:
        for when in (d for d in season if d.weekday() == WEEKDAY[day]):
            for kind, (low, high) in WEIGHT_RANGE.items():
                factor = discipline[purok_id]
                if kind in ("biodegradable", "recyclable"):
                    scale = factor
                elif kind == "residual":
                    scale = 2 - factor
                else:
                    scale = 1
                kg = round(rng.uniform(low, high) * scale, 1)
                conn.execute(
                    "INSERT INTO collections "
                    "(collected_on, purok_id, waste_type, weight_kg, collector_id, route_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (when.isoformat(), purok_id, kind, kg, collector_id, route_id))

    for _ in range(VIOLATION_COUNT):
        when = rng.choice(season)
        conn.execute(
            "INSERT INTO violations "
            "(recorded_on, purok_id, violation_type, description, recorded_by, resolved) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (when.isoformat(), rng.choice(purok_ids), rng.choice(VIOLATIONS),
             rng.choice(NOTES), rng.choice(ids["officer"]), int(rng.random() < 0.4)))
