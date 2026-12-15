"""Messages inside EcoTrack: the chat icon, who may message whom, unread counts, reminders."""
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime
from unittest import mock

import api
from tests.test_edit_delete import Base
from tests.test_routes_puroks import ROUTE


class MessagesBase(Base):
    def setUp(self):
        super().setUp()
        self.login("officer")
        self.ids = {u["username"]: u["id"] for u in self.client.get("/api/users").get_json()}

    def make_user(self, username, role):
        res = self.client.post("/api/users", json={"username": username, "full_name": username.title(),
                                                   "role": role, "password": "welcome-123"})
        return res.get_json()["id"]

    def as_user(self, username):
        self.client.post("/api/logout")
        self.client.post("/api/login", json={"username": username, "password": "welcome-123"})

    def at(self, hour, minute=0):
        fake = datetime(2026, 12, 14, hour, minute, tzinfo=api.MANILA)          # a Monday
        clock = type("Clock", (datetime,), {"now": classmethod(lambda cls, tz=None: fake.astimezone(tz) if tz else fake)})
        return mock.patch.object(api, "datetime", clock)


class TestChat(MessagesBase):
    def test_send_read_and_reply(self):
        pedro = self.make_user("pedro", "collector")
        res = self.client.post("/api/messages", json={"to": [pedro], "body": "  Please check   Purok 2  "})
        self.assertEqual((res.status_code, res.get_json()["sent"]), (201, 1))

        self.as_user("pedro")
        self.assertEqual(self.client.get("/api/messages/unread").get_json(), {"unread": 1})
        threads = self.client.get("/api/messages").get_json()
        self.assertEqual((threads[0]["name"], threads[0]["unread"], threads[0]["last"]), ("Officer", 1, "Please check Purok 2"))
        officer_id = threads[0]["user_id"]
        chat = self.client.get(f"/api/messages/with/{officer_id}").get_json()
        self.assertEqual([(m["body"], m["mine"]) for m in chat["messages"]], [("Please check Purok 2", False)])
        self.assertTrue(chat["with"]["can_reply"])
        self.assertEqual(self.client.get("/api/messages/unread").get_json(), {"unread": 0})       # opening it reads it

        self.assertEqual(self.client.post("/api/messages", json={"to": officer_id, "body": "Noted po.\nOn my way."}).status_code, 201)
        self.client.post("/api/logout")
        self.login("officer")
        chat = self.client.get(f"/api/messages/with/{pedro}").get_json()
        self.assertEqual([m["body"] for m in chat["messages"]], ["Please check Purok 2", "Noted po.\nOn my way."])
        self.assertIsNotNone(chat["messages"][0]["read_at"])                                     # "Seen"

    def test_collectors_and_enro_message_officers_only(self):
        pedro = self.make_user("pedro", "collector")
        juan = self.make_user("juan", "collector")
        staff = self.make_user("staff", "enro")
        self.as_user("pedro")
        people = self.client.get("/api/messages/people").get_json()
        self.assertTrue(people and all(p["role"] == "officer" for p in people))
        self.assertEqual(self.client.post("/api/messages", json={"to": [juan], "body": "hi"}).status_code, 403)
        self.assertEqual(self.client.post("/api/messages", json={"to": [staff], "body": "hi"}).status_code, 403)
        self.as_user("staff")
        self.assertEqual(self.client.post("/api/messages", json={"to": [pedro], "body": "hi"}).status_code, 403)
        self.client.post("/api/logout")
        self.login("officer")
        roles = {p["role"] for p in self.client.get("/api/messages/people").get_json()}
        self.assertLessEqual({"collector", "enro"}, roles)                      # officers may message anyone

    def test_group_message_lands_in_each_chat(self):
        a, b = self.make_user("ana", "collector"), self.make_user("ben", "collector")
        res = self.client.post("/api/messages", json={"to": [a, b, a], "body": "No pickup tomorrow"})
        self.assertEqual(res.get_json()["sent"], 2)                                              # duplicates removed
        names = sorted(t["name"] for t in self.client.get("/api/messages").get_json())
        self.assertEqual(names, ["Ana", "Ben"])

    def test_bad_requests(self):
        pedro = self.make_user("pedro", "collector")
        me = self.client.get("/api/me").get_json()["id"]
        for body in ({}, {"to": [], "body": "x"}, {"to": ["1"], "body": "x"}, {"to": [True], "body": "x"},
                     {"to": [pedro], "body": "   "}, {"to": [pedro], "body": "a" * 1001}, {"to": [99999], "body": "x"},
                     {"to": [me], "body": "x"}, {"to": list(range(1000, 1070)), "body": "x"}):
            self.assertEqual(self.client.post("/api/messages", json=body).status_code, 400, body)
        self.assertEqual(self.client.post("/api/messages", json={"to": [pedro], "body": "a" * 1000}).status_code, 201)
        self.assertEqual(self.client.get("/api/messages/with/99999").status_code, 404)
        self.assertEqual(self.client.get(f"/api/messages/with/{me}").status_code, 404)

    def test_login_needed(self):
        self.client.post("/api/logout")
        for url in ("/api/messages", "/api/messages/unread", "/api/messages/people", "/api/messages/with/1"):
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.assertEqual(self.client.post("/api/messages", json={"to": [1], "body": "x"}).status_code, 401)
        self.assertEqual(self.client.get("/messages").status_code, 302)

    def test_deleting_a_user_removes_his_messages(self):
        pedro = self.make_user("pedro", "collector")
        self.client.post("/api/messages", json={"to": [pedro], "body": "hi"})
        self.assertEqual(self.client.delete(f"/api/users/{pedro}").status_code, 200)
        self.assertEqual(self.client.get("/api/messages").get_json(), [])

    def test_text_is_never_html(self):
        pedro = self.make_user("pedro", "collector")
        self.client.post("/api/messages", json={"to": [pedro], "body": "<b>hi</b>"})
        page = self.client.get("/messages").get_data(as_text=True)
        self.assertNotIn("<b>hi</b>", page)                                  # the page escapes it with esc()
        self.assertIn("esc(m.body)", page)


