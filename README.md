# EcoTrack: Barangay Waste Log (CS-11)

![Python](https://img.shields.io/badge/python-3.11%2B-green) ![Flask](https://img.shields.io/badge/flask-3-green) ![Tests](https://img.shields.io/badge/tests-191%20passing-brightgreen) ![Deploy](https://img.shields.io/badge/deploy-Render-green)

**Solid Waste Collection Log and Segregation Compliance Report** for the barangays of Lingayen, Pangasinan.
ELEC 4 (Python) case study, Group 8.

**Live site:** https://barangay-waste-log.onrender.com (free plan: the first visit after a quiet period can take about a minute to wake up)
**Repository:** https://github.com/nckirizz/ELEC4-GROUP8-CS-11

> All collection, violation and account data is **made up** for the demo. Only the barangay names are real.

## 1. Project title, live URL and badges

**EcoTrack (Barangay Waste Log): Solid Waste Collection Log and Segregation Compliance Report** (CS-11, ELEC 4 Python, Group 8)

- Live URL: https://barangay-waste-log.onrender.com
- Repository: https://github.com/nckirizz/ELEC4-GROUP8-CS-11

## 2. Problem statement, objectives and intended users

**Problem.** Barangay solid waste officers keep collection weights and segregation problems on paper or in notebooks. Totals per purok are slow to add up, mistakes and duplicates slip in, and the municipal ENRO has no quick way to see which puroks are not segregating well. RA 9003 (the Ecological Solid Waste Management Act) requires LGUs to divert at least 25% of waste from disposal.

**Objectives.**
- Record every collection (date, barangay, purok, waste type, kilograms) with validation, so bad rows are rejected with a reason.
- Log segregation violations and keep route and schedule records (day, time, collector) for every purok.
- Compute the diversion rate and a compliance status for every purok and barangay, and show a monthly report with charts.
- Show the week's weather so rainy days can be planned for.

**Intended users.**

| Role | What they do in the system |
|---|---|
| Barangay environment officer | Manages collections, violations, routes, puroks and accounts; uploads CSV files; reads reports; has the collectors' phone numbers |
| Garbage collector | Logs collections and violations from the route (phone first); sees the weather, today's route and a route map |
| Municipal ENRO | Read-only: dashboard, records and monthly compliance report; can find the officers' phone numbers |

The group's compliance target is a **diversion rate of 50%**. This is **our own assumption** (RA 9003 requires at least 25%) and can be changed in one place, `TARGET_DIVERSION_PERCENT` in `pipeline/process.py`.

## 3. Features

- Login with three roles; a different menu and home page for each role. Long explanations are hidden behind a small "?" icon that shows its text on hover or tap.
- **Collections** page: an add form on top (collectors and officers) with one kilo box per waste type, so one pickup with several waste types is saved in one go (one record per type) and every collection below (October and November 2026), with filters (barangay, purok, waste type, month), sorting, and edit/delete for officers. The ENRO sees the list only.
- **Violations** page: the same layout for segregation violations (log, list, mark resolved).
- **Missed-route alert** (officer and ENRO dashboard): today's routes that are still not marked done two hours after their start time (Lingayen time), with the collector's phone number; refreshes every 5 minutes.
- **Download Excel** on Collections, Violations and the monthly Report: a formatted `.xlsx` made on the server with openpyxl (`services/excel.py`): title block, green header, banded rows, filter arrows, frozen header, real dates, kilos and percentages, a totals row, coloured status words and print setup. It holds exactly what the filters show (collectors get only their own puroks). The report file has Summary, Barangays, Puroks and Violations-by-type sheets.
- **Draw a route**: on the Routes page an officer clicks "Draw this route" and clicks along the roads on the map (Undo point, Save, Cancel). The line is saved with the route (`routes.path`, a JSON list of points inside Lingayen) and everyone sees it; a route that is not drawn yet shows a sample line in its purok.
- **Mark as done**: on his home page the collector taps "Mark as done", enters the kilos per waste type, and they are saved as today's collections for that purok (through the same Validate, Clean and Store stages) while the route is marked finished; Undo removes the mark and the kilos saved with that tap (collections typed in on the Collections page stay). The officer's Routes page shows a Today column (done with the time, or not yet) and a line such as "Today (Thu): 3 of 6 routes done".
- **Collectors work only on their own puroks**: the forms list only the barangays and puroks on the collector's routes, the server refuses anything else (403), and his lists show only those puroks (a collector with no routes yet falls back to his area). Each saved record keeps who logged it.
- **Barangays and puroks** page (officers, under Manage): all 32 barangays of Lingayen with their puroks; add and rename puroks ("purok1" is tidied to "Purok 1"). All 32 barangays have sample puroks, routes, collections and violations, so every dropdown, the dashboard and the report cover the whole town.
- Routes and schedule per purok with day **and collection time**, the collector and his phone number, and a **route map** (OpenStreetMap through Leaflet) with the garbage truck at the start: the line an officer drew, or a sample line (snapped to roads with OSRM) until one is drawn.
- Dashboard with stat cards, compliance per barangay and per purok, and the weather card at the top of the collector's home page (collectors are the ones out on the route; the officer and ENRO dashboards stay focused on compliance numbers).
- **Sort controls** on every table: click a heading or use the "Sort by" box (dashboard, report, collections, violations, routes, barangays, accounts, contacts).
- **Pages of 10 rows** on every list (collections, violations, routes, barangays, accounts, contacts, dashboard, report, pipeline, SMS log, tests): "Showing 11–20 of 4,341" with Previous, page numbers and Next. Sorting and filters work on all rows, not only the page on screen, and printing shows every row (`paginate()` in `static/app.js`).
- **Import** next to every Download Excel (officers): choose an `.xlsx` or `.csv` file and the rows are added. The file that Download Excel gives can be edited in Excel and imported back: the title lines and the Total row are skipped, rows already saved are counted and skipped, and every other problem is listed with its row number. Collection imports go through all five pipeline stages and show up in the pipeline run log (`services/importer.py`).
- **Text messages (SMS)** (officers send, ENRO can read the log; under Manage): one click texts every collector his routes for today, or texts the collectors whose routes are late (each route once a day); the dashboard's late-route card has the same button; an officer can also write his own message to one person, all collectors, the collectors of one barangay, all officers or all ENRO staff (Contacts has a Text link per person). Every text is saved in the SMS log with its status. It sends through TextBee (free, from an Android phone's SIM) or Semaphore (Philippine gateway); without a key it runs in **test mode** (texts are checked and logged but not sent). See section 11.
- **System tests** page (officers and ENRO, under Manage): shows whether the system PASSED or FAILED its unit tests, with every test and its result, read from `docs/test-results.txt`; an officer can run all tests again on the server (in a separate process with a throw-away database).
- **One theme on every page**: green and white everywhere, including Architecture, Compare, Pipeline, Report and Accounts (they no longer switch to dark colours when the computer is in dark mode).
- **Contacts** page: officers, collectors and ENRO with phone numbers (made-up sample numbers).
- Monthly compliance report with charts (kilograms by waste type, diversion rate against the target), sortable tables and a print button.
- Five-stage data pipeline with CSV upload, a run log and a rejected-rows list.
- User accounts with phone numbers and, for collectors, an **area** (the barangays they cover, grouped by their real map positions into 10 areas with two collectors each: for example collectors 01-02 cover Maniboc, Pangapisan North, Pangapisan Sur and Dorongan, and 19-20 cover Estanza and Sabangan). A route can only be given to a collector who covers that barangay, and a new route shows up at once on that collector's home page and My routes.
- Dashboard **month picker**: all months or one month; the stat cards and both compliance tables follow it (a purok's rating is for the chosen month, so "puroks needing improvement" changes with the month).
- Dashboard stat cards include **barangays covered** (out of 32). "Puroks needing improvement" counts only puroks that already have collections, so a new purok is rated after its first collection.
- Architecture page and a Compare page (AI slop vs. engineered).

| Login | Officer dashboard |
|---|---|
| ![Login](docs/screenshots/01-login.png) | ![Officer dashboard](docs/screenshots/02-officer-dashboard.png) |

| Collector (phone) | ENRO (read-only) |
|---|---|
| ![Collector on a phone](docs/screenshots/09-collector-phone.png) | ![ENRO dashboard](docs/screenshots/10-enro-dashboard.png) |

![Routes](docs/screenshots/03-routes.png)
![Collections](docs/screenshots/12-collections.png)
![Violations](docs/screenshots/13-violations.png)
![Barangays](docs/screenshots/14-barangays.png)
![Contacts](docs/screenshots/15-contacts.png)
![Monthly report](docs/screenshots/04-monthly-report.png)
![Pipeline page](docs/screenshots/05-pipeline.png)
![Accounts](docs/screenshots/06-accounts.png)
![Text messages](docs/screenshots/17-sms.png)
![Import from Excel](docs/screenshots/18-import.png)

## 4. Tech stack

| Part | Choice |
|---|---|
| Language and runtime | Python 3.11 or newer (Render runs 3.12.7) |
| Framework | Flask 3 with a `/api` Blueprint; gunicorn in production |
| Database | SQLite (`schema.sql`) |
| Frontend | Plain HTML, CSS and JavaScript (Jinja templates, inline SVG charts, shared `static/app.js`); Mermaid 10.9.1 for the pipeline diagram and Leaflet 1.9.4 for the route map (both kept in `static/vendor/`) |
| Testing | `unittest` (standard library) with `unittest.mock` for the weather API |
| Hosting | Render (free web service), code on GitHub |

**Installed Python modules** (`pip freeze`; identical to `requirements.txt`):

```
blinker==1.9.0
certifi==2026.10.18
charset-normalizer==3.5.1
click==8.5.0
et_xmlfile==2.0.0
Flask==3.1.3
gunicorn==27.0.1
idna==3.20
itsdangerous==2.2.0
Jinja2==3.1.6
MarkupSafe==3.0.3
openpyxl==3.1.5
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
| File input / output | `pipeline/acquire.py`: reads CSV; `pipeline/run.py`: `write_report` writes JSON; `services/excel.py`: builds the `.xlsx` downloads; `services/weather.py`: logging |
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
| DELETE | /api/puroks/<id> | Delete a purok with no collections or violations (its routes go with it); 409 otherwise | - | `{"deleted":33,"routes_removed":1}` | officer |
| GET | /api/collections | List (filters: barangay, purok, waste_type, month=YYYY-MM, limit up to 2000) | - | `[{"id":1,"collected_on":"2026-11-30","barangay":"Maniboc","purok":"Purok 1","waste_type":"recyclable","weight_kg":55}]` | any |
| POST | /api/collections | Add a collection | `date`, `barangay`, `purok`, `waste_type`, `weight_kg` | 201 the new record | collector, officer |
| PUT | /api/collections/<id> | Edit | same as POST | 200 | officer |
| DELETE | /api/collections/<id> | Delete | - | `{"deleted":5}` | officer |
| GET | /api/violations | List | - | `[{"id":1,"violation_type":"Mixed waste",...}]` | any |
| POST | /api/violations | Log a violation | `recorded_on`, `barangay`, `purok`, `violation_type`, `description` | 201 | collector, officer |
| PUT / DELETE | /api/violations/<id> | Edit / delete | as POST (+ `resolved`) | 200 | officer |
| GET | /api/routes?barangay=&mine=1 | Routes and schedule | - | `[{"day":"Mon","time":"06:00","purok":"Purok 1","path":[[16.029,120.2205],...]}]` | any |
| POST / PUT / DELETE | /api/routes[/<id>] | Manage routes | `name`, `barangay`, `purok`, `day`, `time` (HH:MM, default 06:00), `collector_id` | 201 / 200 | officer |
| GET | /api/users | List accounts | - | `[{"id":1,"username":"officer01","role":"officer","phone":"0900 000 0001"}]` | officer |
| GET | /api/contacts | Name, role and phone of every account (no usernames) | - | `[{"name":"Maria Santos","role":"officer","phone":"0900 000 0001"}]` | any |
| POST / PUT / DELETE | /api/users[/<id>] | Manage accounts (cannot delete yourself or the last officer) | `username`, `full_name`, `role`, `password`, `phone` (optional, 09XX XXX XXXX), `area` (collectors: list of barangays) | 201 / 200 | officer |
| PUT | /api/routes/<id>/path | Save the line an officer drew (empty list removes it) | `path`: list of `[lat, lng]`, 2 to 500 points inside Lingayen | `{"id":9,"path":[[16.029,120.2205],...]}` | officer |
| GET | /api/collections.xlsx, /api/violations.xlsx | Formatted Excel download (same filters as the lists) | - | `.xlsx` file | any (collectors: own puroks) |
| POST | /api/collections/import | Import collections from an `.xlsx` or `.csv` (multipart `file`; runs the pipeline) | file | `{"rows":572,"saved":1,"already_saved":570,"rejected":[{"row":7,"reason":"waste_type: unknown waste type"}]}` | officer |
| POST | /api/violations/import | Import violations (columns Date, Barangay, Purok, Violation, Notes, Status) | file | `{"rows":5,"saved":2,"already_saved":0,"rejected":[...]}` | officer |
| GET | /api/sms | SMS log (last 500) and the mode (live provider or test mode) | - | `{"status":{"provider":"test","live":false},"messages":[...]}` | officer, enro |
| POST | /api/sms | Text one or more people (at most 60) | `user_ids`, `message` (up to 320 characters) | `{"sent":0,"test":3,"failed":0,"messages":[...]}` | officer |
| POST | /api/sms/reminders | Text each collector his routes for today (once a day) | - | `{"test":6,"skipped":0,"day":"Mon"}` | officer |
| POST | /api/sms/late | Text collectors whose routes are late today (each route once a day) | - | `{"test":2,"skipped":1}` | officer |
| GET | /api/tests | Saved unit test results and the last run from the page | - | `{"saved":{"ran":234,"result":"passed","tests":[...]}}` | officer, enro |
| POST | /api/tests/run | Run all unit tests on the server (background; 409 if already running) | - | 202 `{"running":true}` | officer |
| GET | /api/reports/monthly.xlsx?month= | Monthly report as an Excel workbook (4 sheets) | - | `.xlsx` file | officer, enro |
| GET | /api/routes/late | Today's routes not done 2 hours after their start | - | `{"day":"Mon","scheduled_today":6,"late":[{"name":"Route 1","collector":"...","minutes_late":45}]}` | officer, enro |
| POST / DELETE | /api/routes/<id>/done | Mark today's route as finished / undo (route rows also return `done_today`) | `weights`: kg per waste type, saved as collections | 201 `{"route_id":9,"done_on":"2026-12-10","done_at":"07:45"}` | collector (own routes), officer |
| GET | /api/weather | 7-day forecast (cached) | - | `{"available":true,"days":[...]}` | any |
| GET | /api/summary?month= | Compliance per purok (optional month YYYY-MM) | - | `[{"barangay":"Maniboc","purok":"Purok 1","diversion_rate":60.8,"status":"compliant"}]` | any |
| GET | /api/reports/months | Months that have data | - | `["2026-11"]` | any |
| GET | /api/reports/monthly?month=2026-11 | Monthly report | - | `{"totals":{...},"puroks":[...],"barangays":[...]}` | any |
| GET | /api/pipeline/runs | Recent pipeline runs | - | `[{"stages":[...]}]` | any |
| GET | /api/pipeline/runs/<run_id>/rejects | Rejected rows of a run | - | `[{"row":3,"reason":"..."}]` | any |
| POST | /api/pipeline/upload | Upload a CSV (multipart `file`) | file | `{"saved":5,"rejected_total":7,...}` | officer |

## 9. External APIs

| API | Link | Purpose | Key |
|---|---|---|---|
| Open-Meteo | https://open-meteo.com | 7-day weather forecast for Lingayen, shown on the collector's home page | No key |
| OpenStreetMap tiles | https://www.openstreetmap.org | Background map tiles for the route map (loaded by the visitor's browser through Leaflet) | No key |
| OSRM demo router | https://project-osrm.org | Road path for the sample route line, so it follows real roads; a dashed straight line is shown if it is unreachable | No key |
| TextBee SMS gateway | https://textbee.dev | Sends the SMS from an Android phone's SIM (route reminders, late routes, officer messages) | Free API key (`TEXTBEE_API_KEY`) |
| Semaphore SMS (optional) | https://semaphore.co | The same, through a Philippine SMS gateway (paid credits) | `SEMAPHORE_API_KEY` |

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
| `SMS_PROVIDER` | `textbee`, `semaphore`, or empty for test mode (texts logged, not sent) | `textbee` |
| `TEXTBEE_API_KEY` | API key from the TextBee dashboard | (secret) |
| `TEXTBEE_DEVICE_ID` | Optional: which registered phone sends | (from the dashboard) |
| `SEMAPHORE_API_KEY` / `SEMAPHORE_SENDER` | Only for Semaphore | (secret) / `ECOTRACK` |

**Turning on real SMS for free (TextBee):**

1. Create an account at https://textbee.dev and install the TextBee app on an Android phone with a SIM and load.
2. In the app, log in and register the phone; in the TextBee dashboard, create an API key.
3. On Render: Environment, add `SMS_PROVIDER=textbee` and `TEXTBEE_API_KEY=<your key>`, then save (Render restarts the app). Locally, put the same two lines in `.env`.
4. The sample accounts have made-up numbers (0900 000 ...) and are never texted for real. Edit one account in Manage, Accounts and put a real number on it (for example your own), then send it a text from Manage, Text messages. The SMS page shows "Live" at the top when it is on.

## 12. Database setup and sample data

Tables (`schema.sql`): `users`, `barangays`, `puroks`, `routes`, `route_done`, `collections`, `violations`, `pipeline_runs`, `pipeline_rejects`, `sms_log`. A purok belongs to a barangay; collections, violations and routes point at a purok.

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
| users | 60 (each with a made-up sample phone number) |
| barangays (real Lingayen names) | 32, every one with puroks and data |
| puroks | 125: Purok 1 to 8 in Libsong East, Maniboc, Pangapisan North and Poblacion, and 3 to 8 in each of the other 28 barangays (about one per 1,000 people, from the 2020 census on PhilAtlas) |
| routes | 125 (one per purok, Mon to Sat, no collector has two routes at the same time) |
| collections | 4,341 (October and November 2026; smaller puroks put out less garbage) |
| violations | 300 |

The purok names and counts are made up for the demo (Lingayen's real purok lists are not published together). The barangay names, centres and populations are real, from [PhilAtlas](https://www.philatlas.com/luzon/r01/pangasinan/lingayen.html).

**Test accounts for the panel** (test data only, password `waste2026`): `officer01`, `collector01`, `enro01`. Passwords are stored hashed. Names are made up.

## 13. Testing

```
python -m unittest discover -s tests -v
```

241 tests cover every pipeline stage and rule class, the custom exceptions, every API endpoint (success, validation errors, wrong role, not logged in), the pages, the report maths, the seed script, the Excel export and import, the weather service and the SMS service (every outside call is mocked with `unittest.mock.patch`: success, refusal, timeout, cache), the System tests page and the one-theme rule. `tests/contract.py` holds the shared checks that are also run against the AI-slop version.

The saved output is `docs/test-results.txt`, made with the command from the requirements:

```
python -m unittest discover -s tests -v 2> docs/test-results.txt
```

The **System tests** page (Manage, System tests) shows that file as PASSED or FAILED with every test and its result, and an officer can run the tests again from there.

![Test results](docs/screenshots/11-tests.png)
![System tests page](docs/screenshots/16-system-tests.png)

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
- **PhilAtlas** was used for the barangay centre points on the route map.
- **Open-Meteo** is a data source, not an AI tool.
- Every change went through a pull request and the unit tests. Each member must be able to explain the parts of the code in their own words.

## 17. Contributors

| Name | GitHub username | Role |
|---|---|---|
| Nick Irish Perez | nckirizz | FILL IN: for example lead developer (pipeline, API, deployment) |
| Marielle Caampued | FILL IN | FILL IN: the part she built |
| Jc Argel Balcarse | FILL IN | FILL IN: the part he built |
