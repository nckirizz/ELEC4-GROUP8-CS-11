"""Run the pipeline from the command line:
    python -m pipeline.run [csv_path] [db_path]
Give a db_path to save the cleaned rows and the run log to SQLite.
"""
import sys

from database import init_db
from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.store import StoreStage, save_run_log
from pipeline.validate import ValidateStage

DEFAULT_CSV = "data/raw/collections_sample.csv"


def run_pipeline(path=DEFAULT_CSV, db_path=None):
    """Run stages in order; return (final_records, [StageResult, ...])."""
    stages = [AcquireStage(path), ValidateStage(), CleanStage()]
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
        save_run_log(results, db_path)
    return records, results


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV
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
            print(f"{s['purok']:<10} {s['total_kg']:>8} kg  diversion {s['diversion_rate']:>5}%  {s['status']}")


if __name__ == "__main__":
    main()
