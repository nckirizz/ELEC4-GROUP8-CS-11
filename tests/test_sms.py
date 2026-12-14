"""SMS: services/sms.py (providers mocked, never the internet) and the /api/sms endpoints."""
import os
import unittest
from datetime import datetime
from unittest import mock

import requests

import api
from services import sms
from tests.test_edit_delete import Base
from tests.test_routes_puroks import ROUTE

NO_SMS = {"SMS_PROVIDER": "", "TEXTBEE_API_KEY": "", "SEMAPHORE_API_KEY": "", "TEXTBEE_DEVICE_ID": "", "SEMAPHORE_SENDER": ""}
TEXTBEE = {**NO_SMS, "SMS_PROVIDER": "textbee", "TEXTBEE_API_KEY": "tb-key"}
SEMAPHORE = {**NO_SMS, "SMS_PROVIDER": "semaphore", "SEMAPHORE_API_KEY": "sem-key", "SEMAPHORE_SENDER": "ECOTRACK"}


def answer(status=200, body=None):
    res = mock.Mock(status_code=status)
    res.json.return_value = body
    return res


class TestNumbersAndText(unittest.TestCase):
    def test_philippine_numbers_become_plus_63(self):
        for typed in ("0917 123 4567", "09171234567", "+63 917 123 4567", "639171234567", "0917-123-4567"):
            self.assertEqual(sms.normalize_phone(typed), "+639171234567", typed)

    def test_bad_numbers_raise(self):
        for bad in ("", None, "12345", "0817 123 4567", "+1 201 555 0123", "0917 123 456"):
            with self.assertRaises(sms.SmsError, msg=bad):
                sms.normalize_phone(bad)

    def test_message_is_trimmed_and_limited(self):
        self.assertEqual(sms.check_message("  hello \n there "), "hello there")
        with self.assertRaises(sms.SmsError):
            sms.check_message("   ")
        self.assertEqual(len(sms.check_message("a" * sms.MAX_LENGTH)), sms.MAX_LENGTH)      # boundary: allowed
        with self.assertRaises(sms.SmsError):
            sms.check_message("a" * (sms.MAX_LENGTH + 1))


