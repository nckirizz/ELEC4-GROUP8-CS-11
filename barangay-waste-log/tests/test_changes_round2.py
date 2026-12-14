"""Second round of changes: phone numbers, contacts, month filter, new pages, October data."""
import unittest

from tests.test_edit_delete import Base
from tests.test_routes_puroks import ROUTE

NEW = {"username": "phone.user", "full_name": "Phone User", "role": "collector", "password": "welcome-123"}


class TestPhones(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")

    def test_phone_is_optional_and_tidied(self):
        res = self.client.post("/api/users", json=NEW)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.get_json()["phone"], "")
        res = self.client.post("/api/users", json={**NEW, "username": "phone.two", "phone": "0917-123-4567"})
        self.assertEqual(res.get_json()["phone"], "0917 123 4567")

    def test_bad_phone_is_rejected(self):
        for bad in ("12345", "+639171234567", "0817 123 4567", "abcdefghijk"):
            res = self.client.post("/api/users", json={**NEW, "phone": bad})
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn("phone", res.get_json()["error"])

    def test_phone_can_be_edited_and_shows_in_contacts_and_routes(self):
        uid = self.client.post("/api/users", json={**NEW, "phone": "09171234567"}).get_json()["id"]
        res = self.client.put("/api/users/%d" % uid, json={"full_name": "Phone User", "role": "collector",
                                                           "phone": "0918 555 0000"})
        self.assertEqual(res.get_json()["phone"], "0918 555 0000")
        contacts = self.client.get("/api/contacts").get_json()
        me = next(c for c in contacts if c["name"] == "Phone User")
        self.assertEqual(me["phone"], "0918 555 0000")
        self.assertNotIn("username", me)
        route = self.client.post("/api/routes", json={**ROUTE, "collector_id": uid}).get_json()
        self.assertEqual(route["collector_phone"], "0918 555 0000")

    def test_contacts_need_login_but_any_role_can_read(self):
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/contacts").status_code, 401)
        self.login("enro")
        rows = self.client.get("/api/contacts").get_json()
        self.assertTrue(any(c["role"] == "officer" for c in rows))


class TestMonthFilter(Base):
    def test_month_filter_and_limit(self):
        self.login("officer")
        for day in ("2026-10-05", "2026-11-05"):
            self.client.post("/api/collections", json={"date": day, "barangay": "Maniboc", "purok": "Purok 1",
                                                       "waste_type": "recyclable", "weight_kg": 10})
        rows = self.client.get("/api/collections?month=2026-10").get_json()
        self.assertEqual([r["collected_on"] for r in rows], ["2026-10-05"])
        self.assertEqual(self.client.get("/api/collections?month=October").status_code, 400)
        self.assertEqual(self.client.get("/api/collections?limit=10001").status_code, 400)
        self.assertEqual(self.client.get("/api/collections?limit=10000").status_code, 200)


