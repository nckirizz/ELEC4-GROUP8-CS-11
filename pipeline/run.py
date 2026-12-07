"""Run the pipeline from the command line: python -m pipeline.run [csv_path]"""
import sys

from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.validate import ValidateStage

DEFAULT_CSV = "data/raw/collections_sample.csv"


def run_pipeline(path=DEFAULT_CSV):
    """Run stages in order; return (final_records, [StageResult, ...])."""
    stages = [AcquireStage(path), ValidateStage(), CleanStage()]
    records, results = [], []
    for stage in stages:
        records, result = stage.run(records)
        results.append(result)
        if result.status == "failed":
            break
    return records, results


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV
    _, results = run_pipeline(path)
    for r in results:
        print(f"[{r.stage:<8}] {r.status:<6} in={r.records_in:<3} out={r.records_out:<3} "
              f"rejected={len(r.rejected)} {r.seconds * 1000:.1f} ms {r.error}")
        for bad in r.rejected:
            print(f"    row {bad['row']}: {bad['reason']}")


if __name__ == "__main__":
    main()
