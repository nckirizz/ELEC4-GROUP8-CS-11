import os
import tempfile
import unittest
from unittest import mock

import requests

from services import weather
from app import create_app
from auth import add_user

DAILY = {"daily": {"time": ["2026-12-09", "2026-12-10"], "weather_code": [0, 65],
                   "temperature_2m_max": [32.1, 28.0], "temperature_2m_min": [24.0, 23.5],
                   "precipitation_sum": [0.0, 12.4]}}


def fake_response(body=DAILY, status=200):
    res = mock.Mock(status_code=status)
    res.json.return_value = body
    res.raise_for_status.side_effect = None if status == 200 else requests.HTTPError("bad")
    return res


class TestWeather(unittest.TestCase):
    def setUp(self):
        weather.clear_cache()

    def test_good_answer_is_converted_and_rain_is_flagged(self):
        with mock.patch("services.weather.requests.get", return_value=fake_response()) as get:
            out = weather.get_forecast(now=1000)
        self.assertTrue(out["available"])
        self.assertEqual([d["summary"] for d in out["days"]], ["Clear", "Heavy rain"])
        self.assertEqual([d["rainy"] for d in out["days"]], [False, True])
        self.assertEqual(get.call_args.kwargs["timeout"], weather.TIMEOUT_SECONDS)

    def test_second_call_inside_30_minutes_uses_the_cache(self):
        with mock.patch("services.weather.requests.get", return_value=fake_response()) as get:
            weather.get_forecast(now=1000)
            weather.get_forecast(now=1000 + 60)
            self.assertEqual(get.call_count, 1)
            weather.get_forecast(now=1000 + weather.CACHE_SECONDS + 1)
            self.assertEqual(get.call_count, 2)

    def test_failure_without_cache_gives_friendly_message(self):
        for failure in (requests.Timeout("slow"), requests.ConnectionError("down")):
            weather.clear_cache()
            with mock.patch("services.weather.requests.get", side_effect=failure), \
                    self.assertLogs("services.weather", level="WARNING"):      # the failure is logged
                out = weather.get_forecast(now=1000)
            self.assertFalse(out["available"])
            self.assertIn("not available", out["message"])

    def test_http_error_and_garbage_body_are_handled(self):
        with mock.patch("services.weather.requests.get", return_value=fake_response(status=500)), \
                self.assertLogs("services.weather", level="WARNING"):
            self.assertFalse(weather.get_forecast(now=1)["available"])
        with mock.patch("services.weather.requests.get", return_value=fake_response(body={"oops": 1})), \
                self.assertLogs("services.weather", level="WARNING"):
            self.assertFalse(weather.get_forecast(now=1)["available"])

    def test_failure_after_a_good_answer_reuses_it_as_stale(self):
        with mock.patch("services.weather.requests.get", return_value=fake_response()):
            weather.get_forecast(now=1000)
        with mock.patch("services.weather.requests.get", side_effect=requests.Timeout("slow")), \
                self.assertLogs("services.weather", level="WARNING"):
            out = weather.get_forecast(now=1000 + weather.CACHE_SECONDS + 5)
        self.assertTrue(out["available"])
        self.assertTrue(out["stale"])


class TestWeatherApi(unittest.TestCase):
    def setUp(self):
        weather.clear_cache()
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.client = create_app(db, seed=False).test_client()
        add_user(db, "enro", "Enro", "enro", "pw-enro")

    def test_needs_login(self):
        self.assertEqual(self.client.get("/api/weather").status_code, 401)

    def test_logged_in_gets_200_even_when_open_meteo_is_down(self):
        self.client.post("/api/login", json={"username": "enro", "password": "pw-enro"})
        with mock.patch("services.weather.requests.get", side_effect=requests.ConnectionError("down")), \
                self.assertLogs("services.weather", level="WARNING"):
            res = self.client.get("/api/weather")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["available"])


if __name__ == "__main__":
    unittest.main()
