# REST API (/api)

All responses are JSON. Errors look like `{"error": "reason"}`.

| Method | Path | What it does | Success | Errors |
|---|---|---|---|---|
| GET | /api/health | Is the server up | 200 | |
| GET | /api/puroks | List puroks | 200 | |
| GET | /api/collections | List collections. Optional `purok`, `waste_type`, `limit` (1 to 500) | 200 | 400 bad limit or waste_type |
| POST | /api/collections | Add a collection (`date`, `purok`, `waste_type`, `weight_kg`) | 201 | 400 invalid, 409 already stored |
| GET | /api/violations | List violations | 200 | |
| POST | /api/violations | Add a violation (`recorded_on`, `purok`, `violation_type`, optional `description`) | 201 | 400 invalid or unknown purok |
| GET | /api/summary | Diversion rate, status and violation count per purok | 200 | |
| GET | /api/reports/months | Months that have collections, newest first | 200 | 401 |
| GET | /api/reports/monthly | Monthly compliance report: `month=2026-11`. Totals, per-purok diversion, violations | 200 | 400 bad month |
| GET | /api/pipeline/runs | The 20 latest pipeline runs, each with its five stages | 200 | 401 |
| GET | /api/pipeline/runs/<run_id>/rejects | Rejected rows of one run, with stage and reason | 200 | 400 bad run id |
| POST | /api/pipeline/upload | Upload a CSV (multipart field `file`, .csv, UTF-8, at most 1 MB and 2,000 rows) and run the pipeline | 200 | 400 bad file or columns, 403 ENRO, 413 too large |

Validation reuses the pipeline's Validate and Clean stages, so the API and the
CSV pipeline accept exactly the same data.

Login: `POST /api/login`, `POST /api/logout`, `GET /api/me`. Every endpoint except
`/api/health` and `/api/login` needs a login (401). ENRO accounts cannot add data (403).
