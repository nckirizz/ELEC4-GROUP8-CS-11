# REST API (/api)

All responses are JSON. Errors look like `{"error": "reason"}`.

| Method | Path | What it does | Success | Errors |
|---|---|---|---|---|
| GET | /api/health | Is the server up | 200 | |
| GET | /api/barangays | List barangays | 200 | |
| GET | /api/collections | List collections. Optional `barangay`, `waste_type`, `limit` (1 to 500) | 200 | 400 bad limit or waste_type |
| POST | /api/collections | Add a collection (`date`, `barangay`, `waste_type`, `weight_kg`) | 201 | 400 invalid, 409 already stored |
| GET | /api/violations | List violations | 200 | |
| POST | /api/violations | Add a violation (`recorded_on`, `barangay`, `violation_type`, optional `description`) | 201 | 400 invalid or unknown barangay |
| GET | /api/summary | Diversion rate, status and violation count per barangay | 200 | |
| GET | /api/reports/months | Months that have collections, newest first | 200 | 401 |
| GET | /api/reports/monthly | Monthly compliance report: `month=2026-11`. Totals, per-barangay diversion, violations | 200 | 400 bad month |
| GET | /api/pipeline/runs | The 20 latest pipeline runs, each with its five stages | 200 | 401 |
| GET | /api/pipeline/runs/<run_id>/rejects | Rejected rows of one run, with stage and reason | 200 | 400 bad run id |
| POST | /api/pipeline/upload | Upload a CSV (multipart field `file`, .csv, UTF-8, at most 1 MB and 2,000 rows) and run the pipeline | 200 | 400 bad file or columns, 403 ENRO, 413 too large |

Validation reuses the pipeline's Validate and Clean stages, so the API and the
CSV pipeline accept exactly the same data.

Login: `POST /api/login`, `POST /api/logout`, `GET /api/me`. Every endpoint except
`/api/health` and `/api/login` needs a login (401). ENRO accounts cannot add data (403).

## GET /api/weather

Needs login (any role). Always returns 200.

- Forecast available: `{"available": true, "place": "Lingayen, Pangasinan", "stale": false, "days": [{"date", "summary", "high_c", "low_c", "rain_mm", "rainy"}]}` (7 days). `rainy` is true at 5 mm or more.
- Open-Meteo down and nothing saved: `{"available": false, "message": "Weather is not available right now. The rest of the system is not affected."}`
- Open-Meteo down but an earlier answer exists: the earlier answer with `"stale": true`.

Source: Open-Meteo (free, no key). 5-second timeout, 30-minute cache. Place is set by `WEATHER_LAT`, `WEATHER_LON`, `WEATHER_PLACE` (defaults: Lingayen).

Note on HTTP 429: Open-Meteo's free plan limits requests per address, and Render shares its outgoing addresses, so the server's own request can be refused. When `/api/weather` answers `available: false`, the dashboard asks Open-Meteo directly from the visitor's browser (their own address, their own limit) and shows that result.

## Edit, delete and user accounts

| Method | Path | Role | Body | Success | Errors |
|---|---|---|---|---|---|
| PUT | /api/collections/<id> | officer | date, barangay, purok, waste_type, weight_kg | 200 updated record | 400 invalid, 404 not found, 409 duplicate |
| DELETE | /api/collections/<id> | officer | none | 200 `{"deleted": id}` | 404 |
| PUT | /api/violations/<id> | officer | recorded_on, barangay, purok, violation_type, description, resolved | 200 updated record | 400, 404 |
| DELETE | /api/violations/<id> | officer | none | 200 `{"deleted": id}` | 404 |
| GET | /api/users | officer | none | 200 list (no password data) | 401, 403 |
| POST | /api/users | officer | username, full_name, role, password | 201 new user | 400 invalid, 409 username taken |
| PUT | /api/users/<id> | officer | full_name, role, password (optional) | 200 | 400, 404, 409 last officer |
| DELETE | /api/users/<id> | officer | none | 200 | 404, 409 yourself or last officer |

