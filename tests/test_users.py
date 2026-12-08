import unittest

from tests.test_edit_delete import Base

NEW = {"username": "new.collector", "full_name": "New Collector", "role": "collector",
       "password": "welcome-123"}


class TestUsers(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")

    def test_new_user_can_log_in_straight_away(self):
        res = self.client.post("/api/users", json=NEW)
        self.assertEqual(res.status_code, 201)
        self.assertNotIn("password", res.get_json())
        self.client.post("/api/logout")
        login = self.client.post("/api/login", json={"username": "new.collector", "password": "welcome-123"})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.get("/api/me").get_json()["role"], "collector")

    def test_create_validation(self):
        for bad in ({**NEW, "username": "AB"}, {**NEW, "username": "has space"},
                    {**NEW, "full_name": "x"}, {**NEW, "role": "admin"},
                    {**NEW, "password": "short"}, {k: v for k, v in NEW.items() if k != "password"}):
            res = self.client.post("/api/users", json=bad)
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn("error", res.get_json())

    def test_duplicate_username_is_409_even_with_other_capitals(self):
        self.assertEqual(self.client.post("/api/users", json=NEW).status_code, 201)
        self.assertEqual(self.client.post("/api/users", json={**NEW, "username": "NEW.collector"}).status_code, 409)

    def test_only_officers_manage_users(self):
        for role in ("collector", "enro"):
            self.login(role)
            self.assertEqual(self.client.get("/api/users").status_code, 403)
            self.assertEqual(self.client.post("/api/users", json=NEW).status_code, 403)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/users").status_code, 401)

    def test_list_never_shows_password_hashes(self):
        rows = self.client.get("/api/users").get_json()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all("password" not in key for r in rows for key in r))

    def test_edit_name_role_and_password(self):
        uid = self.client.post("/api/users", json=NEW).get_json()["id"]
        res = self.client.put(f"/api/users/{uid}", json={"full_name": "Renamed Person", "role": "enro",
                                                         "password": "another-pass-1"})
        self.assertEqual(res.status_code, 200)
        self.client.post("/api/logout")
        self.assertEqual(self.client.post("/api/login", json={"username": "new.collector",
                                                              "password": "welcome-123"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"username": "new.collector",
                                                              "password": "another-pass-1"}).status_code, 200)
        self.assertEqual(self.client.get("/api/me").get_json()["role"], "enro")

    def test_edit_without_password_keeps_the_old_one(self):
        uid = self.client.post("/api/users", json=NEW).get_json()["id"]
        self.client.put(f"/api/users/{uid}", json={"full_name": "Same Person", "role": "collector"})
        self.client.post("/api/logout")
        self.assertEqual(self.client.post("/api/login", json={"username": "new.collector",
                                                              "password": "welcome-123"}).status_code, 200)

    def test_delete_user_and_unknown_id(self):
        uid = self.client.post("/api/users", json=NEW).get_json()["id"]
        self.assertEqual(self.client.delete(f"/api/users/{uid}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/users/{uid}").status_code, 404)
        self.assertEqual(self.client.put("/api/users/9999", json=NEW).status_code, 404)

    def test_cannot_delete_yourself_or_the_last_officer(self):
        me = self.client.get("/api/me").get_json()["id"]
        res = self.client.delete(f"/api/users/{me}")
        self.assertEqual(res.status_code, 409)
        res = self.client.put(f"/api/users/{me}", json={"full_name": "Officer", "role": "enro"})
        self.assertEqual(res.status_code, 409)


if __name__ == "__main__":
    unittest.main()
