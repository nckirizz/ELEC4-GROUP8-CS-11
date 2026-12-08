import unittest

from tests.test_edit_delete import Base

ROUTE = {"name": "Market loop", "barangay": "Maniboc", "purok": "Purok 3", "day": "Tue",
         "stops": "Maniboc Street; Salvacion Street"}


class TestPuroks(Base):
    def test_lists_barangays_with_purok_counts_and_puroks(self):
        self.login("enro")
        barangays = {b["name"]: b["puroks"] for b in self.client.get("/api/barangays").get_json()}
        self.assertEqual(len(barangays), 32)
        self.assertEqual(barangays["Maniboc"], 8)
        self.assertEqual(barangays["Baay"], 0)
        puroks = self.client.get("/api/puroks?barangay=Maniboc").get_json()
        self.assertEqual([p["name"] for p in puroks][:3], ["Purok 1", "Purok 2", "Purok 3"])
        self.assertEqual(len(self.client.get("/api/puroks").get_json()), 32)

    def test_officer_can_add_a_purok_then_collections_accept_it(self):
        self.login("officer")
        res = self.client.post("/api/puroks", json={"barangay": "baay", "name": "purok 1"})
        self.assertEqual(res.status_code, 201)
        self.assertEqual((res.get_json()["barangay"], res.get_json()["name"]), ("Baay", "Purok 1"))
        res = self.client.post("/api/collections", json={"date": "2026-11-02", "barangay": "Baay",
                               "purok": "Purok 1", "waste_type": "recyclable", "weight_kg": 10})
        self.assertEqual(res.status_code, 201)

    def test_officer_can_rename_a_purok_and_old_records_follow(self):
        self.login("officer")
        puroks = self.client.get("/api/puroks?barangay=Maniboc").get_json()
        target = next(p for p in puroks if p["name"] == "Purok 3")
        self.client.post("/api/collections", json={"date": "2026-11-02", "barangay": "Maniboc",
                         "purok": "Purok 3", "waste_type": "recyclable", "weight_kg": 10})
        before = self.client.get("/api/collections?barangay=Maniboc&purok=Purok 3").get_json()
        res = self.client.put("/api/puroks/%d" % target["id"], json={"name": "purok 3 (mayor street area)"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["name"], "Purok 3 (Mayor Street Area)")
        after = self.client.get("/api/collections?barangay=Maniboc&purok=Purok 3 (Mayor Street Area)").get_json()
        self.assertEqual(len(after), len(before))
        self.assertTrue(after)

    def test_rename_purok_validation_and_roles(self):
        self.login("officer")
        puroks = self.client.get("/api/puroks?barangay=Maniboc").get_json()
        one, two = puroks[0], puroks[1]
        self.assertEqual(self.client.put("/api/puroks/%d" % one["id"], json={"name": ""}).status_code, 400)
        self.assertEqual(self.client.put("/api/puroks/%d" % one["id"], json={"name": "x" * 41}).status_code, 400)
        self.assertEqual(self.client.put("/api/puroks/%d" % one["id"], json={"name": two["name"]}).status_code, 409)
        self.assertEqual(self.client.put("/api/puroks/99999", json={"name": "Purok 9"}).status_code, 404)
        self.assertEqual(self.client.put("/api/puroks/%d" % one["id"], data="x").status_code, 400)
        self.client.post("/api/logout")
        self.login("collector")
        self.assertEqual(self.client.put("/api/puroks/%d" % one["id"], json={"name": "Z"}).status_code, 403)

    def test_add_purok_validation_duplicates_and_roles(self):
        self.login("officer")
        self.assertEqual(self.client.post("/api/puroks", json={"barangay": "Maniboc", "name": "Purok 1"}).status_code, 409)
        self.assertEqual(self.client.post("/api/puroks", json={"barangay": "Atlantis", "name": "Purok 1"}).status_code, 400)
        self.assertEqual(self.client.post("/api/puroks", json={"barangay": "Baay", "name": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/puroks", json={"barangay": "Baay", "name": "x" * 41}).status_code, 400)
        self.login("collector")
        self.assertEqual(self.client.post("/api/puroks", json={"barangay": "Baay", "name": "Purok 1"}).status_code, 403)


class TestRoutes(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")

    def create(self, **over):
        return self.client.post("/api/routes", json={**ROUTE, **over})

    def test_create_list_edit_delete(self):
        res = self.create()
        self.assertEqual(res.status_code, 201)
        rid = res.get_json()["id"]
        self.assertEqual(res.get_json()["day"], "Tue")
        rows = self.client.get("/api/routes").get_json()
        self.assertEqual([r["name"] for r in rows], ["Market loop"])
        res = self.client.put(f"/api/routes/{rid}", json={**ROUTE, "day": "Fri", "stops": "Luna Street"})
        self.assertEqual((res.status_code, res.get_json()["day"], res.get_json()["stops"]), (200, "Fri", "Luna Street"))
        self.assertEqual(self.client.delete(f"/api/routes/{rid}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/routes/{rid}").status_code, 404)
        self.assertEqual(self.client.put(f"/api/routes/{rid}", json=ROUTE).status_code, 404)

    def test_validation(self):
        for bad in ({"name": ""}, {"day": "Funday"}, {"purok": "Purok 99"}, {"barangay": "Atlantis"},
                    {"stops": "x" * 201}, {"collector_id": "abc"}, {"collector_id": 1}):
            res = self.create(**bad)
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn("error", res.get_json())

    def test_collector_can_be_assigned_and_filtered_as_mine(self):
        collector_id = self.client.get("/api/users").get_json()
        collector_id = [u for u in collector_id if u["role"] == "collector"][0]["id"]
        self.assertEqual(self.create(collector_id=collector_id).status_code, 201)
        self.create(name="Other", purok="Purok 4")
        self.login("collector")
        mine = self.client.get("/api/routes?mine=1").get_json()
        self.assertEqual([r["name"] for r in mine], ["Market loop"])
        self.assertEqual(len(self.client.get("/api/routes").get_json()), 2)

    def test_only_officers_change_routes(self):
        for role in ("collector", "enro"):
            self.login(role)
            self.assertEqual(self.client.post("/api/routes", json=ROUTE).status_code, 403)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/routes").status_code, 401)


if __name__ == "__main__":
    unittest.main()


class TestRouteTime(Base):
    def test_time_defaults_saves_and_updates(self):
        self.login("officer")
        res = self.client.post("/api/routes", json=ROUTE)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.get_json()["time"], "06:00")
        res = self.client.put("/api/routes/%d" % res.get_json()["id"], json=dict(ROUTE, time="07:30"))
        self.assertEqual(res.get_json()["time"], "07:30")

    def test_bad_time_is_rejected(self):
        self.login("officer")
        for bad in ("7:30", "25:00", "06:60", "noon"):
            res = self.client.post("/api/routes", json=dict(ROUTE, time=bad))
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn("time", res.get_json()["error"])
