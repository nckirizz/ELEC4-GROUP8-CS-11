"""Excel downloads: real .xlsx files, the same filters and permissions as the lists on screen."""
import io
import os
import tempfile
import unittest
from datetime import datetime

from openpyxl import load_workbook

from app import create_app

HEAD = 5                     # title block takes rows 1-4; the table header is row 5


class TestExcel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(os.path.join(tempfile.mkdtemp(), "x.db"), seed=True)

    def login(self, username):
        client = self.app.test_client()
        client.post("/api/login", json={"username": username, "password": "waste2026"})
        return client

    def book(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn(".xlsx", response.headers["Content-Disposition"])
        return load_workbook(io.BytesIO(response.data))

    def test_collections_file_matches_the_filters(self):
        c = self.login("officer01")
        ws = self.book(c.get("/api/collections.xlsx?barangay=Maniboc&month=2026-11")).active
        self.assertEqual([x.value for x in ws[HEAD]], ["Date", "Barangay", "Purok", "Waste type", "Weight"])
        data = [r for r in ws.iter_rows(min_row=HEAD + 1, values_only=True) if r[1]]
        expected = c.get("/api/collections?barangay=Maniboc&month=2026-11&limit=10000").get_json()
        self.assertEqual(len(data), len(expected))
        self.assertTrue(all(r[1] == "Maniboc" for r in data))
        self.assertIsInstance(data[0][0], datetime)              # real dates, not text
        self.assertEqual(ws.cell(HEAD + 1, 1).number_format, "mmm d, yyyy")
        self.assertGreaterEqual(ws.column_dimensions["A"].width, 14)   # wide enough: no #####
        self.assertEqual(ws.freeze_panes, f"A{HEAD + 1}")
        self.assertTrue(str(ws.cell(HEAD + len(data) + 1, 5).value).startswith("=SUM("))   # totals row

    def test_collector_gets_only_his_puroks(self):
        ws = self.book(self.login("collector01").get("/api/collections.xlsx")).active
        areas = {(r[1], r[2]) for r in ws.iter_rows(min_row=HEAD + 1, values_only=True) if r[1] and r[0] != "Total"}
        routes = self.login("collector01").get("/api/routes?mine=1").get_json()
        self.assertEqual(areas, {(r["barangay"], r["purok"]) for r in routes})

    def test_violations_file_and_status_filter(self):
        ws = self.book(self.login("officer01").get("/api/violations.xlsx?status=open")).active
        statuses = {r[5] for r in ws.iter_rows(min_row=HEAD + 1, values_only=True) if r[0]}
        self.assertEqual(statuses, {"Open"})
        self.assertEqual(self.login("officer01").get("/api/violations.xlsx?status=maybe").status_code, 400)

    def test_monthly_report_workbook(self):
        wb = self.book(self.login("enro01").get("/api/reports/monthly.xlsx?month=2026-11"))
        self.assertEqual(wb.sheetnames, ["Summary", "Barangays", "Puroks", "Violations by type"])
        puroks = [r for r in wb["Puroks"].iter_rows(min_row=HEAD + 1, values_only=True) if r[1]]
        on_screen = self.login("enro01").get("/api/reports/monthly?month=2026-11").get_json()["puroks"]
        self.assertEqual(len(puroks), len(on_screen))
        self.assertGreater(len(puroks), 100)                     # every barangay has puroks with data
        self.assertLessEqual(puroks[0][7], 1)                    # diversion rate stored as a fraction (shown as %)

    def test_permissions_and_bad_month(self):
        self.assertEqual(self.app.test_client().get("/api/collections.xlsx").status_code, 401)
        self.assertEqual(self.login("collector01").get("/api/reports/monthly.xlsx?month=2026-11").status_code, 403)
        self.assertEqual(self.login("officer01").get("/api/reports/monthly.xlsx?month=November").status_code, 400)
        self.assertEqual(self.login("officer01").get("/api/collections.xlsx?month=Nov").status_code, 400)


if __name__ == "__main__":
    unittest.main()
