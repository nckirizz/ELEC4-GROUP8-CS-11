import os
import tempfile
import unittest
from contextlib import closing

from database import get_connection, init_db
from models.collection import CollectionRecord


class TestCollectionRecord(unittest.TestCase):
    def test_tons_and_unchanged(self):
        rec = CollectionRecord("2026-11-02", "Purok 1", "recyclable", 500)
        self.assertEqual(rec.weight_tons(), 0.5)
        self.assertTrue(rec.is_unchanged())
        rec.weight_kg = 1
        self.assertFalse(rec.is_unchanged())


class TestSchema(unittest.TestCase):
    def test_init_creates_tables_and_rejects_bad_weight(self):
        import sqlite3
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        init_db(path)
        with closing(get_connection(path)) as conn:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"users", "puroks", "routes", "collections",
                             "violations", "pipeline_runs"} <= tables)
            conn.execute("INSERT INTO puroks (name, barangay) VALUES (?, ?)", ("Purok 1", "B"))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO collections (collected_on, purok_id, waste_type, weight_kg)"
                             " VALUES (?, ?, ?, ?)", ("2026-11-02", 1, "residual", -1))


if __name__ == "__main__":
    unittest.main()