class TestRouteMessages(MessagesBase):
    def test_late_routes_get_one_message_a_day(self):
        pedro = self.make_user("pedro", "collector")
        rid = self.client.post("/api/routes", json={**ROUTE, "day": "Mon", "time": "06:00", "collector_id": pedro}).get_json()["id"]
        with self.at(7):
            self.assertEqual(self.client.post("/api/messages/late").get_json()["sent"], 0)        # not late yet
        with self.at(9):
            self.assertFalse(self.client.get("/api/routes/late").get_json()["late"][0]["messaged"])
            self.assertEqual(self.client.post("/api/messages/late").get_json()["sent"], 1)
            late = self.client.get("/api/routes/late").get_json()["late"][0]
            self.assertEqual((late["id"], late["messaged"]), (rid, True))
            self.assertEqual(self.client.post("/api/messages/late").get_json(), {"sent": 0, "skipped": 1})
            chat = self.client.get(f"/api/messages/with/{pedro}").get_json()["messages"]
            self.assertEqual(chat[0]["kind"], "late")
            self.assertIn("Purok 3, Maniboc", chat[0]["body"])

    def test_reminders_list_each_collectors_routes_once(self):
        pedro = self.make_user("pedro", "collector")
        self.client.post("/api/routes", json={**ROUTE, "day": "Mon", "time": "06:00", "collector_id": pedro})
        self.client.post("/api/routes", json={**ROUTE, "purok": "Purok 1", "day": "Mon", "time": "08:30", "collector_id": pedro})
        self.client.post("/api/routes", json={**ROUTE, "day": "Tue", "time": "06:00", "collector_id": pedro})
        with self.at(5):
            body = self.client.post("/api/messages/reminders").get_json()
            self.assertEqual((body["sent"], body["day"]), (1, "Mon"))
            text = self.client.get(f"/api/messages/with/{pedro}").get_json()["messages"][0]["body"]
            self.assertIn("- 06:00 Purok 3, Maniboc\n- 08:30 Purok 1, Maniboc", text)
            self.assertNotIn("Tue", text)
            self.assertEqual(self.client.post("/api/messages/reminders").get_json()["skipped"], 1)

    def test_only_officers_send_bulk_messages(self):
        self.make_user("staff", "enro")
        self.as_user("staff")
        self.assertEqual(self.client.post("/api/messages/late").status_code, 403)
        self.assertEqual(self.client.post("/api/messages/reminders").status_code, 403)


class TestChatIcon(MessagesBase):
    def test_every_page_has_the_icon_and_badge(self):
        for path in ("/", "/collections", "/contacts", "/messages", "/report"):
            page = self.client.get(path).get_data(as_text=True)
            self.assertIn('id="chat-badge"', page, path)
            self.assertIn("/api/messages/unread", page, path)
        self.assertNotIn("/sms", self.client.get("/").get_data(as_text=True))
        self.assertNotIn('id="chat-badge"', self.client.get("/login").get_data(as_text=True))   # not when logged out

    def test_top_bar_stays_on_one_line(self):
        css = open("static/app.css", encoding="utf-8").read()
        self.assertIn(".nav-in { max-width:1120px;", css)            # same width as the page, so the edges line up
        self.assertIn("flex-wrap:nowrap", css.split(".nav-in {")[1].split("}")[0])


class TestSampleChats(unittest.TestCase):
    def test_seed_has_chats_and_one_unread_for_officer01(self):
        import os
        import tempfile
        from app import create_app
        path = os.path.join(tempfile.mkdtemp(), "m.db")
        client = create_app(path, seed=True).test_client()
        client.post("/api/login", json={"username": "officer01", "password": "waste2026"})
        self.assertEqual(client.get("/api/messages/unread").get_json(), {"unread": 1})
        self.assertEqual(len(client.get("/api/messages").get_json()), 3)
        with closing(sqlite3.connect(path)) as conn:
            self.assertGreaterEqual(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 7)


if __name__ == "__main__":
    unittest.main()
