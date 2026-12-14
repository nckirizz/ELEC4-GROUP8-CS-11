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
from database import BARANGAY_FACTS, BARANGAYS, SAMPLE_BARANGAYS, get_connection

DEMO_PASSWORD = "waste2026"
USERS_PER_ROLE = 20
VIOLATION_COUNT = 300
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
# Neighbouring barangays, grouped by their PhilAtlas centres (see database.BARANGAY_FACTS).
# Two collectors work each area: collectors 01-02 the first area, 03-04 the second, and so on.
AREAS = [
    ("Maniboc", "Pangapisan North", "Pangapisan Sur", "Dorongan"),          # west of the town centre
    ("Libsong East", "Libsong West", "Poblacion", "Tonton"),                # town centre and north-east
    ("Matalava", "Naguelguel", "Namolan"),                                  # east
    ("Baay", "Balococ", "Quibaol", "Talogtog"),                             # south of the town centre
    ("Bantayan", "Dulag", "Tumbar"),                                        # south
    ("Aliwekwek", "Basing", "Malawa"),                                      # south-east
    ("Lasip", "Rosario", "Wawa"),                                           # far south
    ("Balangobong", "Capandanan", "Domalandan Center", "Domalandan East"),  # west
    ("Domalandan West", "Malimpuec"),                                       # farther west
    ("Estanza", "Sabangan"),                                                # far west, by the coast
]
COLLECTORS_PER_AREA = USERS_PER_ROLE // len(AREAS)


def puroks_for(name):
    """How many sample puroks a barangay gets: about one per 1,000 people (2020 census),
    at least 3 and at most 8. The four first sample barangays already have 8 (database.py)."""
    population = BARANGAY_FACTS[name][2]
    return max(3, min(8, round(population / 1000)))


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
                 ",".join(AREAS[n // COLLECTORS_PER_AREA]) if role == "collector" else ""))
            ids[role].append(cur.lastrowid)

    # Puroks: Purok 1 to 8 in the four first sample barangays come from database.init_db; every
    # other barangay gets its sample puroks here, so all 32 barangays of Lingayen have data.
    for name in BARANGAYS:
        if name in SAMPLE_BARANGAYS:
            continue
        barangay_id = conn.execute("SELECT id FROM barangays WHERE name = ?", (name,)).fetchone()["id"]
        conn.executemany("INSERT OR IGNORE INTO puroks (barangay_id, name) VALUES (?, ?)",
                         [(barangay_id, f"Purok {n}") for n in range(1, puroks_for(name) + 1)])
    puroks = conn.execute("SELECT p.id, b.name AS barangay FROM puroks p JOIN barangays b ON b.id = p.barangay_id "
                          "ORDER BY b.name, LENGTH(p.name), p.name").fetchall()
    purok_ids = [r["id"] for r in puroks]
    barangay_of = {r["id"]: r["barangay"] for r in puroks}
    area_of = {name: a for a, names in enumerate(AREAS) for name in names}

    # One collection route per purok, given to one of the two collectors of that area in turn.
    # A collector's routes spread over Mon to Sat first; on a day with a second or third route,
    # it starts an hour later than the one before, so no two of his routes start at the same time.
    routes = []
    turn = {a: 0 for a in range(len(AREAS))}
    count = {}
    for purok_id in purok_ids:
        area = area_of[barangay_of[purok_id]]
        collector_id = ids["collector"][area * COLLECTORS_PER_AREA + turn[area] % COLLECTORS_PER_AREA]
        turn[area] += 1
        n = count[collector_id] = count.get(collector_id, -1) + 1        # his n-th route (0, 1, 2, ...)
        day = ROUTE_DAYS[(n + area) % len(ROUTE_DAYS)]
        when = ROUTE_TIMES[(area + 2 * (n // len(ROUTE_DAYS))) % len(ROUTE_TIMES)]
        cur = conn.execute(
            "INSERT INTO routes (name, purok_id, stops, collection_day, collector_id, collection_time) "
            "VALUES (?, ?, '', ?, ?, ?)", (f"Route {len(routes) + 1}", purok_id, day, collector_id, when))
        routes.append((cur.lastrowid, purok_id, day, collector_id))

    # A purok of a small barangay has fewer households, so less garbage per pickup.
    people = {pid: BARANGAY_FACTS[barangay_of[pid]][2] / puroks_for_count(conn, barangay_of[pid]) for pid in purok_ids}
    size = {pid: max(0.45, min(1.3, people[pid] / 1000)) for pid in purok_ids}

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
                kg = round(rng.uniform(low, high) * scale * size[purok_id], 1)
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

    _seed_messages(conn, ids)


# A few sample chats, so the Messages page and the chat icon have something to show. The last
# message from collector01 to officer01 is left unread, so officer01 sees the red number.
SAMPLE_CHATS = [
    ("officer", 0, "collector", 0, "2026-12-10 06:02:00", "Good morning! Please check Purok 2 today, the residents said the bin is full.", "chat"),
    ("collector", 0, "officer", 0, "2026-12-10 06:15:00", "Noted po. I will pass there after Purok 1.", "chat"),
    ("officer", 0, "collector", 1, "2026-12-11 05:20:00", "No collection on Monday because of the barangay fiesta parade. Move it to Tuesday.", "chat"),
    ("collector", 1, "officer", 0, "2026-12-11 07:40:00", "Okay po, Tuesday.", "chat"),
    ("enro", 0, "officer", 0, "2026-12-11 13:05:00", "Please send the November report before Friday. Thank you.", "chat"),
    ("officer", 0, "enro", 0, "2026-12-11 13:30:00", "Yes po, I will download it from EcoTrack and send it tomorrow.", "chat"),
    ("collector", 0, "officer", 0, "2026-12-12 09:10:00", "The truck has a flat tire, I will be late for the 08:30 route.", "chat"),
]


def _seed_messages(conn, ids):
    for from_role, from_n, to_role, to_n, when, body, kind in SAMPLE_CHATS:
        read = None if (from_role, from_n) == ("collector", 0) and when.startswith("2026-12-12") else when
        conn.execute("INSERT INTO messages (sender_id, recipient_id, body, kind, sent_at, read_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (ids[from_role][from_n], ids[to_role][to_n], body, kind, when, read))


def puroks_for_count(conn, name):
    """Number of puroks the barangay has now (8 for the first four sample barangays)."""
    return conn.execute("SELECT COUNT(*) FROM puroks p JOIN barangays b ON b.id = p.barangay_id "
                        "WHERE b.name = ?", (name,)).fetchone()[0]
