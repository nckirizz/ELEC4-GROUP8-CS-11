"""System tests page (services/testrun.py), one theme on every page, and pages of 10 rows."""
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from services import testrun
from tests.test_edit_delete import Base

ROOT = Path(__file__).resolve().parent.parent

SAMPLE = """test_a (test_x.TestOne.test_a) ... ok
test_b (test_x.TestOne.test_b)
A docstring line ... ok
test_c (test_y.TestTwo.test_c) ... something the test printed
ok
test_d (test_y.TestTwo.test_d) ... FAIL
test_e (test_y.TestTwo.test_e) ... ERROR
test_f (test_y.TestTwo.test_f) ... skipped 'no network'

----------------------------------------------------------------------
Ran 6 tests in 1.250s

FAILED (failures=1, errors=1, skipped=1)
"""


class TestParse(unittest.TestCase):
    def test_every_test_and_the_totals(self):
        out = testrun.parse(SAMPLE)
        self.assertEqual([(t["file"], t["group"], t["name"], t["status"]) for t in out["tests"]],
                         [("test_x", "TestOne", "test_a", "passed"), ("test_x", "TestOne", "test_b", "passed"),
                          ("test_y", "TestTwo", "test_c", "passed"), ("test_y", "TestTwo", "test_d", "failed"),
                          ("test_y", "TestTwo", "test_e", "error"), ("test_y", "TestTwo", "test_f", "skipped")])
        self.assertEqual((out["ran"], out["seconds"], out["result"], out["passed"], out["failed"], out["errors"], out["skipped"]),
                         (6, 1.25, "failed", 3, 1, 1, 1))

    def test_ok_run_and_older_python_names(self):
        out = testrun.parse("test_a (test_x.TestOne) ... ok\n\nRan 1 test in 0.010s\n\nOK\n")
        self.assertEqual((out["result"], out["tests"][0]["group"], out["tests"][0]["file"]), ("passed", "TestOne", "test_x"))

    def test_empty_output_is_unknown(self):
        self.assertEqual(testrun.parse("")["result"], "unknown")

    def test_saved_file_is_read(self):
        saved = testrun.saved_results()
        self.assertIsNotNone(saved, "docs/test-results.txt is missing: run the command in the README")
        self.assertEqual(saved["source"], "docs/test-results.txt")
        self.assertGreater(saved["ran"], 100)


class TestRunner(unittest.TestCase):
    def wait(self, runner):
        for _ in range(200):
            if not runner.snapshot()["running"]:
                return runner.snapshot()
            time.sleep(0.01)
        self.fail("the run did not finish")

    def test_one_run_at_a_time_and_result_kept(self):
        runner = testrun.Runner(runner=lambda: (time.sleep(0.05), SAMPLE)[1])
        self.assertTrue(runner.start())
        self.assertFalse(runner.start())                        # already running
        state = self.wait(runner)
        self.assertEqual((state["result"]["ran"], state["error"]), (6, None))

    def test_crash_becomes_a_message(self):
        def boom():
            raise OSError("no python")
        runner = testrun.Runner(runner=boom)
        runner.start()
        state = self.wait(runner)
        self.assertIsNone(state["result"])
        self.assertIn("no python", state["error"])

    def test_real_command_uses_a_throwaway_database(self):
        done = mock.Mock(stdout="", stderr=SAMPLE)
        with mock.patch("services.testrun.subprocess.run", return_value=done) as run:
            self.assertEqual(testrun.run_tests(), SAMPLE)
        env = run.call_args.kwargs["env"]
        self.assertNotEqual(env["DATABASE_PATH"], "waste.db")
        self.assertEqual(env["SEED_DEMO_DATA"], "0")
        self.assertEqual(run.call_args.args[0][-5:], ["unittest", "discover", "-s", "tests", "-v"])


class TestTestsApi(Base):
    def test_roles_and_run(self):
        self.assertEqual(self.client.get("/api/tests").status_code, 401)
        self.login("collector")
        self.assertEqual(self.client.get("/api/tests").status_code, 403)
        self.assertEqual(self.client.get("/tests").status_code, 302)
        self.login("enro")
        self.assertEqual(self.client.get("/api/tests").status_code, 200)
        self.assertEqual(self.client.post("/api/tests/run").status_code, 403)
        self.login("officer")
        body = self.client.get("/api/tests").get_json()
        self.assertEqual(body["command"], "python -m unittest discover -s tests -v")
        fake = testrun.Runner(runner=lambda: (time.sleep(0.2), SAMPLE)[1])     # never run the real suite here
        with mock.patch.object(testrun, "runner", fake):
            self.assertEqual(self.client.post("/api/tests/run").status_code, 202)
            self.assertEqual(self.client.post("/api/tests/run").status_code, 409)
            for _ in range(100):
                live = self.client.get("/api/tests").get_json()["live"]
                if not live["running"]:
                    break
                time.sleep(0.02)
            self.assertEqual(live["result"]["result"], "failed")
        self.assertIn("System tests", self.client.get("/tests").get_data(as_text=True))


class TestOneTheme(unittest.TestCase):
    """The instructor's note: every page must have the same green and white look."""
    def test_no_page_has_its_own_dark_theme_or_colours(self):
        for page in (ROOT / "templates").glob("*.html"):
            text = page.read_text(encoding="utf-8")
            self.assertNotIn("prefers-color-scheme", text, page.name)
            self.assertNotIn("data-theme", text, page.name)
            self.assertIsNone(re.search(r":root\s*\{\s*--bg", text), page.name)
            if page.name != "_nav.html":
                self.assertIn("/static/app.css", text, page.name)
        self.assertNotIn("prefers-color-scheme", (ROOT / "static" / "app.css").read_text(encoding="utf-8"))


class TestPagesOfTen(unittest.TestCase):
    def test_shared_pager_is_10_rows_and_used_by_every_sorted_table(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("const PAGE_SIZE = 10;", js)
        self.assertIn("const pager = paginate(table);", js)           # enableSort adds the pager
        self.assertIn('box.style.minHeight = st.full + "px"', js)      # a short last page keeps the full height
        self.assertIn("tr.pg-off", (ROOT / "static" / "app.css").read_text(encoding="utf-8"))
        for name in ("collections", "violations", "contacts", "users", "barangays", "routes", "tests"):
            self.assertIn("enableSort(", (ROOT / "templates" / f"{name}.html").read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