class TestPages(Base):
    def test_new_pages_need_login(self):
        for path in ("/collections", "/violations", "/contacts", "/barangays"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 302, path)
            self.assertTrue(res.headers["Location"].endswith("/login"))

    def test_pages_by_role(self):
        self.login("officer")
        for path in ("/collections", "/violations", "/contacts", "/barangays", "/routes"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertIn(b"Add a collection", self.client.get("/collections").data)
        self.client.post("/api/logout")
        self.login("collector")
        for path in ("/collections", "/violations", "/contacts", "/routes"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertIn(b"Log a violation", self.client.get("/violations").data)
        self.assertEqual(self.client.get("/barangays").status_code, 302)     # officers only
        self.client.post("/api/logout")
        self.login("enro")                                                   # ENRO reads, no forms
        self.assertNotIn(b"Add a collection", self.client.get("/collections").data)
        self.assertNotIn(b"Log a violation", self.client.get("/violations").data)
        self.assertEqual(self.client.get("/barangays").status_code, 302)

    def test_title_and_login_page(self):
        res = self.client.get("/login")
        self.assertIn(b"EcoTrack", res.data)
        self.assertNotIn(b"Libsong East", res.data)      # login page no longer lists barangays
        self.assertIn(b"qtip", res.data)

    def test_enro_home_has_no_weather_call(self):
        self.login("enro")
        html = self.client.get("/").data
        self.assertIn(b'ROLE = "enro"', html)
        self.assertNotIn(b"loadWeather", html.split(b'if (ROLE === "collector")')[0][-200:])
        self.assertIn(b'loadWeather("")', html)          # only the collector branch loads weather


class TestPurokNames(Base):
    def test_purok_number_gets_a_space(self):
        self.login("officer")
        res = self.client.post("/api/puroks", json={"barangay": "Baay", "name": "purok1"})
        self.assertEqual(res.get_json()["name"], "Purok 1")
        res = self.client.put("/api/puroks/%d" % res.get_json()["id"], json={"name": "PUROK   2"})
        self.assertEqual(res.get_json()["name"], "Purok 2")


class TestSeedHasOctober(unittest.TestCase):
    def test_october_and_november_and_phones(self):
        import os, tempfile
        from app import create_app
        db = os.path.join(tempfile.mkdtemp(), "s.db")
        app = create_app(db, seed=True)
        c = app.test_client()
        c.post("/api/login", json={"username": "officer01", "password": "waste2026"})
        self.assertEqual(c.get("/api/reports/months").get_json(), ["2026-11", "2026-10"])
        self.assertGreater(len(c.get("/api/collections?month=2026-10&limit=10000").get_json()), 200)
        contacts = c.get("/api/contacts").get_json()
        self.assertEqual(len(contacts), 60)
        self.assertTrue(all(x["phone"].startswith("0900 000") for x in contacts))


if __name__ == "__main__":
    unittest.main()


class TestDeletePurok(Base):
    def test_empty_purok_can_be_deleted_with_its_routes(self):
        self.login("officer")
        pid = self.client.post("/api/puroks", json={"barangay": "Aliwekwek", "name": "Purok 1"}).get_json()["id"]
        self.client.post("/api/routes", json={"name": "Test", "barangay": "Aliwekwek", "purok": "Purok 1", "day": "Mon"})
        res = self.client.delete("/api/puroks/%d" % pid)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["routes_removed"], 1)
        self.assertEqual(self.client.get("/api/puroks?barangay=Aliwekwek").get_json(), [])
        self.assertEqual(self.client.delete("/api/puroks/%d" % pid).status_code, 404)

    def test_purok_with_records_is_kept(self):
        self.login("officer")
        self.client.post("/api/collections", json={"date": "2026-11-02", "barangay": "Maniboc", "purok": "Purok 2",
                                                   "waste_type": "recyclable", "weight_kg": 5})
        pid = next(p["id"] for p in self.client.get("/api/puroks?barangay=Maniboc").get_json() if p["name"] == "Purok 2")
        res = self.client.delete("/api/puroks/%d" % pid)
        self.assertEqual(res.status_code, 409)
        self.assertIn("rename", res.get_json()["error"])

    def test_only_officers_delete(self):
        self.login("collector")
        self.assertEqual(self.client.delete("/api/puroks/1").status_code, 403)


class TestCollectorArea(Base):
    def test_area_saved_validated_and_used_for_routes(self):
        self.login("officer")
        res = self.client.post("/api/users", json={**NEW, "area": ["maniboc", "Pangapisan North"]})
        self.assertEqual(res.status_code, 201)
        uid = res.get_json()["id"]
        self.assertEqual(res.get_json()["area"], ["Maniboc", "Pangapisan North"])
        bad = self.client.post("/api/users", json={**NEW, "username": "x.two", "area": ["Atlantis"]})
        self.assertEqual(bad.status_code, 400)
        # a route in his area is fine, one outside it is refused with his area in the message
        ok = self.client.post("/api/routes", json={**ROUTE, "collector_id": uid})     # ROUTE is in Maniboc
        self.assertEqual(ok.status_code, 201)
        far = self.client.post("/api/routes", json={**ROUTE, "barangay": "Poblacion", "purok": "Purok 1", "collector_id": uid})
        self.assertEqual(far.status_code, 400)
        self.assertIn("only covers Maniboc, Pangapisan North", far.get_json()["error"])

    def test_officers_have_no_area_and_me_shows_area(self):
        self.login("officer")
        res = self.client.post("/api/users", json={**NEW, "username": "o.new", "role": "officer", "area": ["Maniboc"]})
        self.assertEqual(res.get_json()["area"], [])
        self.assertEqual(self.client.get("/api/me").get_json()["area"], [])

    def test_seed_gives_collectors_neighbouring_barangays(self):
        import os, tempfile
        from app import create_app
        app = create_app(os.path.join(tempfile.mkdtemp(), "a.db"), seed=True)
        c = app.test_client()
        c.post("/api/login", json={"username": "officer01", "password": "waste2026"})
        users = {u["username"]: u for u in c.get("/api/users").get_json()}
        self.assertEqual(users["collector01"]["area"], ["Maniboc", "Pangapisan North", "Pangapisan Sur", "Dorongan"])
        self.assertEqual(users["collector20"]["area"], ["Estanza", "Sabangan"])
        covered = {b for u in users.values() if u["role"] == "collector" for b in u["area"]}
        self.assertEqual(len(covered), 32)                         # every barangay has collectors
        routes = c.get("/api/routes").get_json()
        for r in routes:                                           # every seeded route respects the areas
            who = next(u for u in users.values() if u["id"] == r["collector_id"])
            self.assertIn(r["barangay"], who["area"])
        slots = [(r["collector_id"], r["day"], r["time"]) for r in routes]
        self.assertEqual(len(slots), len(set(slots)))             # no collector has two routes at the same time


class TestCollectorOwnPuroks(unittest.TestCase):
    def setUp(self):
        import os, tempfile
        from app import create_app
        self.client = create_app(os.path.join(tempfile.mkdtemp(), "o.db"), seed=True).test_client()
        self.client.post("/api/login", json={"username": "collector01", "password": "waste2026"})

    def my_puroks(self):
        """(barangay, purok) of every route collector01 has."""
        return {(r["barangay"], r["purok"]) for r in self.client.get("/api/routes?mine=1").get_json()}

    def test_collector_logs_only_on_his_routes(self):
        mine = self.client.get("/api/puroks?mine=1").get_json()
        expected = self.my_puroks()
        self.assertTrue(expected)
        self.assertEqual({(p["barangay"], p["name"]) for p in mine}, expected)
        self.assertTrue(all(b in ("Maniboc", "Pangapisan North", "Pangapisan Sur", "Dorongan") for b, _ in expected))
        barangay, purok = sorted(expected)[0]
        ok = self.client.post("/api/collections", json={"date": "2026-12-01", "barangay": barangay, "purok": purok,
                                                        "waste_type": "recyclable", "weight_kg": 5})
        self.assertEqual(ok.status_code, 201)
        no = self.client.post("/api/collections", json={"date": "2026-12-01", "barangay": "Poblacion", "purok": "Purok 1",
                                                        "waste_type": "recyclable", "weight_kg": 5})
        self.assertEqual(no.status_code, 403)
        no = self.client.post("/api/violations", json={"recorded_on": "2026-12-01", "barangay": "Poblacion",
                                                       "purok": "Purok 1", "violation_type": "Mixed waste"})
        self.assertEqual(no.status_code, 403)

    def test_collector_sees_only_his_puroks(self):
        rows = self.client.get("/api/collections?limit=10000").get_json()
        mine = self.my_puroks()
        self.assertTrue(rows)
        self.assertEqual({(r["barangay"], r["purok"]) for r in rows}, mine)
        self.assertTrue(all((v["barangay"], v["purok"]) in mine for v in self.client.get("/api/violations").get_json()))

    def test_officer_still_sees_everything(self):
        self.client.post("/api/logout")
        self.client.post("/api/login", json={"username": "officer01", "password": "waste2026"})
        import sqlite3
        db = sqlite3.connect(self.client.application.config["DATABASE_PATH"])
        total = db.execute("SELECT COUNT(*) FROM collections").fetchone()[0]
        db.close()
        rows = self.client.get("/api/collections?limit=10000").get_json()
        self.assertEqual(len(rows), total)
        self.assertEqual(len({r["barangay"] for r in rows}), 32)      # all 32 barangays have collections


class TestRouteDone(TestCollectorOwnPuroks):
    def my_route(self):
        return self.client.get("/api/routes?mine=1").get_json()[0]

    def test_collector_marks_his_route_done_and_can_undo(self):
        r = self.my_route()
        self.assertIsNone(r["done_today"])
        res = self.client.post("/api/routes/%d/done" % r["id"])
        self.assertEqual(res.status_code, 201)
        self.assertRegex(res.get_json()["done_at"], r"^\d\d:\d\d$")
        self.assertEqual(self.client.post("/api/routes/%d/done" % r["id"]).status_code, 409)   # once a day
        self.assertIsNotNone(self.my_route()["done_today"])
        self.assertEqual(self.client.delete("/api/routes/%d/done" % r["id"]).status_code, 200)
        self.assertIsNone(self.my_route()["done_today"])

    def test_not_someone_elses_route_and_enro_cannot(self):
        other = next(r for r in self.client.get("/api/routes").get_json() if r["collector_id"] != self.my_route()["collector_id"])
        self.assertEqual(self.client.post("/api/routes/%d/done" % other["id"]).status_code, 403)
        self.assertEqual(self.client.post("/api/routes/99999/done").status_code, 404)
        self.client.post("/api/logout")
        self.client.post("/api/login", json={"username": "enro01", "password": "waste2026"})
        self.assertEqual(self.client.post("/api/routes/%d/done" % other["id"]).status_code, 403)


class TestFinishRouteSavesCollections(TestCollectorOwnPuroks):
    def test_weights_become_collections_for_today(self):
        r = self.client.get("/api/routes?mine=1").get_json()[0]
        res = self.client.post("/api/routes/%d/done" % r["id"], json={"weights": {"biodegradable": "120", "recyclable": 40, "residual": ""}})
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual(sorted(x["waste_type"] for x in body["saved"]), ["biodegradable", "recyclable"])
        rows = self.client.get("/api/collections?barangay=%s&purok=%s" % (r["barangay"], r["purok"])).get_json()
        today = [x for x in rows if x["collected_on"] == body["done_on"]]
        self.assertEqual(sorted((x["waste_type"], x["weight_kg"]) for x in today), [("biodegradable", 120.0), ("recyclable", 40.0)])

    def test_bad_weight_saves_nothing(self):
        r = self.client.get("/api/routes?mine=1").get_json()[0]
        res = self.client.post("/api/routes/%d/done" % r["id"], json={"weights": {"biodegradable": "100", "special": "-5"}})
        self.assertEqual(res.status_code, 400)
        self.assertIn("special", res.get_json()["error"])
        self.assertIsNone(self.client.get("/api/routes?mine=1").get_json()[0]["done_today"])
        self.assertEqual(self.client.post("/api/routes/%d/done" % r["id"], json={"weights": {"plastic": 3}}).status_code, 400)


class TestSummaryMonth(Base):
    def test_summary_can_be_limited_to_a_month(self):
        self.login("officer")
        for day, kg in (("2026-10-05", 10), ("2026-11-05", 30)):
            self.client.post("/api/collections", json={"date": day, "barangay": "Maniboc", "purok": "Purok 1",
                                                       "waste_type": "recyclable", "weight_kg": kg})
        total = lambda q: sum(r["total_kg"] for r in self.client.get("/api/summary" + q).get_json())
        self.assertEqual(total(""), 40)
        self.assertEqual(total("?month=2026-10"), 10)
        self.assertEqual(total("?month=2026-11"), 30)
        self.assertEqual(self.client.get("/api/summary?month=Nov").status_code, 400)


class TestUndoRemovesTapCollections(TestCollectorOwnPuroks):
    def test_undo_removes_only_the_kilos_from_that_tap(self):
        r = self.client.get("/api/routes?mine=1").get_json()[0]
        day = self.client.post("/api/routes/%d/done" % r["id"], json={"weights": {"biodegradable": 50}}).get_json()["done_on"]
        self.client.post("/api/collections", json={"date": day, "barangay": r["barangay"], "purok": r["purok"],
                                                   "waste_type": "recyclable", "weight_kg": 7})   # typed in by hand
        res = self.client.delete("/api/routes/%d/done" % r["id"])
        self.assertEqual(res.get_json()["collections_removed"], 1)
        left = [x["waste_type"] for x in self.client.get("/api/collections?barangay=%s&purok=%s" % (r["barangay"], r["purok"])).get_json()
                if x["collected_on"] == day]
        self.assertEqual(left, ["recyclable"])


class TestLingayenTime(Base):
    def test_today_is_worked_out_in_philippine_time(self):
        """At 06:30 in Lingayen it is still 22:30 yesterday in UTC (Render's clock): today's date must pass."""
        from datetime import datetime, timezone
        from unittest import mock
        import pipeline.validate as v
        fake_utc = datetime(2026, 12, 9, 22, 30, tzinfo=timezone.utc)          # = Dec 10, 06:30 in Lingayen

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return fake_utc.astimezone(tz) if tz else fake_utc.replace(tzinfo=None)
        with mock.patch.object(v, "datetime", Clock):
            self.assertEqual(v.today_in_lingayen().isoformat(), "2026-12-10")

    def test_future_violation_is_rejected(self):
        self.login("officer")
        res = self.client.post("/api/violations", json={"recorded_on": "2099-01-01", "barangay": "Maniboc",
                                                        "purok": "Purok 1", "violation_type": "Mixed waste"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("future", res.get_json()["error"])


class TestDeleteCollectorAfterDone(TestCollectorOwnPuroks):
    def test_collector_who_finished_a_route_can_still_be_deleted(self):
        r = self.client.get("/api/routes?mine=1").get_json()[0]
        self.client.post("/api/routes/%d/done" % r["id"], json={"weights": {"recyclable": 3}})
        self.client.post("/api/logout")
        self.client.post("/api/login", json={"username": "officer01", "password": "waste2026"})
        uid = next(u["id"] for u in self.client.get("/api/users").get_json() if u["username"] == "collector01")
        self.assertEqual(self.client.delete("/api/users/%d" % uid).status_code, 200)
        route = next(x for x in self.client.get("/api/routes").get_json() if x["id"] == r["id"])
        self.assertIsNone(route["collector_id"])
        self.assertIsNotNone(route["done_today"])          # the day's record is kept


class TestDrawnRoutePath(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")
        self.rid = self.client.post("/api/routes", json=ROUTE).get_json()["id"]

    def test_officer_saves_and_clears_a_drawn_line(self):
        line = [[16.0290, 120.2205], [16.0286, 120.2215], [16.0279, 120.2219]]
        res = self.client.put("/api/routes/%d/path" % self.rid, json={"path": line})
        self.assertEqual(res.status_code, 200)
        route = next(r for r in self.client.get("/api/routes").get_json() if r["id"] == self.rid)
        self.assertEqual(route["path"], line)
        self.assertEqual(self.client.put("/api/routes/%d/path" % self.rid, json={"path": []}).status_code, 200)
        route = next(r for r in self.client.get("/api/routes").get_json() if r["id"] == self.rid)
        self.assertEqual(route["path"], [])

    def test_bad_lines_are_refused(self):
        url = "/api/routes/%d/path" % self.rid
        for body in ({"path": [[16.02, 120.22]]}, {"path": [[16.02, 120.22], ["x", 1]]},
                     {"path": [[16.02, 120.22], [14.6, 121.0]]}, {"path": "16,120"}, {}):
            self.assertEqual(self.client.put(url, json=body).status_code, 400, body)
        self.assertEqual(self.client.put("/api/routes/99999/path", json={"path": []}).status_code, 404)

    def test_only_officers_draw(self):
        self.client.post("/api/logout")
        self.login("collector")
        self.assertEqual(self.client.put("/api/routes/%d/path" % self.rid,
                                         json={"path": [[16.02, 120.22], [16.021, 120.221]]}).status_code, 403)


class TestLateRoutes(Base):
    """Missed-route alert: today's routes not done 2 hours after their start (Lingayen time)."""
    def setUp(self):
        super().setUp()
        self.login("officer")

    def at(self, hour, minute=0):
        from datetime import datetime
        from unittest import mock
        import api
        fake = datetime(2026, 12, 14, hour, minute, tzinfo=api.MANILA)          # a Monday
        clock = type("Clock", (datetime,), {"now": classmethod(lambda cls, tz=None: fake.astimezone(tz) if tz else fake)})
        return mock.patch.object(api, "datetime", clock)

    def test_late_only_after_two_hours_and_until_done(self):
        rid = self.client.post("/api/routes", json={**ROUTE, "day": "Mon", "time": "06:00"}).get_json()["id"]
        with self.at(7, 59):
            self.assertEqual(self.client.get("/api/routes/late").get_json()["late"], [])
        with self.at(9, 30):
            body = self.client.get("/api/routes/late").get_json()
            self.assertEqual(body["day"], "Mon")
            self.assertEqual([(r["id"], r["minutes_late"]) for r in body["late"]], [(rid, 90)])
            self.client.post("/api/routes/%d/done" % rid)
            self.assertEqual(self.client.get("/api/routes/late").get_json()["late"], [])

    def test_other_days_and_roles(self):
        self.client.post("/api/routes", json={**ROUTE, "day": "Tue", "time": "06:00"})
        with self.at(12):
            body = self.client.get("/api/routes/late").get_json()
            self.assertEqual((body["scheduled_today"], body["late"]), (0, []))
        self.client.post("/api/logout")
        self.login("collector")
        self.assertEqual(self.client.get("/api/routes/late").status_code, 403)
        self.client.post("/api/logout")
        self.login("enro")
        self.assertEqual(self.client.get("/api/routes/late").status_code, 200)
