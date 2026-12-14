# ai-slop (comparison only)

`app_slop.py` is the "before" version for the AI slop comparison (section 9 of the
project guide). It was written from one short prompt (quoted at the top of the file)
and **kept as it came out, without review or fixes**. The only edit is the `SLOP_DB`
line so the tests can use a temporary database.

**Never deploy it.** The real system does not import or serve anything from this folder.

- `build_comparison.py` runs the same tests against both versions, measures both pages
  and writes `static/compare/results.json` and `docs/comparison.md`.
- The shared tests are in `tests/contract.py`. Run `python ai-slop/build_comparison.py`
  (the screenshot step needs `pip install playwright` and `playwright install chromium`;
  without Playwright the script keeps the existing screenshots).
