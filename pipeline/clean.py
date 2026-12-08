"""Stage 3: Clean. Trim, normalize, and drop duplicates using a set."""
from pipeline.base import PipelineStage
from pipeline.validate import parse_date


class CleanStage(PipelineStage):
    name = "clean"

    def process(self, records):
        kept, rejected = [], []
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
            kept.append(clean)
        return kept, rejected