class TestProviders(unittest.TestCase):
    def test_provider_needs_its_key(self):
        cases = [(NO_SMS, "test"), ({**NO_SMS, "SMS_PROVIDER": "textbee"}, "test"), (TEXTBEE, "textbee"),
                 (SEMAPHORE, "semaphore"), ({**NO_SMS, "SMS_PROVIDER": "other", "TEXTBEE_API_KEY": "k"}, "test")]
        for env, expected in cases:
            with mock.patch.dict(os.environ, env):
                self.assertEqual(sms.provider(), expected)
                self.assertEqual(sms.status()["live"], expected != "test")

    def test_test_mode_sends_nothing(self):
        with mock.patch.dict(os.environ, NO_SMS), mock.patch("services.sms.requests.post") as post:
            out = sms.send("0917 123 4567", "Hello")
        post.assert_not_called()
        self.assertEqual((out["status"], out["phone"]), ("test", "+639171234567"))

    def test_textbee_request(self):
        ok = answer(201, {"data": {"success": True, "smsBatchId": "b-1"}})
        with mock.patch.dict(os.environ, {**TEXTBEE, "TEXTBEE_DEVICE_ID": "dev-9"}), \
                mock.patch("services.sms.requests.post", return_value=ok) as post:
            out = sms.send("0917 123 4567", "Route reminder")
        self.assertEqual((out["status"], out["reference"]), ("sent", "b-1"))
        url = post.call_args.args[0]
        self.assertTrue(url.endswith("/gateway/send-sms"))
        self.assertEqual(post.call_args.kwargs["headers"], {"x-api-key": "tb-key"})
        self.assertEqual(post.call_args.kwargs["json"],
                         {"recipients": ["+639171234567"], "message": "Route reminder", "deviceId": "dev-9"})
        self.assertEqual(post.call_args.kwargs["timeout"], sms.TIMEOUT_SECONDS)

    def test_textbee_refusal_and_network_failure(self):
        with mock.patch.dict(os.environ, TEXTBEE):
            with mock.patch("services.sms.requests.post", return_value=answer(401, {"message": "Invalid API key"})):
                with self.assertRaises(sms.SmsError) as ctx:
                    sms.send("09171234567", "x")
                self.assertIn("Invalid API key", str(ctx.exception))
            with mock.patch("services.sms.requests.post", side_effect=requests.Timeout("slow")):
                with self.assertRaises(sms.SmsError) as ctx:
                    sms.send("09171234567", "x")
                self.assertIn("could not reach textbee", str(ctx.exception))

    def test_semaphore_request_and_refusal(self):
        with mock.patch.dict(os.environ, SEMAPHORE):
            with mock.patch("services.sms.requests.post",
                            return_value=answer(200, [{"message_id": 77, "status": "Pending"}])) as post:
                out = sms.send("+639171234567", "Hi")
            self.assertEqual((out["status"], out["reference"]), ("sent", "77"))
            self.assertEqual(post.call_args.kwargs["data"],
                             {"apikey": "sem-key", "number": "09171234567", "message": "Hi", "sendername": "ECOTRACK"})
            with mock.patch("services.sms.requests.post", return_value=answer(200, {"number": ["The number format is invalid."]})):
                with self.assertRaises(sms.SmsError):
                    sms.send("09171234567", "Hi")

    def test_sample_numbers_are_never_texted_for_real(self):
        with mock.patch.dict(os.environ, TEXTBEE), mock.patch("services.sms.requests.post") as post:
            with self.assertRaises(sms.SmsError) as ctx:
                sms.send("0900 000 0001", "Hi")
        post.assert_not_called()
        self.assertIn("sample number", str(ctx.exception))


