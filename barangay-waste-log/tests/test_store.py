import os
import tempfile
import unittest
from contextlib import closing

from database import get_connection, init_db
from pipeline.run import run_pipeline
from pipeline.store import StoreStage


def row(**over):
    base = {"_row": 2, "date": "2026-11-02", "barangay": "Poblacion", "purok": "Purok 1",
            "waste_type": "recyclable", "weight_kg": 45.0}
    base.update(over)
    return base


class TestStoreStage(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "t.db")
        init_db(self.db)

    def count(self, table):
        with closing(get_connection(self.db)) as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_unknown_barangay_is_rejected_with_a_reason_and_not_created(self):
        kept, rejected = StoreStage(self.db).process([row(barangay="Atlantis")])
        self.assertEqual(kept, [])
        self.assertEqual(rejected[0]["reason"], "unknown purok: Atlantis / Purok 1")
        self.assertEqual(self.count("collections"), 0)
        self.assertEqual(self.count("barangays"), 32)

    def test_saves_rows_without_adding_barangays(self):
        kept, rejected = StoreStage(self.db).process(
            [row(), row(waste_type="residual", weight_kg=10.0)])
        self.assertEqual((len(kept), len(rejected)), (2, 0))
        self.assertEqual(self.count("collections"), 2)
        self.assertEqual(self.count("barangays"), 32)

    def test_second_run_rejects_already_stored(self):
        StoreStage(self.db).process([row()])
        kept, rejected = StoreStage(self.db).process([row()])
        self.assertEqual(kept, [])
        self.assertEqual(rejected[0]["reason"], "already stored")
        self.assertEqual(self.count("collections"), 1)


class TestPipelineWithDatabase(unittest.TestCase):
    def test_full_run_saves_rows_and_logs_every_stage(self):
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        records, results = run_pipeline("data/raw/collections_sample.csv", db)
        self.assertEqual([r.stage for r in results],
                         ["acquire", "validate", "clean", "store", "process"])
        with closing(get_connection(db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0], 5)


if __name__ == "__main__":
    unittest.main()
