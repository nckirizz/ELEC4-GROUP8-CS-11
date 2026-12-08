import os
import tempfile
import unittest
from contextlib import closing

from app import create_app
from database import get_connection
from seed import DEMO_PASSWORD, seed_if_empty


class TestSeed(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.app = create_app(self.db, seed=True)

    def count(self, sql):
        with closing(get_connection(self.db)) as conn:
            return conn.execute(sql).fetchone()[0]

    def test_meets_minimum_record_counts(self):
        for role in ("officer", "collector", "enro"):
            self.assertGreaterEqual(
                self.count(f"SELECT COUNT(*) FROM users WHERE role = '{role}'"), 20)
        self.assertGreaterEqual(self.count("SELECT COUNT(*) FROM collections"), 20)
        self.assertGreaterEqual(self.count("SELECT COUNT(*) FROM violations"), 20)
        self.assertGreaterEqual(self.count("SELECT COUNT(*) FROM barangays"), 5)
        self.assertGreaterEqual(self.count("SELECT COUNT(*) FROM routes"), 5)

    def test_second_seed_does_nothing(self):
        before = self.count("SELECT COUNT(*) FROM collections")
        self.assertFalse(seed_if_empty(self.db))
        self.assertEqual(self.count("SELECT COUNT(*) FROM collections"), before)

    def test_demo_account_can_log_in_and_see_summary(self):
        client = self.app.test_client()
        res = client.post("/api/login", json={"username": "enro01", "password": DEMO_PASSWORD})
        self.assertEqual(res.status_code, 200)
        summary = client.get("/api/summary").get_json()
        self.assertGreaterEqual(len(summary), 5)
        self.assertIn(summary[0]["status"], ("compliant", "needs improvement"))

    def test_seeded_data_has_both_statuses(self):
        client = self.app.test_client()
        client.post("/api/login", json={"username": "enro01", "password": DEMO_PASSWORD})
        statuses = {s["status"] for s in client.get("/api/summary").get_json()}
        self.assertEqual(statuses, {"compliant", "needs improvement"})

    def test_seed_logs_one_real_pipeline_run_with_rejects(self):
        client = self.app.test_client()
        client.post("/api/login", json={"username": "enro01", "password": DEMO_PASSWORD})
        runs = client.get("/api/pipeline/runs").get_json()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["source"], "notebook_nov_extra.csv")
        self.assertEqual([s["records_out"] for s in runs[0]["stages"]], [12, 6, 5, 5, 5])
        rejects = client.get(f"/api/pipeline/runs/{runs[0]['run_id']}/rejects").get_json()
        self.assertEqual(len(rejects), 7)


if __name__ == "__main__":
    unittest.main()
