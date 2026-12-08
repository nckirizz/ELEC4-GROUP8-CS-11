"""Builds the data behind the Compare page.

Run from the project folder:  python ai-slop/build_comparison.py
1. runs the shared checks (tests/contract.py) against both versions,
2. counts files and lines,
3. if Playwright is installed: serves both pages, takes desktop and phone screenshots
   and measures them (sideways scrolling, form labels, viewport tag),
4. writes static/compare/results.json and docs/comparison.md.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from tests.contract import CATEGORY, EngineeredAdapter, SlopAdapter, run_contract  # noqa: E402

OUT_DIR = ROOT / "static" / "compare"
RESULTS = OUT_DIR / "results.json"
PROMPT = "Make a dashboard for a barangay solid waste collection log with a form to add collections."
SOURCE_DIRS = ["pipeline", "models", "services", "scripts"]
SOURCE_FILES = ["api.py", "app.py", "auth.py", "database.py", "seed.py"]


def count_lines(path):
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def code_stats():
    files = [ROOT / f for f in SOURCE_FILES]
    for folder in SOURCE_DIRS:
        files += [p for p in (ROOT / folder).rglob("*.py") if p.name != "__init__.py"]
    tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    slop = ROOT / "ai-slop" / "app_slop.py"
    return {
        "slop": {"files": 1, "lines": count_lines(slop), "tests": 0},
        "engineered": {"files": len(files), "lines": sum(count_lines(p) for p in files),
                       "tests": tests.countTestCases()},
    }


def contract_results():
    eng, slop = run_contract(EngineeredAdapter), run_contract(SlopAdapter)
    rows = [{"name": name, "title": title, "category": CATEGORY[name],
             "engineered": ok, "slop": slop[name][0]} for name, (ok, title) in eng.items()]
    return rows


# ---------- screenshots and measurements (optional) ----------
MEASURE_JS = """() => {
  const fields = [...document.querySelectorAll('input, select, textarea')]
    .filter(el => el.type !== 'hidden' && el.type !== 'submit' && el.offsetParent !== null);
  const labelled = fields.filter(el =>
    (el.id && document.querySelector('label[for="' + el.id + '"]')) ||
    el.getAttribute('aria-label') || el.closest('label')).length;
  return {
    overflow_px: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
    inputs: fields.length,
    labelled: labelled,
    viewport_meta: !!document.querySelector('meta[name=viewport]'),
  };
}"""


def wait_for(url, tries=40):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=1)
            return True
        except Exception:
            time.sleep(0.25)
    return False


def capture_ui():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed: keeping the existing screenshots and measurements.")
        return None

    tmp = tempfile.mkdtemp()
    env = {**os.environ, "SLOP_DB": os.path.join(tmp, "slop.db"),
           "DATABASE_PATH": os.path.join(tmp, "real.db"), "SEED_DEMO_DATA": "1"}
    servers = [
        subprocess.Popen([sys.executable, "-m", "flask", "--app", "app_slop", "run", "--port", "8101"],
                         cwd=ROOT / "ai-slop", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
        subprocess.Popen([sys.executable, "-m", "flask", "--app", "app", "run", "--port", "8102"],
                         cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
    ]
    try:
        if not (wait_for("http://127.0.0.1:8101/") and wait_for("http://127.0.0.1:8102/login")):
            print("Could not start the two servers; skipping screenshots.")
            return None
        # a few real rows so the slop table is not empty
        for row in [("2026-11-02", "Poblacion", "biodegradable", "120.5"),
                    ("2026-11-03", "Pangapisan North", "recyclable", "45"),
                    ("2026-11-04", "Maniboc", "residual", "88.2")]:
            body = urllib.parse.urlencode(dict(zip(("date", "barangay", "waste_type", "weight_kg"), row))).encode()
            urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8101/add", data=body))

        ui = {"slop": {}, "engineered": {}}
        sizes = {"desktop": {"width": 1280, "height": 800}, "phone": {"width": 390, "height": 844}}
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for kind, size in sizes.items():
                for name, base in (("slop", "http://127.0.0.1:8101"), ("engineered", "http://127.0.0.1:8102")):
                    page = browser.new_page(viewport=size)
                    if name == "engineered":
                        page.goto(base + "/login")
                        page.fill("#username", "officer01")
                        page.fill("#password", "waste2026")
                        page.click("#go")
                        page.wait_for_url(base + "/")
                        page.wait_for_selector("#summary tr td")
                    else:
                        page.goto(base + "/")
                    page.wait_for_timeout(400)
                    ui[name][kind] = page.evaluate(MEASURE_JS)
                    page.screenshot(path=str(OUT_DIR / f"{name}-{kind}.png"), full_page=(kind == "phone"))
                    page.close()
            browser.close()
        return ui
    finally:
        for server in servers:
            server.terminate()


# ---------- the ten-row table ----------
def build_table(contract, code, ui):
    def count(category, who):
        rows = [r for r in contract if r["category"] == category]
        return sum(1 for r in rows if r[who]), len(rows)

    sv, vt = count("validation", "slop")
    ev, _ = count("validation", "engineered")
    se, et = count("errors", "slop")
    ee, _ = count("errors", "engineered")
    ss, st = count("security", "slop")
    es, _ = count("security", "engineered")
    total = len(contract)
    slop_pass = sum(1 for r in contract if r["slop"])
    eng_pass = sum(1 for r in contract if r["engineered"])
    s, e = (ui or {}).get("slop", {}), (ui or {}).get("engineered", {})

    def phone(who, key, default="n/a"):
        return who.get("phone", {}).get(key, default)

    overflow_s, overflow_e = phone(s, "overflow_px"), phone(e, "overflow_px")
    return [
        ("Code structure",
         f"{code['slop']['files']} file, {code['slop']['lines']} lines. Page markup, SQL and request handling are mixed in two functions.",
         f"{code['engineered']['files']} Python files, {code['engineered']['lines']} lines, split into pipeline stages, API, login, database and seed modules. Each file has one job."),
        ("Readability",
         "No comments or docstrings. The page is built by gluing strings together, with the styles inside the Python file.",
         "A docstring on each module and stage. Pages are separate template files. The same field names are used from the CSV to the database."),
        ("Validation",
         f"None. {sv} of {vt} validation checks pass.",
         f"{ev} of {vt} validation checks pass: weight range, waste type, date, future date and duplicates."),
        ("Error handling",
         f"Bad input crashes the request or is silently saved. {se} of {et} error checks pass.",
         f"Clear 400/401/403/409 answers in one JSON format. {ee} of {et} error checks pass."),
        ("Security",
         f"Secret key written in the code, SQL built from f-strings, user text put into the page unescaped, no login. {ss} of {st} security checks pass.",
         f"Parameterized SQL, hashed passwords, secret key from an environment variable, role checks, text escaped before it is shown. {es} of {st} security checks pass."),
        ("Accessibility",
         f"{s.get('desktop', {}).get('labelled', 'n/a')} of {s.get('desktop', {}).get('inputs', 'n/a')} form fields have a label (placeholders only). Text is light grey on white.",
         f"{e.get('desktop', {}).get('labelled', 'n/a')} of {e.get('desktop', {}).get('inputs', 'n/a')} form fields have a label. Text colors follow the light or dark setting."),
        ("Responsiveness",
         f"At 390 px wide the page scrolls sideways by {overflow_s} px. Viewport tag: {'yes' if s.get('phone', {}).get('viewport_meta') else 'no'}.",
         f"At 390 px wide the page scrolls sideways by {overflow_e} px. Viewport tag: {'yes' if e.get('phone', {}).get('viewport_meta') else 'no'}."),
        ("Performance (by design, not benchmarked)",
         "Reads every row of the table on each visit and writes them all into the page.",
         "The dashboard asks the API for the 10 latest rows. API lists are capped at 500."),
        ("Tests",
         f"{code['slop']['tests']} tests. Passes {slop_pass} of {total} shared checks.",
         f"{code['engineered']['tests']} unit tests in the project. Passes {eng_pass} of {total} shared checks."),
        ("Documentation",
         "None.",
         "README with demo accounts and run steps, API endpoint table, pipeline diagram and notes."),
    ]


def write_markdown(table, contract, code):
    lines = ["# AI slop vs. engineered", "",
             f"Prompt used for the slop version: \"{PROMPT}\"", "",
             "| Area | AI slop (unreviewed) | Engineered |", "|---|---|---|"]
    lines += [f"| {a} | {s} | {e} |" for a, s, e in table]
    lines += ["", "## Same checks, both versions", "", "| Check | Slop | Engineered |", "|---|---|---|"]
    lines += [f"| {r['title']} | {'pass' if r['slop'] else 'FAIL'} | {'pass' if r['engineered'] else 'FAIL'} |"
              for r in contract]
    (ROOT / "docs" / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    previous = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    contract, code = contract_results(), code_stats()
    ui = capture_ui() or previous.get("ui")
    table = build_table(contract, code, ui)
    data = {"generated": date.today().isoformat(), "prompt": PROMPT, "contract": contract,
            "code": code, "ui": ui, "table": [{"area": a, "slop": s, "engineered": e} for a, s, e in table]}
    RESULTS.write_text(json.dumps(data, indent=2), encoding="utf-8")
    write_markdown(table, contract, code)
    passed = sum(1 for r in contract if r["slop"])
    print(f"Slop passes {passed} of {len(contract)} shared checks; engineered passes "
          f"{sum(1 for r in contract if r['engineered'])}.")


if __name__ == "__main__":
    main()