class SmsBase(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, NO_SMS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.login("officer")

    def make_collector(self, username, phone):
        res = self.client.post("/api/users", json={"username": username, "full_name": username.title(),
                                                   "role": "collector", "password": "welcome-123", "phone": phone})
        return res.get_json()["id"]

    def at(self, hour, minute=0):
        fake = datetime(2026, 12, 14, hour, minute, tzinfo=api.MANILA)          # a Monday
        clock = type("Clock", (datetime,), {"now": classmethod(lambda cls, tz=None: fake.astimezone(tz) if tz else fake)})
        return mock.patch.object(api, "datetime", clock)


class TestSmsApi(SmsBase):
    def test_who_can_see_and_send(self):
        self.assertEqual(self.client.get("/api/sms").status_code, 200)
        self.login("enro")
        self.assertEqual(self.client.get("/api/sms").status_code, 200)
        self.assertEqual(self.client.post("/api/sms", json={"user_ids": [1], "message": "x"}).status_code, 403)
        self.login("collector")
        self.assertEqual(self.client.get("/api/sms").status_code, 403)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/sms").status_code, 401)

    def test_send_in_test_mode_is_logged(self):
        uid = self.make_collector("pedro", "0917 123 4567")
        res = self.client.post("/api/sms", json={"user_ids": [uid], "message": "  No pickup tomorrow  "})
        body = res.get_json()
        self.assertEqual(res.status_code, 200)
        self.assertEqual((body["test"], body["sent"], body["failed"], body["mode"]), (1, 0, 0, "test"))
        log = self.client.get("/api/sms").get_json()
        self.assertFalse(log["status"]["live"])
        entry = log["messages"][0]
        self.assertEqual((entry["to_name"], entry["phone"], entry["message"], entry["status"], entry["sent_by"]),
                         ("Pedro", "+639171234567", "No pickup tomorrow", "test", "Officer"))

    def test_person_without_number_is_logged_as_failed(self):
        uid = self.make_collector("nonum", "")
        body = self.client.post("/api/sms", json={"user_ids": [uid], "message": "Hi"}).get_json()
        self.assertEqual(body["failed"], 1)
        self.assertIn("no valid mobile number", self.client.get("/api/sms").get_json()["messages"][0]["detail"])

    def test_bad_requests(self):
        uid = self.make_collector("pedro", "0917 123 4567")
        for body in ({}, {"user_ids": [], "message": "x"}, {"user_ids": ["1"], "message": "x"},
                     {"user_ids": [uid], "message": ""}, {"user_ids": [uid], "message": "a" * 321},
                     {"user_ids": [99999], "message": "x"}, {"user_ids": list(range(1, 70)), "message": "x"}):
            self.assertEqual(self.client.post("/api/sms", json=body).status_code, 400, body)
        self.assertEqual(self.client.post("/api/sms", data="x").status_code, 400)

    def test_live_provider_failure_does_not_crash(self):
        uid = self.make_collector("pedro", "0917 123 4567")
        with mock.patch.dict(os.environ, TEXTBEE), \
                mock.patch("services.sms.requests.post", side_effect=requests.ConnectionError("down")):
            body = self.client.post("/api/sms", json={"user_ids": [uid], "message": "Hi"}).get_json()
        self.assertEqual((body["failed"], body["mode"]), (1, "textbee"))


class TestLateAndReminderTexts(SmsBase):
    def test_late_collectors_are_texted_once_a_day(self):
        uid = self.make_collector("pedro", "0917 123 4567")
        rid = self.client.post("/api/routes", json={**ROUTE, "day": "Mon", "time": "06:00", "collector_id": uid}).get_json()["id"]
        with self.at(7):
            self.assertEqual(self.client.post("/api/sms/late").get_json()["messages"], [])      # not late yet
        with self.at(9):
            late = self.client.get("/api/routes/late").get_json()["late"]
            self.assertEqual((late[0]["id"], late[0]["texted"]), (rid, False))
            body = self.client.post("/api/sms/late").get_json()
            self.assertEqual(body["test"], 1)
            self.assertIn("Purok 3, Maniboc", body["messages"][0]["message"])
            self.assertTrue(self.client.get("/api/routes/late").get_json()["late"][0]["texted"])
            again = self.client.post("/api/sms/late").get_json()
            self.assertEqual((again["test"], again["skipped"]), (0, 1))

    def test_reminders_list_each_collectors_routes(self):
        uid = self.make_collector("pedro", "0917 123 4567")
        self.client.post("/api/routes", json={**ROUTE, "day": "Mon", "time": "06:00", "collector_id": uid})
        self.client.post("/api/routes", json={**ROUTE, "purok": "Purok 1", "day": "Mon", "time": "08:30", "collector_id": uid})
        self.client.post("/api/routes", json={**ROUTE, "day": "Tue", "time": "06:00", "collector_id": uid})
        with self.at(5):
            body = self.client.post("/api/sms/reminders").get_json()
            self.assertEqual((body["test"], body["day"]), (1, "Mon"))
            text = body["messages"][0]["message"]
            self.assertIn("06:00 Purok 3, Maniboc; 08:30 Purok 1, Maniboc", text)
            self.assertEqual(self.client.post("/api/sms/reminders").get_json()["skipped"], 1)

    def test_only_officers_send_bulk_texts(self):
        self.login("enro")
        self.assertEqual(self.client.post("/api/sms/late").status_code, 403)
        self.assertEqual(self.client.post("/api/sms/reminders").status_code, 403)


class TestSmsPage(SmsBase):
    def test_page_and_menu(self):
        page = self.client.get("/sms").get_data(as_text=True)
        self.assertIn("Text messages (SMS)", page)
        self.assertIn('href="/sms"', self.client.get("/").get_data(as_text=True))
        self.login("collector")
        self.assertEqual(self.client.get("/sms").status_code, 302)

    def test_contacts_have_ids_for_the_text_link(self):
        self.assertTrue(all("id" in c for c in self.client.get("/api/contacts").get_json()))


if __name__ == "__main__":
    unittest.main()
