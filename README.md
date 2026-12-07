# Barangay Waste Log (CS-11)

Solid Waste Collection Log and Segregation Compliance Report. ELEC4 (Python), Group 8.

## Run locally
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip list
python -m unittest discover -s tests -v
python -m pipeline.run
flask --app app run --debug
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