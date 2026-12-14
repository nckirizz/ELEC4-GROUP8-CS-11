"""Unit test results for the System tests page.

The saved result is docs/test-results.txt, made with the command from the requirements:
    python -m unittest discover -s tests -v 2> docs/test-results.txt
An officer can also run the tests again from the page. They run in a separate process with a
throw-away database (never the live one) and with SMS in test mode, in a background thread so
the page does not time out; the page asks every few seconds whether they are done.
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS_FILE = ROOT / "docs" / "test-results.txt"
COMMAND = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
TIMEOUT_SECONDS = 600
MANILA = timezone(timedelta(hours=8))

_TEST_LINE = re.compile(r"^(test\w*) \(([\w.]+)\)")
_RAN = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s")
_FAILED = re.compile(r"^FAILED \((.*)\)")
_STATUS = (("... ok", "passed"), ("... FAIL", "failed"), ("... ERROR", "error"),
           ("... skipped", "skipped"), ("... expected failure", "passed"), ("... unexpected success", "failed"))


def parse(text):
    """Read unittest -v output. Returns the totals and one entry per test."""
    tests, pending = [], None
    ran, seconds, overall, counts = 0, 0.0, None, {}
    for line in text.splitlines():
        match = _TEST_LINE.match(line)
        if match:
            name, dotted = match.groups()
            parts = dotted.split(".")
            # Python 3.11+: module.Class.test_name   Older: module.Class
            if parts[-1] == name:
                parts = parts[:-1]
            pending = {"name": name, "file": parts[-2] if len(parts) >= 2 else parts[0],
                       "group": parts[-1], "status": None}
        if pending is not None:
            # the status usually ends the test's line; when the test printed something first,
            # it comes alone on a later line ("ok", "FAIL", "ERROR")
            alone = {"ok": "passed", "FAIL": "failed", "ERROR": "error"}.get(line.strip())
            if alone is None and line.strip().startswith("skipped"):
                alone = "skipped"
            for ending, status in _STATUS:
                if ending in line:
                    alone = status
                    break
            if alone:
                pending["status"] = alone
                tests.append(pending)
                pending = None
        ran_match = _RAN.match(line)
        if ran_match:
            ran, seconds = int(ran_match.group(1)), float(ran_match.group(2))
        if line.strip() == "OK" or line.startswith("OK ("):
            overall = "passed"
        failed_match = _FAILED.match(line)
        if failed_match:
            overall = "failed"
            for part in failed_match.group(1).split(","):
                key, _, value = part.strip().partition("=")
                if value.isdigit():
                    counts[key] = int(value)
    passed = sum(1 for t in tests if t["status"] == "passed")
    return {"ran": ran or len(tests), "seconds": seconds, "result": overall or "unknown",
            "passed": passed, "failed": counts.get("failures", 0), "errors": counts.get("errors", 0),
            "skipped": sum(1 for t in tests if t["status"] == "skipped"), "tests": tests}


def saved_results():
    """The saved docs/test-results.txt, read and parsed, or None when it is missing."""
    try:
        text = RESULTS_FILE.read_text(encoding="utf-8")
    except OSError:
        return None
    stamp = datetime.fromtimestamp(RESULTS_FILE.stat().st_mtime, MANILA).strftime("%Y-%m-%d %H:%M")
    return {**parse(text), "when": stamp, "source": "docs/test-results.txt"}


def run_tests(timeout=TIMEOUT_SECONDS):
    """Run the whole suite in a new process; return its output text (what -v prints)."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "DATABASE_PATH": os.path.join(tmp, "tests.db"), "SEED_DEMO_DATA": "0",
               "SMS_PROVIDER": "", "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run(COMMAND, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout)
    return done.stderr + done.stdout


class Runner:
    """One background test run at a time."""

    def __init__(self, runner=run_tests):
        self._runner = runner
        self._lock = threading.Lock()
        self.state = {"running": False, "started_at": None, "result": None, "error": None}

    def start(self):
        """Start a run. Returns False when one is already running."""
        with self._lock:
            if self.state["running"]:
                return False
            self.state = {"running": True, "started_at": datetime.now(MANILA).strftime("%Y-%m-%d %H:%M:%S"),
                          "result": None, "error": None}
        threading.Thread(target=self._work, daemon=True).start()
        return True

    def _work(self):
        began = time.monotonic()
        result, error = None, None
        try:
            text = self._runner()
            result = {**parse(text), "when": datetime.now(MANILA).strftime("%Y-%m-%d %H:%M"),
                      "source": "run on this server", "wall_seconds": round(time.monotonic() - began, 1)}
        except subprocess.TimeoutExpired:
            error = f"the tests took longer than {TIMEOUT_SECONDS // 60} minutes and were stopped"
        except Exception as exc:                       # never let the thread die silently
            error = f"the tests could not be started: {exc}"
        with self._lock:
            self.state.update(running=False, result=result, error=error)

    def snapshot(self):
        with self._lock:
            return dict(self.state)


runner = Runner()
