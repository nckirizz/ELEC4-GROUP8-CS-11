# Barangay Waste Log (CS-11)

![Python](https://img.shields.io/badge/python-3.11%2B-green) ![Flask](https://img.shields.io/badge/flask-3-green) ![Tests](https://img.shields.io/badge/tests-140%20passing-brightgreen) ![Deploy](https://img.shields.io/badge/deploy-Render-green)

**Solid Waste Collection Log and Segregation Compliance Report** for the barangays of Lingayen, Pangasinan.
ELEC 4 (Python) case study, Group 8.

**Live site:** https://barangay-waste-log.onrender.com (free plan: the first visit after a quiet period can take about a minute to wake up)
**Repository:** https://github.com/nckirizz/ELEC4-GROUP8-CS-11

> All collection, violation and account data is **made up** for the demo. Only the barangay and street names are real.

## 1. Project title, live URL and badges

**Barangay Waste Log: Solid Waste Collection Log and Segregation Compliance Report** (CS-11, ELEC 4 Python, Group 8)

- Live URL: https://barangay-waste-log.onrender.com
- Repository: https://github.com/nckirizz/ELEC4-GROUP8-CS-11

## 2. Problem statement, objectives and intended users

**Problem.** Barangay solid waste officers keep collection weights and segregation problems on paper or in notebooks. Totals per purok are slow to add up, mistakes and duplicates slip in, and the municipal ENRO has no quick way to see which puroks are not segregating well. RA 9003 (the Ecological Solid Waste Management Act) requires LGUs to divert at least 25% of waste from disposal.

**Objectives.**
- Record every collection (date, barangay, purok, waste type, kilograms) with validation, so bad rows are rejected with a reason.
- Log segregation violations and keep route and schedule records with the streets the collector passes.
- Compute the diversion rate and a compliance status for every purok and barangay, and show a monthly report with charts.
- Show the week's weather so rainy days can be planned for.

**Intended users.**

| Role | What they do in the system |
|---|---|
| Barangay environment officer | Manages collections, violations, routes, puroks and accounts; uploads CSV files; reads reports |
| Garbage collector | Logs collections and violations from the route (phone first); sees "my routes" |
| Municipal ENRO | Read-only: dashboard and monthly compliance report |

The group's compliance target is a **diversion rate of 50%**. This is **our own assumption** (RA 9003 requires at least 25%) and can be changed in one place, `TARGET_DIVERSION_PERCENT` in `pipeline/process.py`.

## 3. Features

- Login with three roles; a different menu and home page for each role.
- Two-level areas: barangay, then purok. Officers can add and rename puroks.
- Collections and violations: add, edit and delete (edit and delete for officers), with validation messages.
- Routes and schedule: day, collector, and the real streets of the barangay.
- Dashboard with stat cards, compliance per barangay and per purok, and a 7-day weather forecast (Open-Meteo).
- Monthly compliance report with charts (kilograms by waste type, diversion rate against the target) and a print button.
- Five-stage data pipeline with CSV upload, a run log and a rejected-rows list.
- User accounts: officers create, edit and delete accounts.
- Architecture page and a Compare page (AI slop vs. engineered).

| Login | Officer dashboard |
|---|---|
| ![Login](docs/screenshots/01-login.png) | ![Officer dashboard](docs/screenshots/02-officer-dashboard.png) |

| Collector (phone) | ENRO (read-only) |
|---|---|
| ![Collector on a phone](docs/screenshots/09-collector-phone.png) | ![ENRO dashboard](docs/screenshots/10-enro-dashboard.png) |

![Routes](docs/screenshots/03-routes.png)
![Monthly report](docs/screenshots/04-monthly-report.png)
![Pipeline page](docs/screenshots/05-pipeline.png)
![Accounts](docs/screenshots/06-accounts.png)

## 4. Tech stack

| Part | Choice |
|---|---|
| Language and runtime | Python 3.11 or newer (Render runs 3.12.7) |
| Framework | Flask 3 with a `/api` Blueprint; gunicorn in production |
| Database | SQLite (`schema.sql`) |
| Frontend | Plain HTML, CSS and JavaScript (Jinja templates, inline SVG charts); Mermaid 10.9.1 for the pipeline diagram (copy kept in `static/vendor/`) |
| Testing | `unittest` (standard library) with `unittest.mock` for the weather API |
| Hosting | Render (free web service), code on GitHub |

**Installed Python modules** (`pip freeze`; identical to `requirements.txt`):

```
blinker==1.9.0
certifi==2026.10.18
charset-normalizer==3.5.1
click==8.5.0
Flask==3.1.3
gunicorn==27.0.1
idna==3.20
itsdangerous==2.2.0
Jinja2==3.1.6
MarkupSafe==3.0.3
packaging==26.3
python-dotenv==1.2.3
requests==2.34.2
urllib3==2.8.0
Werkzeug==3.1.9
```

## 5. System architecture

Open the **Architecture page** in the running system (menu: About, then "How it works") or the saved copy in [`docs/architecture.html`](docs/architecture.html).

```mermaid
flowchart TB
  U[Users: officer, collector, ENRO] --> H[Hosting: GitHub + Render]
  H --> F[Frontend: Flask templates, JS, SVG charts]
  F -->|fetch /api JSON| B[Backend: Flask API, auth, pipeline, weather service]
  B -->|parameterized SQL| D[(SQLite)]
  B -->|HTTPS GET| X[Open-Meteo weather API]
```

![Architecture page](docs/screenshots/07-architecture.png)

## 6. Pipeline

Every collection row, from a CSV file or the form, goes through five stages. Each stage is its own class (a subclass of `PipelineStage`), they run in order from `pipeline/run.py`, and every run logs the records in and out of each stage (`pipeline_runs`) and each rejected row with its reason (`pipeline_rejects`).

```mermaid
flowchart LR
  SRC([CSV upload or seed file]) --> A[1 Acquire]
  A --> V[2 Validate]
  V -->|valid| C[3 Clean]
  V -->|rejected| R[(pipeline_rejects)]
  C --> S[4 Store]
  S --> DB[(SQLite)]
  S --> P[5 Process]
  P --> API[/api/summary and /api/reports/]
  API --> UI[Dashboard and monthly report]
  P -.->|every stage logs in and out counts| L[(pipeline_runs)]
```

| Stage | Input | What it does | Output |
|---|---|---|---|
| 1 Acquire (`pipeline/acquire.py`) | CSV file or uploaded stream | Checks required columns, file size (1 MB) and row limit (2,000) | List of row dictionaries |
| 2 Validate (`pipeline/validate.py`) | Rows | Rule classes check required values, waste type, weight (above 0 up to 5,000 kg) and date (real, not in the future); the first broken rule rejects the row | Valid rows + rejected rows with reasons |
| 3 Clean (`pipeline/clean.py`) | Valid rows | Trims text, fixes capital letters and date format, drops duplicates using a set | Clean rows |
| 4 Store (`pipeline/store.py`) | Clean rows | Saves new rows to SQLite; skips rows already stored; writes the run log | Stored rows |
| 5 Process (`pipeline/process.py`) | Stored rows | Diversion rate and status per purok, rolled up per barangay | Summaries |

Run it from the terminal: `python -m pipeline.run data/raw/collections_december.csv waste.db` (it also writes `data/processed/last_run.json`). More detail is in [`docs/pipeline.md`](docs/pipeline.md).

## 7. Course topics map

| Syllabus topic | Where it is used |
|---|---|
| Variables, data types, comments, input, arithmetic `+ - * / // % **` | `pipeline/process.py`: `_summary` (`*`, `/`), `truck_load` (`//`, `%`), `rate_spread` (`**`); `pipeline/run.py`: `main` (`input()`) |
| Strings and string methods, if / elif / else | `pipeline/clean.py`: `CleanStage.process` (`strip`, `split`, `title`, `lower`); `api.py`: `_route_fields`, `_name` |
| Loops: `for`, `while`, `break`, `continue` | `pipeline/validate.py`: `ValidateStage.process` (`while` with `break`); `pipeline/clean.py` and `pipeline/store.py` (`for`, `continue`) |
| Lists, tuples, dictionaries | `pipeline/process.py`: `process` (dictionary keyed by a tuple), `truck_load` (returns a tuple); `seed.py`: `STREETS` (dictionary of lists) |
| Functions, modules, sets | One class per stage in the `pipeline/` package; sets in `pipeline/validate.py` (`WASTE_TYPES`), `pipeline/acquire.py` (`REQUIRED_COLUMNS`), `pipeline/clean.py` (`seen`, duplicate check) |
| Exceptions | `pipeline/exceptions.py` (`WasteLogError`, `DataSourceError`, `ValidationError`); `pipeline/base.py`: `PipelineStage.run` (`try / except / else / finally`) |
| File input / output | `pipeline/acquire.py`: reads CSV; `pipeline/run.py`: `write_report` writes JSON; `services/weather.py`: logging |
| Recursion (one justified use) | `pipeline/process.py`: `tree_total`: sums the uneven municipality, barangay and purok tree, used by `/api/reports/monthly` |
| Classes, objects, constructors, `_protected` and `__private` | `models/collection.py`: `CollectionRecord` (`_notes`, `__checksum`), used in `pipeline/clean.py`; `pipeline/*.py` stage classes |
| Inheritance and polymorphism | `pipeline/base.py`: `PipelineStage.process` overridden by all five stages; `pipeline/validate.py`: `Rule` and its subclasses override `check()` |
| Git and GitHub | This repository: branches, pull requests and commits from every member (see Contributors) |

## 8. RESTful API

Base path `/api`. All bodies and answers are JSON. Errors always look like `{"error": "message"}` with the right status (400 invalid, 401 not logged in, 403 wrong role, 404 not found, 409 conflict). Every POST and PUT is validated on the server. More examples are in [`docs/api.md`](docs/api.md).

| Method | Path | Description | Body | Sample answer | Role |
|---|---|---|---|---|---|
| GET | /api/health | Health check | - | `{"status":"ok"}` | public |
| POST | /api/login | Log in | `username`, `password` | `{"id":1,"name":"Maria Santos","role":"officer"}` | public |
| POST | /api/logout | Log out | - | `{"ok":true}` | any |
| GET | /api/me | Who am I | - | `{"id":1,"name":"...","role":"officer"}` | any |
| GET | /api/barangays | The 32 barangays with purok counts | - | `[{"name":"Maniboc","puroks":8}]` | any |
| GET | /api/puroks?barangay= | Puroks | - | `[{"id":1,"barangay":"Maniboc","name":"Purok 1"}]` | any |
| POST | /api/puroks | Add a purok | `barangay`, `name` | 201 `{"id":33,...}` | officer |
| PUT | /api/puroks/<id> | Rename a purok (old records follow) | `name` | 200 `{"id":3,"name":"..."}` | officer |
| GET | /api/collections | List (filters: barangay, purok, waste_type, limit) | - | `[{"id":1,"collected_on":"2026-11-30","barangay":"Maniboc","purok":"Purok 1","waste_type":"recyclable","weight_kg":55}]` | any |
| POST | /api/collections | Add a collection | `date`, `barangay`, `purok`, `waste_type`, `weight_kg` | 201 the new record | collector, officer |
| PUT | /api/collections/<id> | Edit | same as POST | 200 | officer |
| DELETE | /api/collections/<id> | Delete | - | `{"deleted":5}` | officer |
| GET | /api/violations | List | - | `[{"id":1,"violation_type":"Mixed waste",...}]` | any |
| POST | /api/violations | Log a violation | `recorded_on`, `barangay`, `purok`, `violation_type`, `description` | 201 | collector, officer |
| PUT / DELETE | /api/violations/<id> | Edit / delete | as POST (+ `resolved`) | 200 | officer |
| GET | /api/routes?barangay=&mine=1 | Routes and schedule | - | `[{"day":"Mon","purok":"Purok 1","stops":"..."}]` | any |
| POST / PUT / DELETE | /api/routes[/<id>] | Manage routes | `name`, `barangay`, `purok`, `day`, `time` (HH:MM, default 06:00), `stops`, `collector_id` | 201 / 200 | officer |
| GET | /api/users | List accounts | - | `[{"id":1,"username":"officer01","role":"officer"}]` | officer |
| POST / PUT / DELETE | /api/users[/<id>] | Manage accounts (cannot delete yourself or the last officer) | `username`, `full_name`, `role`, `password` | 201 / 200 | officer |
| GET | /api/weather | 7-day forecast (cached) | - | `{"available":true,"days":[...]}` | any |
| GET | /api/summary | Compliance per purok | - | `[{"barangay":"Maniboc","purok":"Purok 1","diversion_rate":60.8,"status":"compliant"}]` | any |
| GET | /api/reports/months | Months that have data | - | `["2026-11"]` | any |
| GET | /api/reports/monthly?month=2026-11 | Monthly report | - | `{"totals":{...},"puroks":[...],"barangays":[...]}` | any |
| GET | /api/pipeline/runs | Recent pipeline runs | - | `[{"stages":[...]}]` | any |
| GET | /api/pipeline/runs/<run_id>/rejects | Rejected rows of a run | - | `[{"row":3,"reason":"..."}]` | any |
| POST | /api/pipeline/upload | Upload a CSV (multipart `file`) | file | `{"saved":5,"rejected_total":7,...}` | collector, officer |

## 9. External APIs

| API | Link | Purpose | Key |
|---|---|---|---|
| Open-Meteo | https://open-meteo.com | 7-day weather forecast for Lingayen, shown on the dashboard | No key |

The call has a 5 second timeout, a 30-minute cache and a friendly message if it fails (`services/weather.py`). Render shares outgoing addresses, so Open-Meteo sometimes answers HTTP 429 there; the dashboard then calls Open-Meteo from the visitor's browser instead. No payment provider is used: this system does not collect money.

## 10. Installation and run

```
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip list               # confirm the modules match section 4
python -m unittest discover -s tests -v
python -m scripts.seed --reset   # optional: rebuild the sample data
python -m flask --app app run --debug --port 8080
```

Open http://127.0.0.1:8080 and log in with one of the test accounts in section 12. The app also fills an empty database with the sample data on start.

## 11. Environment variables

Copy `.env.example` to `.env` (never commit `.env`).

| Variable | Meaning | Example |
|---|---|---|
| `SECRET_KEY` | Signs the login cookie | `change-me` (use a long random value in production) |
| `DATABASE_PATH` | SQLite file | `waste.db` |
| `SEED_DEMO_DATA` | `1` fills an empty database with sample data, `0` turns it off | `1` |
| `WEATHER_LAT` | Latitude for the forecast | `16.0214` |
| `WEATHER_LON` | Longitude for the forecast | `120.2316` |
| `WEATHER_PLACE` | Place name shown on the card | `Lingayen, Pangasinan` |

## 12. Database setup and sample data

Tables (`schema.sql`): `users`, `barangays`, `puroks`, `routes`, `collections`, `violations`, `pipeline_runs`, `pipeline_rejects`. A purok belongs to a barangay; collections, violations and routes point at a purok.

```mermaid
erDiagram
  barangays ||--o{ puroks : has
  puroks ||--o{ collections : receives
  puroks ||--o{ violations : has
  puroks ||--o{ routes : "is served by"
  users ||--o{ routes : drives
  users ||--o{ collections : records
```

Seed command: `python -m scripts.seed` (add `--reset` to start again). Sample CSV files with 20 or more rows are in `data/raw/`.

| Role | Sample users |
|---|---|
| Barangay environment officer | 20 (`officer01` to `officer20`) |
| Garbage collector | 20 (`collector01` to `collector20`) |
| Municipal ENRO | 20 (`enro01` to `enro20`) |

| Main table | Sample records |
|---|---|
| users | 60 |
| barangays (real Lingayen names) | 32 |
| puroks | 32 (Purok 1 to 8 in Libsong East, Maniboc, Pangapisan North and Poblacion) |
| routes | 32 |
| collections | 541 (November 2026) |
| violations | 60 |

**Test accounts for the panel** (test data only, password `waste2026`): `officer01`, `collector01`, `enro01`. Passwords are stored hashed. Names are made up.

## 13. Testing

```
python -m unittest discover -s tests -v
```

140 tests cover every pipeline stage and rule class, the custom exceptions, every API endpoint (success, validation errors, wrong role, not logged in), the pages, the report maths, the seed script and the weather service (the external call is mocked: success, timeout, errors, cache). `tests/contract.py` holds the shared checks that are also run against the AI-slop version.

![Test results](docs/screenshots/11-tests.png)

## 14. Deployment

Platform: **Render** (free web service), settings in `render.yaml`. Steps: push to `main` on GitHub; Render installs `requirements.txt` and starts `gunicorn app:app`; set `SECRET_KEY` in the Render dashboard. Free-tier limits we ran into: no permanent disk (the database is rebuilt with sample data on every restart), a slow first request after a quiet period, and shared outgoing addresses that make Open-Meteo answer HTTP 429 (handled by the browser fallback).

## 15. AI slop vs. engineered comparison

The "slop" version is one short prompt accepted as is, kept in `ai-slop/` and never deployed. Run the same checks on both versions with `python ai-slop/build_comparison.py`. The in-app **Compare** page (menu: About, then "UI before and after") shows the screenshots side by side.

| Slop (desktop) | Engineered (desktop) |
|---|---|
| ![Slop desktop](static/compare/slop-desktop.png) | ![Engineered desktop](static/compare/engineered-desktop.png) |

| Slop (phone) | Engineered (phone) |
|---|---|
| ![Slop phone](static/compare/slop-phone.png) | ![Engineered phone](static/compare/engineered-phone.png) |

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

## 16. AI usage disclosure

- **Claude (Anthropic)**, used through Claude Code and the Claude app, generated most of the code, tests, templates and documentation under Nick's direction, and explained them. The "slop" version in `ai-slop/` was also generated by AI on purpose and is not used.
- **Google Maps** and a published BIR zonal-value listing were used to find real street names; a group member checked them.
- **Open-Meteo** is a data source, not an AI tool.
- Every change went through a pull request and the unit tests. Each member must be able to explain the parts of the code in their own words.

## 17. Contributors

| Name | GitHub username | Role |
|---|---|---|
| Nick Irish Perez | nckirizz | FILL IN: for example lead developer (pipeline, API, deployment) |
| Marielle Caampued | FILL IN | FILL IN: the part she built |
| Jc Argel Balcarse | FILL IN | FILL IN: the part he built |
