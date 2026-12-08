# Barangay Waste Log (CS-11)

Solid Waste Collection Log and Segregation Compliance Report. ELEC4 (Python), Group 8.

Live demo: https://barangay-waste-log.onrender.com

## Run locally
```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pip list
python -m unittest discover -s tests -v
python -m pipeline.run
python -m flask --app app run --debug --port 8080
```

(The remaining 17 README sections are filled in as we build.)

## Problem and Users

In many barangays, garbage collectors write down the weight of waste and
any segregation violations in notebooks. Because the records are on paper,
it is hard to add them up, check mistakes, or prepare a monthly report.

This system lets collectors log each collection by purok and waste type,
records households that did not segregate properly, and checks the data for
errors. It then computes the segregation compliance rate for each purok.

The users are:
- **Barangay environment officer** - reviews the records and the monthly
  compliance report.
- **Garbage collectors** - enter the collection weights and violations.
- **Municipal ENRO** - views the reports from the barangays.

## Demo accounts
All demo accounts use the password `waste2026` (demo only).

| Role | Usernames | Can do |
|---|---|---|
| Barangay environment officer | officer01 to officer20 | Read everything, add collections and violations |
| Garbage collector | collector01 to collector20 | Read everything, add collections and violations |
| Municipal ENRO | enro01 to enro20 | Read-only reports |

On start, the app fills an empty database with demo data (8 puroks, routes,
about 136 collections, 30 violations, 60 users). Set `SEED_DEMO_DATA=0` to turn this off.

## Deploy on Render
`render.yaml` holds the settings: build `pip install -r requirements.txt`,
start `gunicorn app:app`, and a generated `SECRET_KEY`. The free plan has no
permanent disk, so the database is rebuilt from the demo data after each restart.