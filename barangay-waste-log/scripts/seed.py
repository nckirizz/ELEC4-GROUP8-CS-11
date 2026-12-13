"""Fill the database with sample data:  python -m scripts.seed [--reset]

Without --reset it only seeds an empty database (same rule the app uses on start).
With --reset it deletes the database file first, so you get exactly the sample data again.
"""
import os
import sqlite3
import sys
from contextlib import closing

from database import init_db
from seed import seed_if_empty


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    db_path = os.getenv("DATABASE_PATH", "waste.db")
    if "--reset" in argv and os.path.exists(db_path):
        os.remove(db_path)
    init_db(db_path)
    seeded = seed_if_empty(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("users", "barangays", "puroks", "routes", "collections", "violations")}
    print(("Seeded " if seeded else "Already had data: ") + db_path)
    print(", ".join(f"{name}={n}" for name, n in counts.items()))


if __name__ == "__main__":
    main()
