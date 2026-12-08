"""Stage 5: Process. Turns cleaned collection rows into one summary per barangay.

Diversion rate = (biodegradable + recyclable kg) / total kg * 100.
A barangay is "compliant" when its rate reaches TARGET_DIVERSION_PERCENT.
The target is OUR project assumption: the group can change it in one place.
"""
from pipeline.base import PipelineStage

DIVERSION_TYPES = {"biodegradable", "recyclable"}
TARGET_DIVERSION_PERCENT = 50


class ProcessStage(PipelineStage):
    name = "process"

    def __init__(self, target=TARGET_DIVERSION_PERCENT):
        self.target = target

    def process(self, records):
        totals = {}   # {barangay: {waste_type: kg}}
        for row in records:
            by_type = totals.setdefault(row["barangay"], {})
            by_type[row["waste_type"]] = by_type.get(row["waste_type"], 0.0) + row["weight_kg"]

        summaries = []
        for barangay in sorted(totals):
            by_type = totals[barangay]
            total = sum(by_type.values())
            diverted = sum(kg for kind, kg in by_type.items() if kind in DIVERSION_TYPES)
            rate = round(100 * diverted / total, 1) if total else 0.0
            summaries.append({
                "barangay": barangay,
                "total_kg": round(total, 2),
                "by_type": {kind: round(kg, 2) for kind, kg in sorted(by_type.items())},
                "diversion_rate": rate,
                "status": "compliant" if rate >= self.target else "needs improvement",
            })
        return summaries, []
