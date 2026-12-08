"""Base class for pipeline stages (inheritance + polymorphism).

Every stage subclasses PipelineStage and overrides process().
run() is shared: it times the stage and builds the log entry.
"""
import time
from dataclasses import dataclass, field

from pipeline.exceptions import WasteLogError


@dataclass
class StageResult:
    stage: str
    status: str            # "done" or "failed"
    records_in: int
    records_out: int
    rejected: list = field(default_factory=list)   # [{"row": n, "reason": "..."}]
    seconds: float = 0.0
    error: str = ""


class PipelineStage:
    name = "stage"

    def process(self, records):
        """Return (kept_records, rejected_rows). Subclasses must override."""
        raise NotImplementedError("Subclasses must implement process()")

    def run(self, records):
        start = time.perf_counter()
        records_in = len(records)
        result = None
        try:
            kept, rejected = self.process(records)
        except WasteLogError as exc:
            kept = []
            result = StageResult(self.name, "failed", records_in, 0, error=str(exc))
        else:                                   # only when process() raised nothing
            result = StageResult(self.name, "done", records_in, len(kept), rejected)
        finally:                                # always: measure the time, pass or fail
            if result is not None:              # (an unexpected error skips this and is not hidden)
                result.seconds = time.perf_counter() - start
        return kept, result
