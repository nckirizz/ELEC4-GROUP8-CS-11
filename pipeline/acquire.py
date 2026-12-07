"""Stage 1: Acquire. Reads collection rows from a CSV file."""
import csv

from pipeline.base import PipelineStage
from pipeline.exceptions import DataSourceError


class AcquireStage(PipelineStage):
    name = "acquire"

    def __init__(self, path):
        self.path = path

    def process(self, records):
        rows = []
        try:
            handle = open(self.path, newline="", encoding="utf-8")
        except OSError as exc:
            raise DataSourceError(f"Cannot open {self.path}: {exc}") from exc
        else:
            with handle:
                for line_no, row in enumerate(csv.DictReader(handle), start=2):
                    row["_row"] = line_no   # CSV line number (header is line 1)
                    rows.append(row)
        finally:
            pass  # nothing to release here; handle is closed by "with"
        return rows, []
