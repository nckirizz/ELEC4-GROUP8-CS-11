"""Stage 1: Acquire. Reads collection rows from a CSV file path or an open stream."""
import csv

from pipeline.base import PipelineStage
from pipeline.exceptions import DataSourceError

REQUIRED_COLUMNS = {"date", "barangay", "purok", "waste_type", "weight_kg"}
MAX_ROWS = 2000


class AcquireStage(PipelineStage):
    name = "acquire"

    def __init__(self, path=None, stream=None, max_rows=MAX_ROWS, rows=None):
        self.path = path
        self.stream = stream          # an open text stream (used by uploads)
        self.rows = rows              # rows already read from an Excel/CSV import
        self.max_rows = max_rows

    def _read(self, handle):
        try:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise DataSourceError("the file is empty")
            reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames]
            missing = sorted(REQUIRED_COLUMNS - set(reader.fieldnames))
            if missing:
                raise DataSourceError("missing column(s): " + ", ".join(missing))

            rows = []
            for line_no, row in enumerate(reader, start=2):   # header is line 1
                if len(rows) >= self.max_rows:
                    raise DataSourceError(f"too many rows (maximum {self.max_rows})")
                row.pop(None, None)                            # ignore extra cells
                clean = {key: (value or "") for key, value in row.items()}
                clean["_row"] = line_no
                rows.append(clean)
            return rows
        except csv.Error as exc:
            raise DataSourceError(f"not a readable CSV file: {exc}") from exc

    def process(self, records):
        if self.rows is not None:
            if not self.rows:
                raise DataSourceError("the file is empty")
            if len(self.rows) > self.max_rows:
                raise DataSourceError(f"too many rows (maximum {self.max_rows})")
            missing = sorted(REQUIRED_COLUMNS - set(self.rows[0]))
            if missing:
                raise DataSourceError("missing column(s): " + ", ".join(missing))
            return [dict(row) for row in self.rows], []
        if self.stream is not None:
            return self._read(self.stream), []
        try:
            handle = open(self.path, newline="", encoding="utf-8-sig")
        except OSError as exc:
            raise DataSourceError(f"Cannot open {self.path}: {exc}") from exc
        with handle:
            return self._read(handle), []
