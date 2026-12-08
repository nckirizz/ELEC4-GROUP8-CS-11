# AI slop vs. engineered

Prompt used for the slop version: "Make a dashboard for a barangay solid waste collection log with a form to add collections."

| Area | AI slop (unreviewed) | Engineered |
|---|---|---|
| Code structure | 1 file, 48 lines. Page markup, SQL and request handling are mixed in two functions. | 17 Python files, 1459 lines, split into pipeline stages, API, login, database and seed modules. Each file has one job. |
| Readability | No comments or docstrings. The page is built by gluing strings together, with the styles inside the Python file. | A docstring on each module and stage. Pages are separate template files. The same field names are used from the CSV to the database. |
| Validation | None. 0 of 6 validation checks pass. | 6 of 6 validation checks pass: weight range, waste type, date, future date and duplicates. |
| Error handling | Bad input crashes the request or is silently saved. 0 of 3 error checks pass. | Clear 400/401/403/409 answers in one JSON format. 3 of 3 error checks pass. |
| Security | Secret key written in the code, SQL built from f-strings, user text put into the page unescaped, no login. 0 of 3 security checks pass. | Parameterized SQL, hashed passwords, secret key from an environment variable, role checks, text escaped before it is shown. 3 of 3 security checks pass. |
| Accessibility | 0 of 4 form fields have a label (placeholders only). Text is light grey on white. | 17 of 17 form fields have a label. Text colors follow the light or dark setting. |
| Responsiveness | At 390 px wide the page scrolls sideways by 770 px. Viewport tag: no. | At 390 px wide the page scrolls sideways by 0 px. Viewport tag: yes. |
| Performance (by design, not benchmarked) | Reads every row of the table on each visit and writes them all into the page. | The dashboard asks the API for the 10 latest rows. API lists are capped at 500. |
| Tests | 0 tests. Passes 1 of 13 shared checks. | 137 unit tests in the project. Passes 13 of 13 shared checks. |
| Documentation | None. | README with demo accounts and run steps, API endpoint table, pipeline diagram and notes. |

## Same checks, both versions

| Check | Slop | Engineered |
|---|---|---|
| Someone who is not logged in cannot add records | FAIL | pass |
| Text with an apostrophe (O'Brien Street) never crashes the server or the database | FAIL | pass |
| The same record sent twice is not stored twice | FAIL | pass |
| Errors come back as JSON with an 'error' message | FAIL | pass |
| A date in the future is rejected | FAIL | pass |
| HTML typed into a field is not put into the page as real HTML | FAIL | pass |
| An impossible date (2026-13-45) is rejected | FAIL | pass |
| A missing field gets a clear 400 answer, not a server crash | FAIL | pass |
| A negative weight is rejected | FAIL | pass |
| A weight of 'abc' gets a clear 400 answer, not a server crash | FAIL | pass |
| An unknown waste type ('plastic') is rejected | FAIL | pass |
| A valid record is accepted and saved | pass | pass |
| A weight of 0 or 999,999 kg is rejected | FAIL | pass |
