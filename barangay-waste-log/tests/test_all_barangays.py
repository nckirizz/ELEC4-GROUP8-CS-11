"""Every one of the 32 barangays of Lingayen has puroks, routes, collections and a map centre."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

import api
from app import create_app
from database import BARANGAY_FACTS, BARANGAYS
from seed import AREAS, puroks_for


class TestAllBarangaysHaveData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = os.path.join(tempfile.mkdtemp(), "all.db")
        cls.client = create_app(cls.db, seed=True).test_client()
        cls.client.post("/api/login", json={"username": "officer01", "password": "waste2026"})

    def count_by_barangay(self, table):
        with closing(sqlite3.connect(self.db)) as conn:
            return dict(conn.execute(
                f"SELECT b.name, COUNT(*) FROM {table} t JOIN puroks p ON p.id = t.purok_id "
                "JOIN barangays b ON b.id = p.barangay_id GROUP BY b.name").fetchall())

    def test_every_barangay_has_puroks_routes_and_collections(self):
        barangays = self.client.get("/api/barangays").get_json()
        self.assertEqual(len(barangays), 32)
        self.assertTrue(all(b["puroks"] >= 3 for b in barangays), [b["name"] for b in barangays if b["puroks"] < 3])
        self.assertEqual(set(self.count_by_barangay("routes")), set(BARANGAYS))
        self.assertEqual(set(self.count_by_barangay("collections")), set(BARANGAYS))

    def test_dashboard_and_report_cover_all_32(self):
        summary = self.client.get("/api/summary").get_json()
        self.assertEqual(len({r["barangay"] for r in summary}), 32)
        report = self.client.get("/api/reports/monthly?month=2026-11").get_json()
        self.assertEqual(len(report["barangays"]), 32)

    def test_purok_count_follows_population(self):
        self.assertEqual(puroks_for("Dorongan"), 3)                 # 336 people: the minimum
        self.assertEqual(puroks_for("Baay"), 6)                     # 5,818 people
        self.assertEqual(puroks_for("Poblacion"), 8)                # 12,855 people: the maximum
        for name in BARANGAYS:
            self.assertTrue(3 <= puroks_for(name) <= 8, name)

    def test_every_barangay_is_in_exactly_one_collector_area(self):
        listed = [name for area in AREAS for name in area]
        self.assertEqual(sorted(listed), sorted(BARANGAYS))

    def test_every_centre_is_known_and_inside_lingayen(self):
        south, north, west, east = api.LINGAYEN_BOX
        self.assertEqual(set(BARANGAY_FACTS), set(BARANGAYS))
        for b in self.client.get("/api/barangays").get_json():
            self.assertTrue(south <= b["lat"] <= north and west <= b["lng"] <= east, b["name"])
            self.assertGreater(b["population"], 0)

    def test_officer_can_draw_a_route_in_the_southernmost_barangay(self):
        route = next(r for r in self.client.get("/api/routes").get_json() if r["barangay"] == "Lasip")
        res = self.client.put("/api/routes/%d/path" % route["id"], json={"path": [[15.9409, 120.2541], [15.9415, 120.2550]]})
        self.assertEqual(res.status_code, 200)

    def test_collections_list_can_show_every_record(self):
        rows = self.client.get("/api/collections?limit=10000").get_json()
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(len(rows), conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
