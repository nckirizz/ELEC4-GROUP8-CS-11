import os
import tempfile
import unittest

from app import create_app
from auth import add_user

GOOD = {"date": "2026-11-02", "barangay": "Poblacion", "purok": "Purok 1", "waste_type": "recyclable", "weight_kg": 45}


class TestApi(unittest.TestCase):
    def setUp(self):
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.app = create_app(db, seed=False)
        for role in ("officer", "collector", "enro"):
            add_user(db, role, role.title(), role, "pw-" + role)
        self.client = self.app.test_client()
        self.login("collector")

    def login(self, role):
        res = self.client.post("/api/login", json={"username": role, "password": "pw-" + role})
        self.assertEqual(res.status_code, 200)

    def post(self, payload=None, url="/api/collections"):
        return self.client.post(url, json=GOOD if payload is None else payload)

    def test_add_collection_returns_201_and_cleaned_record(self):
        res = self.post({**GOOD, "barangay": " poblacion ", "purok": "Purok 1", "date": "11/02/2026"})
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual((body["barangay"], body["date"]), ("Poblacion", "2026-11-02"))

    def test_negative_weight_is_400(self):
        res = self.post({**GOOD, "weight_kg": -5})
        self.assertEqual(res.status_code, 400)
        self.assertIn("weight_kg", res.get_json()["error"])

    def test_unknown_waste_type_is_400(self):
        self.assertEqual(self.post({**GOOD, "waste_type": "plastic"}).status_code, 400)

    def test_future_date_is_400(self):
        res = self.post({**GOOD, "date": "2099-01-01"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("future", res.get_json()["error"])

    def test_missing_field_is_400(self):
        self.assertEqual(self.post({"date": "2026-11-02"}).status_code, 400)

    def test_non_json_body_is_400(self):
        res = self.client.post("/api/collections", data="not json",
                               content_type="text/plain")
        self.assertEqual(res.status_code, 400)

    def test_duplicate_is_409(self):
        self.post()
        self.assertEqual(self.post().status_code, 409)

    def test_list_filters_and_validates_limit(self):
        self.post()
        self.post({**GOOD, "waste_type": "residual", "weight_kg": 10})
        rows = self.client.get("/api/collections?waste_type=residual").get_json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.client.get("/api/collections?limit=abc").status_code, 400)
        self.assertEqual(self.client.get("/api/collections?limit=0").status_code, 400)
        self.assertEqual(self.client.get("/api/collections?waste_type=plastic").status_code, 400)

    def test_barangay_list_is_the_32_real_ones(self):
        names = [b["name"] for b in self.client.get("/api/barangays").get_json()]
        self.assertEqual(len(names), 32)
        self.assertIn("Poblacion", names)
        self.assertEqual(names, sorted(names))

    def test_collection_for_an_unknown_barangay_is_400(self):
        res = self.post({**GOOD, "barangay": "Atlantis", "purok": "Purok 1"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.get_json()["error"], "unknown barangay or purok")
        self.assertEqual(len(self.client.get("/api/barangays").get_json()), 32)
        res = self.post({**GOOD, "purok": "Purok 99"})
        self.assertEqual(res.status_code, 400)

    def test_violation_needs_known_barangay(self):
        bad = {"recorded_on": "2026-11-03", "barangay": "Atlantis", "purok": "Purok 1", "violation_type": "Mixed waste"}
        self.assertEqual(self.post(bad, "/api/violations").status_code, 400)

    def test_violation_saved_and_counted_in_summary(self):
        self.post()
        good = {"recorded_on": "2026-11-03", "barangay": "poblacion", "purok": "Purok 1", "violation_type": "Mixed waste"}
        self.assertEqual(self.post(good, "/api/violations").status_code, 201)
        self.assertEqual(len(self.client.get("/api/violations").get_json()), 1)
        summary = self.client.get("/api/summary").get_json()
        self.assertEqual(summary[0]["violations"], 1)
        self.assertEqual(summary[0]["status"], "compliant")

    def test_violation_rejects_bad_date_and_long_text(self):
        self.post()
        base = {"recorded_on": "2026-11-03", "barangay": "Poblacion", "purok": "Purok 1", "violation_type": "x"}
        self.assertEqual(self.post({**base, "recorded_on": "nope"}, "/api/violations").status_code, 400)
        self.assertEqual(self.post({**base, "violation_type": "x" * 61}, "/api/violations").status_code, 400)

    def test_summary_empty_before_any_data(self):
        self.assertEqual(self.client.get("/api/summary").get_json(), [])

    def test_pipeline_runs_endpoint(self):
        self.assertEqual(self.client.get("/api/pipeline/runs").status_code, 200)

    def test_logged_out_requests_get_401(self):
        anon = self.app.test_client()
        self.assertEqual(anon.get("/api/summary").status_code, 401)
        self.assertEqual(anon.post("/api/collections", json=GOOD).status_code, 401)

    def test_wrong_password_and_missing_fields(self):
        anon = self.app.test_client()
        self.assertEqual(anon.post("/api/login", json={"username": "enro", "password": "x"}).status_code, 401)
        self.assertEqual(anon.post("/api/login", json={"username": "enro"}).status_code, 400)
        self.assertEqual(anon.post("/api/login", json={"username": "nobody", "password": "x"}).status_code, 401)

    def test_enro_can_read_but_not_write(self):
        self.client.post("/api/logout")
        self.login("enro")
        self.assertEqual(self.client.get("/api/summary").status_code, 200)
        self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.post({}, "/api/violations").status_code, 403)

    def test_officer_can_write(self):
        self.client.post("/api/logout")
        self.login("officer")
        self.assertEqual(self.post().status_code, 201)

    def test_me_and_logout(self):
        self.assertEqual(self.client.get("/api/me").get_json()["role"], "collector")
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/me").status_code, 401)


if __name__ == "__main__":
    unittest.main()
