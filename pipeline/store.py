"""Stage 4: Store. Saves cleaned collection rows to SQLite and logs each run."""
import sqlite3
import uuid
from contextlib import closing

from database import get_connection
from pipeline.base import PipelineStage
from pipeline.exceptions import DataSourceError



class StoreStage(PipelineStage):
    name = "store"

    def __init__(self, db_path=None):
        self.db_path = db_path

    def _barangay_id(self, conn, name):
        """Return the id of a known barangay, or None. Only the barangays loaded from the
        official list are accepted, so a typo can never create a new area by accident."""
        row = conn.execute("SELECT id FROM barangays WHERE name = ?", (name,)).fetchone()
        return row["id"] if row else None

    def process(self, records):
        kept, rejected = [], []
        try:
            with closing(get_connection(self.db_path)) as conn:
                for row in records:
                    barangay_id = self._barangay_id(conn, row["barangay"])
                    if barangay_id is None:
                        rejected.append({"row": row.get("_row"),
                                         "reason": f"unknown barangay: {row['barangay']}"})
                        continue
                    exists = conn.execute(
                        "SELECT 1 FROM collections "
                        "WHERE collected_on = ? AND barangay_id = ? AND waste_type = ?",
                        (row["date"], barangay_id, row["waste_type"])).fetchone()
                    if exists:
                        rejected.append({"row": row.get("_row"), "reason": "already stored"})
                        continue
                    conn.execute(
                        "INSERT INTO collections (collected_on, barangay_id, waste_type, weight_kg) "
                        "VALUES (?, ?, ?, ?)",
                        (row["date"], barangay_id, row["waste_type"], row["weight_kg"]))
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