Every error uses one format: `{"error": "message"}`. Usernames are lowercase letters, numbers, dot or underscore (3 to 30). Passwords are 8 to 72 characters and are stored hashed.

## Barangays, puroks and routes

Each barangay has puroks. Collections, violations and routes point at a purok.

| Method | Path | Role | Body | Success | Errors |
|---|---|---|---|---|---|
| GET | /api/barangays | any | - | 200 list with purok counts | 401 |
| GET | /api/puroks?barangay= | any | - | 200 list | 401 |
| POST | /api/puroks | officer | barangay, name | 201 created | 400 invalid, 403, 409 duplicate |
| PUT | /api/puroks/<id> | officer | name | 200 renamed (old records keep following it) | 400, 403, 404, 409 duplicate |
| GET | /api/routes?barangay=&mine=1 | any | - | 200 list | 401 |
| POST | /api/routes | officer | name, barangay, purok, day, stops, collector_id | 201 created | 400 invalid, 403 |
| PUT | /api/routes/<id> | officer | same as POST | 200 | 400, 403, 404 |
| DELETE | /api/routes/<id> | officer | - | 200 | 403, 404 |


## Added later

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | /api/collections?month=2026-10 | any | `month` must look like `YYYY-MM`; `limit` can be up to 2000 |
| GET | /api/contacts | any | `[{"name","role","phone"}]`, officers first; no usernames |
| POST / PUT | /api/users[/id] | officer | optional `phone`, a Philippine mobile number (`0917 123 4567`); 400 if it is not one |
| POST / PUT | /api/routes[/id] | officer | optional `time` as `HH:MM` (24-hour, default `06:00`); 400 otherwise. Route rows also return `time` and `collector_phone` |

## Import, messages and system tests

| Method | Path | Role | Body | Success | Errors |
|---|---|---|---|---|---|
| POST | /api/collections/import | officer | multipart `file` (.xlsx or .csv; columns Date, Barangay, Purok, Waste type, Weight) | 200 `{"rows","saved","already_saved","rejected":[{"row","stage","reason"}],"rejected_total","run_id"}`; the import is logged as a pipeline run | 400 wrong type, unreadable, no header, too many rows; 401; 403; 413 over 1 MB |
| POST | /api/violations/import | officer | multipart `file` (columns Date, Barangay, Purok, Violation, optional Notes and Status) | 200 same shape (no `run_id`) | 400, 401, 403, 413 |
| GET | /api/messages/unread | any | - | 200 `{"unread"}` | 401 |
| GET | /api/messages | any | - | 200 one entry per chat: `user_id`, `name`, `role`, `last`, `last_at`, `last_from_me`, `unread` | 401 |
| GET | /api/messages/people | any | - | 200 the people I may message (officers: everyone; others: officers) | 401 |
| GET | /api/messages/with/<id> | any | - | 200 `{"with":{"user_id","name","role","phone","can_reply"},"messages":[{"id","body","kind","sent_at","read_at","mine"}]}`; marks their messages read | 401, 404 |
| POST | /api/messages | any | `{"to":[ids],"body":"..."}` (1 to 60 people, 1 to 1,000 characters) | 201 `{"sent","ids"}` | 400; 401; 403 when a collector or ENRO messages someone who is not an officer |
| POST | /api/messages/reminders | officer | - | 200 `{"sent","skipped","day"}` (each collector once a day) | 401, 403 |
| POST | /api/messages/late | officer | - | 200 `{"sent","skipped"}` (each late route once a day) | 401, 403 |
| GET | /api/routes/late | officer, enro | - | each late route also has `collector_id` and `messaged` (true once it was messaged today) | 401, 403 |
| GET | /api/tests | officer, enro | - | 200 `{"saved":{"ran","passed","failed","errors","result","tests":[...]},"live":{...},"command"}` | 401, 403 |
| POST | /api/tests/run | officer | - | 202 the run started (poll GET /api/tests) | 401, 403, 409 already running |
