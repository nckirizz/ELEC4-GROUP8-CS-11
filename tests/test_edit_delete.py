import os
import tempfile
import unittest

from app import create_app
from auth import add_user

GOOD = {"date": "2026-11-02", "barangay": "Poblacion", "purok": "Purok 1", "waste_type": "recyclable", "weight_kg": 45}
VIOLATION = {"recorded_on": "2026-11-03", "barangay": "Poblacion", "purok": "Purok 1", "violation_type": "Mixed waste",
             "description": "Plastic in the wet bin"}


class Base(unittest.TestCase):
    def setUp(self):
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.app = create_app(db, seed=False)
        for role in ("officer", "collector", "enro"):
            add_user(db, role, role.title(), role, "pw-" + role)
        self.client = self.app.test_client()

    def login(self, role):
        self.client.post("/api/logout")
        res = self.client.post("/api/login", json={"username": role, "password": "pw-" + role})
        self.assertEqual(res.status_code, 200)


class TestCollectionEditDelete(Base):
    def setUp(self):
        super().setUp()
        self.login("collector")
        self.client.post("/api/collections", json=GOOD)
        self.client.post("/api/collections", json={**GOOD, "date": "2026-11-09"})
        rows = self.client.get("/api/collections").get_json()     # newest first
        self.id = rows[-1]["id"]                                  # the 2026-11-02 record

    def test_officer_can_edit_a_collection(self):
        self.login("officer")
        res = self.client.put(f"/api/collections/{self.id}", json={**GOOD, "weight_kg": 60})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["weight_kg"], 60)
        rows = {r["id"]: r for r in self.client.get("/api/collections").get_json()}
        self.assertEqual(rows[self.id]["weight_kg"], 60)

    def test_edit_validates_like_add(self):
        self.login("officer")
        for bad in ({**GOOD, "weight_kg": -5}, {**GOOD, "waste_type": "plastic"},
                    {**GOOD, "date": "2999-01-01"}, {**GOOD, "date": "2026-13-45"}, {}):
            res = self.client.put(f"/api/collections/{self.id}", json=bad)
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn("error", res.get_json())

    def test_edit_unknown_id_is_404_and_unknown_barangay_is_400(self):
        self.login("officer")
        self.assertEqual(self.client.put("/api/collections/9999", json=GOOD).status_code, 404)
        res = self.client.put(f"/api/collections/{self.id}", json={**GOOD, "barangay": "Nowhere", "purok": "Purok 1"})
        self.assertEqual(res.status_code, 400)

    def test_edit_into_an_existing_record_is_409(self):
        self.login("officer")
        other = [r for r in self.client.get("/api/collections").get_json() if r["id"] != self.id][0]
        res = self.client.put(f"/api/collections/{self.id}",
                              json={"date": other["collected_on"], "barangay": other["barangay"], "purok": other["purok"],
                                    "waste_type": other["waste_type"], "weight_kg": 10})
        self.assertEqual(res.status_code, 409)

    def test_only_officer_can_edit_or_delete(self):
        for role, expected in (("collector", 403), ("enro", 403)):
            self.login(role)
            self.assertEqual(self.client.put(f"/api/collections/{self.id}", json=GOOD).status_code, expected)
            self.assertEqual(self.client.delete(f"/api/collections/{self.id}").status_code, expected)
        self.client.post("/api/logout")
        self.assertEqual(self.client.delete(f"/api/collections/{self.id}").status_code, 401)

    def test_delete_removes_the_record_and_second_delete_is_404(self):
        self.login("officer")
        self.assertEqual(self.client.delete(f"/api/collections/{self.id}").status_code, 200)
        ids = [r["id"] for r in self.client.get("/api/collections").get_json()]
        self.assertNotIn(self.id, ids)
        self.assertEqual(self.client.delete(f"/api/collections/{self.id}").status_code, 404)


class TestViolationEditDelete(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")
        self.client.post("/api/collections", json=GOOD)
        self.id = self.client.post("/api/violations", json=VIOLATION).get_json()["id"]

    def test_edit_and_resolve(self):
        res = self.client.put(f"/api/violations/{self.id}", json={**VIOLATION, "resolved": True})
        self.assertEqual(res.status_code, 200)
        row = [v for v in self.client.get("/api/violations").get_json() if v["id"] == self.id][0]
        self.assertEqual(row["resolved"], 1)

    def test_edit_validation(self):
        for bad in ({**VIOLATION, "violation_type": ""}, {**VIOLATION, "recorded_on": "nope"},
                    {**VIOLATION, "resolved": "maybe"}, {**VIOLATION, "description": "x" * 201}):
            self.assertEqual(self.client.put(f"/api/violations/{self.id}", json=bad).status_code, 400, bad)
        self.assertEqual(self.client.put("/api/violations/9999", json=VIOLATION).status_code, 404)

    def test_delete_and_permissions(self):
        self.login("collector")
        self.assertEqual(self.client.delete(f"/api/violations/{self.id}").status_code, 403)
        self.login("officer")
        self.assertEqual(self.client.delete(f"/api/violations/{self.id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/violations/{self.id}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
