"""Stage 4: Store. Saves cleaned collection rows to SQLite and logs each run."""
import sqlite3
import uuid
from contextlib import closing

from database import get_connection
from pipeline.base import PipelineStage
from pipeline.exceptions import DataSourceError

DEFAULT_BARANGAY = "Unspecified"


class StoreStage(PipelineStage):
    name = "store"

    def __init__(self, db_path=None, barangay=DEFAULT_BARANGAY):
        self.db_path = db_path
        self.barangay = barangay

    def _purok_id(self, conn, name):
        """Return the id of a purok, creating it the first time it is seen."""
        row = conn.execute("SELECT id FROM puroks WHERE name = ?", (name,)).fetchone()
        if row:
            return row["id"]
        cur = conn.execute("INSERT INTO puroks (name, barangay) VALUES (?, ?)",
                           (name, self.barangay))
        return cur.lastrowid

    def process(self, records):
        kept, rejected = [], []
        try:
            with closing(get_connection(self.db_path)) as conn:
                for row in records:
                    purok_id = self._purok_id(conn, row["purok"])
                    exists = conn.execute(
                        "SELECT 1 FROM collections "
                        "WHERE collected_on = ? AND purok_id = ? AND waste_type = ?",
                        (row["date"], purok_id, row["waste_type"])).fetchone()
                    if exists:
                        rejected.append({"row": row.get("_row"), "reason": "already stored"})
                        continue
                    conn.execute(
                        "INSERT INTO collections (collected_on, purok_id, waste_type, weight_kg) "
                        "VALUES (?, ?, ?, ?)",
                        (row["date"], purok_id, row["waste_type"], row["weight_kg"]))
                    kept.append(row)
                conn.commit()
        except sqlite3.Error as exc:
            raise DataSourceError(f"Database error: {exc}") from exc
        return kept, rejected


def save_run_log(results, db_path=None, source="", run_id=None):
    """Write one pipeline_runs row per stage and one pipeline_rejects row per rejected
    record. Returns the run id so the rows can be found together later."""
    run_id = run_id or uuid.uuid4().hex[:12]
    with closing(get_connection(db_path)) as conn:
        for r in results:
            conn.execute(
                "INSERT INTO pipeline_runs "
                "(run_id, source, stage, status, records_in, records_out, rejected, seconds) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, source, r.stage, r.status, r.records_in, r.records_out,
                 len(r.rejected), r.seconds))
            for bad in r.rejected:
                conn.execute(
                    "INSERT INTO pipeline_rejects (run_id, stage, row_no, reason) "
                    "VALUES (?, ?, ?, ?)", (run_id, r.stage, bad.get("row"), bad["reason"]))
            if r.status == "failed":
                conn.execute(
                    "INSERT INTO pipeline_rejects (run_id, stage, row_no, reason) "
                    "VALUES (?, ?, ?, ?)", (run_id, r.stage, None, r.error))
        conn.commit()
    return run_id
