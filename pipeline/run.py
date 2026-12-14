"""Run the pipeline from the command line:
    python -m pipeline.run [csv_path] [db_path]
Give a db_path to save the cleaned rows and the run log to SQLite.
"""
import json
import sys
from pathlib import Path

from database import init_db
from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.store import StoreStage, save_run_log
from pipeline.validate import ValidateStage

DEFAULT_CSV = "data/raw/collections_sample.csv"
REPORT_PATH = "data/processed/last_run.json"


def run_pipeline(path=DEFAULT_CSV, db_path=None, stream=None, source=None, run_id=None, rows=None):
    """Run stages in order; return (final_records, [StageResult, ...]).

    Give `stream` (an open text stream) instead of `path` for uploads, or `rows` (already
    read from an Excel/CSV import) to start from those.
    With a db_path the cleaned rows are stored and the run is logged."""
    if rows is not None:
        acquire = AcquireStage(rows=rows)
    elif stream is not None:
        acquire = AcquireStage(stream=stream)
    else:
        acquire = AcquireStage(path)
    stages = [acquire, ValidateStage(), CleanStage()]
    if db_path:
        init_db(db_path)
        stages.append(StoreStage(db_path))
    stages.append(ProcessStage())

    records, results = [], []
    for stage in stages:
        records, result = stage.run(records)
        results.append(result)
        if result.status == "failed":
            break
    if db_path:
        label = source or (Path(path).name if stream is None and rows is None else "upload")
        save_run_log(results, db_path, source=label, run_id=run_id)
    return records, results


def write_report(records, results, path=REPORT_PATH):
    """Save the last run (stage counts, rejected rows and the summaries) as JSON: file output."""
    report = {"stages": [{"stage": r.stage, "status": r.status, "records_in": r.records_in,
                          "records_out": r.records_out, "rejected": r.rejected,
                          "seconds": round(r.seconds, 4), "error": r.error} for r in results],
              "summaries": [s for s in records if "diversion_rate" in s]}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return path


def main():
    if len(sys.argv) > 1:
        path = sys.argv[1]
    elif sys.stdin.isatty():                 # run by hand: ask which file to use
        typed = input(f"CSV file to run [{DEFAULT_CSV}]: ").strip()
        path = typed or DEFAULT_CSV
    else:
        path = DEFAULT_CSV
    db_path = sys.argv[2] if len(sys.argv) > 2 else None
    records, results = run_pipeline(path, db_path)
    for r in results:
        print(f"[{r.stage:<8}] {r.status:<6} in={r.records_in:<3} out={r.records_out:<3} "
              f"rejected={len(r.rejected)} {r.seconds * 1000:.1f} ms {r.error}")
        for bad in r.rejected:
            print(f"    row {bad['row']}: {bad['reason']}")
    print()
    for s in records:
        if "diversion_rate" in s:
            print(f"{s['barangay'] + ' ' + s['purok']:<24} {s['total_kg']:>8} kg  diversion {s['diversion_rate']:>5}%  {s['status']}")
    print("\nReport saved to", write_report(records, results))


if __name__ == "__main__":
    main()
