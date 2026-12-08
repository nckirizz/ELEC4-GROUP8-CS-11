"""Stage 3: Clean. Trim, normalize, and drop duplicates using a set."""
from models.collection import CollectionRecord
from pipeline.base import PipelineStage
from pipeline.validate import parse_date


class CleanStage(PipelineStage):
    name = "clean"

    def __init__(self):
        self.tidied = 0          # how many rows needed fixing (spaces, capitals, date format)

    def process(self, records):
        kept, rejected = [], []
        self.tidied = 0
        seen = set()    # (date, barangay, purok, waste_type, collector) already kept
        for row in records:
            clean = {key: (value.strip() if isinstance(value, str) else value)
                     for key, value in row.items()}
            clean["barangay"] = clean["barangay"].title()
            clean["purok"] = " ".join(clean["purok"].split()).title()
            clean["waste_type"] = clean["waste_type"].lower()
            clean["weight_kg"] = round(float(clean["weight_kg"]), 2)
            clean["date"] = parse_date(clean["date"]).isoformat()
            key = (clean["date"], clean["barangay"], clean["purok"], clean["waste_type"],
                   clean.get("collector", ""))
            if key in seen:
                rejected.append({"row": clean.get("_row"), "reason": "duplicate record"})
                continue
            seen.add(key)
            # Wrap the row in the domain object: it notes what was tidied and detects later changes.
            record = CollectionRecord(clean["date"], clean["barangay"], clean["purok"],
                                      clean["waste_type"], clean["weight_kg"], clean.get("collector", ""))
            if any(clean[name] != row[name] for name in ("barangay", "purok", "waste_type", "date")):
                record.add_note("tidied")
                self.tidied += 1
            if not record.is_unchanged():
                raise AssertionError("record changed while it was being cleaned")
            kept.append(clean)
        return kept, rejected
