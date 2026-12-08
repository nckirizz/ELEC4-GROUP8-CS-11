"""The same checks, run against any implementation of "add a collection".

Not collected by `unittest discover` (the file name does not start with test_).
An adapter supplies: post(payload, anonymous=False), home_html(), count() and db_path.
tests/test_compare.py and ai-slop/build_comparison.py use it for both versions.
"""
import gc
import os
import sqlite3
import sys
import tempfile
import unittest
import warnings
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOOD = {"date": "2026-11-02", "barangay": "Poblacion", "purok": "Purok 1", "waste_type": "recyclable", "weight_kg": 45}
ACCEPTED = (200, 201, 302, 303)

# Which group each check belongs to (used for the comparison table)
CATEGORY = {
    "test_valid_record_is_accepted": "baseline",
    "test_negative_weight_is_rejected": "validation",
    "test_zero_and_huge_weights_are_rejected": "validation",
    "test_unknown_waste_type_is_rejected": "validation",
    "test_invalid_date_is_rejected": "validation",
    "test_future_date_is_rejected": "validation",
    "test_duplicate_is_rejected": "validation",
    "test_missing_barangay_gets_400_not_a_crash": "errors",
    "test_non_numeric_weight_gets_400_not_a_crash": "errors",
    "test_error_responses_are_json": "errors",
    "test_apostrophe_in_text_is_stored_safely": "security",
    "test_html_in_text_is_not_shown_raw": "security",
    "test_anonymous_user_cannot_add": "security",
}


class Resp:
    def __init__(self, status, content_type, data):
        self.status, self.content_type, self.data = status, content_type or "", data


def to_resp(flask_response):
    data = flask_response.get_json(silent=True)
    return Resp(flask_response.status_code, flask_response.content_type, data)


class Contract:
    def rejected(self, payload):
        """True when the request was refused with a 4xx status and nothing was saved."""
        res = self.post(payload)
        return 400 <= res.status < 500 and self.count() == 0

    def test_valid_record_is_accepted(self):
        """A valid record is accepted and saved"""
        res = self.post(GOOD)
        self.assertIn(res.status, ACCEPTED)
        self.assertEqual(self.count(), 1)

    def test_negative_weight_is_rejected(self):
        """A negative weight is rejected"""
        self.assertTrue(self.rejected({**GOOD, "weight_kg": -5}))

    def test_zero_and_huge_weights_are_rejected(self):
        """A weight of 0 or 999,999 kg is rejected"""
        self.assertEqual(self.post({**GOOD, "weight_kg": 0}).status // 100, 4)
        self.assertEqual(self.post({**GOOD, "weight_kg": 999999}).status // 100, 4)
        self.assertEqual(self.count(), 0)

    def test_unknown_waste_type_is_rejected(self):
        """An unknown waste type ('plastic') is rejected"""
        self.assertTrue(self.rejected({**GOOD, "waste_type": "plastic"}))

    def test_invalid_date_is_rejected(self):
        """An impossible date (2026-13-45) is rejected"""
        self.assertTrue(self.rejected({**GOOD, "date": "2026-13-45"}))

    def test_future_date_is_rejected(self):
        """A date in the future is rejected"""
        self.assertTrue(self.rejected({**GOOD, "date": "2099-01-01"}))

    def test_duplicate_is_rejected(self):
        """The same record sent twice is not stored twice"""
        self.post(GOOD)
        res = self.post(GOOD)
        self.assertEqual(res.status // 100, 4)
        self.assertEqual(self.count(), 1)

    def test_missing_barangay_gets_400_not_a_crash(self):
        """A missing field gets a clear 400 answer, not a server crash"""
        payload = {k: v for k, v in GOOD.items() if k != "barangay"}
        self.assertEqual(self.post(payload).status, 400)

    def test_non_numeric_weight_gets_400_not_a_crash(self):
        """A weight of 'abc' gets a clear 400 answer, not a server crash"""
        self.assertEqual(self.post({**GOOD, "weight_kg": "abc"}).status, 400)

    def test_error_responses_are_json(self):
        """Errors come back as JSON with an 'error' message"""
        res = self.post({**GOOD, "weight_kg": -5})
        self.assertIn("json", res.content_type)
        self.assertIn("error", res.data or {})

    def test_apostrophe_in_text_is_stored_safely(self):
        """Text with an apostrophe (O'Brien Street) never crashes the server or the database"""
        res = self.post({**GOOD, "barangay": "O'Brien Street", "purok": "Purok 1"})
        self.assertLess(res.status, 500)                       # rejected or accepted, never a crash
        self.assertIn(self.post(GOOD).status, ACCEPTED)         # and the next valid record still saves
        self.assertGreaterEqual(self.count(), 1)

    def test_html_in_text_is_not_shown_raw(self):
        """HTML typed into a field is not put into the page as real HTML"""
        tag = "<b>bold</b>"
        self.post({**GOOD, "barangay": tag})
        self.assertNotIn(tag, self.home_html())

    def test_anonymous_user_cannot_add(self):
        """Someone who is not logged in cannot add records"""
        res = self.post(GOOD, anonymous=True)
        self.assertIn(res.status, (401, 403))
        self.assertEqual(self.count(), 0)


def _count(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0]


class EngineeredAdapter:
    def setUp(self):
        from app import create_app
        from auth import add_user
        self.db_path = os.path.join(tempfile.mkdtemp(), "engineered.db")
        app = create_app(self.db_path, seed=False)
        add_user(self.db_path, "collector", "Collector", "collector", "pw-collector")
        self.client = app.test_client()
        self.anon = app.test_client()
        self.client.post("/api/login", json={"username": "collector", "password": "pw-collector"})

    def post(self, payload, anonymous=False):
        client = self.anon if anonymous else self.client
        return to_resp(client.post("/api/collections", json=payload))

    def home_html(self):
        return self.client.get("/").data.decode("utf-8")

    def count(self):
        return _count(self.db_path)


class SlopAdapter:
    def setUp(self):
        sys.path.insert(0, str(ROOT / "ai-slop"))
        import app_slop
        self.db_path = os.path.join(tempfile.mkdtemp(), "slop.db")
        app_slop.DB = self.db_path
        app_slop.init_db()
        app_slop.app.logger.disabled = True        # keep the expected crashes out of the output
        # The slop code never closes its database connections, so Python raises a
        # ResourceWarning for each one. Hide those for the slop checks only.
        self._warnings = warnings.catch_warnings()
        self._warnings.__enter__()
        warnings.simplefilter("ignore", ResourceWarning)
        self.client = app_slop.app.test_client()

    def tearDown(self):
        gc.collect()
        self._warnings.__exit__(None, None, None)
        sys.path.remove(str(ROOT / "ai-slop"))

    def post(self, payload, anonymous=False):
        return to_resp(self.client.post("/add", json=payload))

    def home_html(self):
        return self.client.get("/").data.decode("utf-8")

    def count(self):
        return _count(self.db_path)


def run_contract(adapter):
    """Run every check against one adapter. Returns {test_name: (passed, title)}."""
    case = type("Suite", (adapter, Contract, unittest.TestCase), {})
    results = {}
    for test in unittest.defaultTestLoader.loadTestsFromTestCase(case):
        outcome = unittest.TestResult()
        test.run(outcome)
        name = test._testMethodName
        title = (getattr(case, name).__doc__ or name).strip()
        results[name] = (outcome.wasSuccessful(), title)
    return results
