"""Stage 5: Process. Turns cleaned collection rows into one summary per purok, and rolls the
puroks up into one summary per barangay (the municipal ENRO view).

Diversion rate = (biodegradable + recyclable kg) / total kg * 100.
A purok or barangay is "compliant" when its rate reaches TARGET_DIVERSION_PERCENT.
The target is OUR project assumption: the group can change it in one place.
"""
from pipeline.base import PipelineStage

DIVERSION_TYPES = {"biodegradable", "recyclable"}
TARGET_DIVERSION_PERCENT = 50


class ProcessStage(PipelineStage):
    name = "process"

    def __init__(self, target=TARGET_DIVERSION_PERCENT):
        self.target = target

    def _summary(self, by_type):
        total = sum(by_type.values())
        diverted = sum(kg for kind, kg in by_type.items() if kind in DIVERSION_TYPES)
        rate = round(100 * diverted / total, 1) if total else 0.0
        return {"total_kg": round(total, 2),
                "by_type": {kind: round(kg, 2) for kind, kg in sorted(by_type.items())},
                "diversion_rate": rate,
                "status": "compliant" if rate >= self.target else "needs improvement"}

    def process(self, records):
        """One summary per (barangay, purok), sorted by barangay then purok."""
        totals = {}   # {(barangay, purok): {waste_type: kg}}
        for row in records:
            by_type = totals.setdefault((row["barangay"], row["purok"]), {})
            by_type[row["waste_type"]] = by_type.get(row["waste_type"], 0.0) + row["weight_kg"]
        summaries = []
        for (barangay, purok) in sorted(totals):
            summaries.append({"barangay": barangay, "purok": purok, **self._summary(totals[(barangay, purok)])})
        return summaries, []

    def rollup(self, purok_summaries):
        """Combine purok summaries into one summary per barangay."""
        totals = {}   # {barangay: {waste_type: kg}}
        puroks = {}
        for item in purok_summaries:
            by_type = totals.setdefault(item["barangay"], {})
            for kind, kg in item["by_type"].items():
                by_type[kind] = by_type.get(kind, 0.0) + kg
            puroks[item["barangay"]] = puroks.get(item["barangay"], 0) + 1
        return [{"barangay": name, "puroks": puroks[name], **self._summary(totals[name])}
                for name in sorted(totals)]
