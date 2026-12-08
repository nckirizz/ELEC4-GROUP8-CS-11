import os
import tempfile
import unittest

from app import create_app
from auth import add_user


def collection(date, barangay, kind, kg):
    return {"date": date, "barangay": barangay, "purok": "Purok 1", "waste_type": kind, "weight_kg": kg}


class TestMonthlyReport(unittest.TestCase):
    def setUp(self):
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.app = create_app(db, seed=False)
        add_user(db, "officer", "Officer", "officer", "pw-officer")
        self.client = self.app.test_client()
        self.client.post("/api/login", json={"username": "officer", "password": "pw-officer"})
        rows = [
            collection("2026-11-02", "Poblacion", "biodegradable", 60),
            collection("2026-11-02", "Poblacion", "residual", 40),
            collection("2026-11-09", "Pangapisan North", "recyclable", 10),
            collection("2026-11-09", "Pangapisan North", "residual", 90),
            collection("2026-10-15", "Poblacion", "residual", 5),
        ]
        for row in rows:
            self.assertEqual(self.client.post("/api/collections", json=row).status_code, 201)
        self.client.post("/api/violations", json={
            "recorded_on": "2026-11-03", "barangay": "Poblacion", "purok": "Purok 1", "violation_type": "Mixed waste"})
        self.client.post("/api/violations", json={
            "recorded_on": "2026-10-20", "barangay": "Poblacion", "purok": "Purok 1", "violation_type": "Burning"})

    def report(self, month="2026-11"):
        return self.client.get(f"/api/reports/monthly?month={month}")

    def test_totals_and_statuses_for_one_month(self):
        data = self.report().get_json()
        self.assertEqual(data["totals"]["total_kg"], 200.0)
        self.assertEqual(data["totals"]["diversion_rate"], 35.0)      # (60 + 10) / 200
        self.assertEqual(data["totals"]["compliant_puroks"], 1)
        self.assertEqual(data["totals"]["barangays"], 2)
        self.assertEqual([b["barangay"] for b in data["barangays"]], ["Pangapisan North", "Poblacion"])
        self.assertEqual(data["totals"]["violations"], 1)             # October one excluded
        by_name = {p["barangay"]: p for p in data["puroks"]}
        self.assertEqual(by_name["Poblacion"]["status"], "compliant")
        self.assertEqual(by_name["Pangapisan North"]["status"], "needs improvement")
        self.assertEqual(data["violation_types"], [{"type": "Mixed waste", "count": 1}])

    def test_other_month_is_separate(self):
        data = self.report("2026-10").get_json()
        self.assertEqual(data["totals"]["total_kg"], 5.0)
        self.assertEqual(data["totals"]["violations"], 1)

    def test_month_with_no_data_is_empty_not_error(self):
        res = self.report("2026-01")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["puroks"], [])
        self.assertEqual(res.get_json()["barangays"], [])
        self.assertEqual(res.get_json()["totals"]["diversion_rate"], 0.0)

    def test_bad_month_is_400(self):
        for bad in ("", "2026-13", "2026-1", "nov-2026", "2026-11-01"):
            self.assertEqual(self.report(bad).status_code, 400, bad)

    def test_december_rolls_into_next_year_correctly(self):
        self.client.post("/api/collections", json=collection("2026-12-01", "Poblacion", "recyclable", 7))
        self.assertEqual(self.report("2026-12").get_json()["totals"]["total_kg"], 7.0)

    def test_months_list_newest_first(self):
        self.assertEqual(self.client.get("/api/reports/months").get_json(), ["2026-11", "2026-10"])

    def test_requires_login_and_page_redirects(self):
        anon = self.app.test_client()
        self.assertEqual(anon.get("/api/reports/monthly?month=2026-11").status_code, 401)
        self.assertEqual(anon.get("/report").status_code, 302)

    def test_report_page_loads_when_logged_in(self):
        res = self.client.get("/report")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Monthly compliance report", res.data)


if __name__ == "__main__":
    unittest.main()
