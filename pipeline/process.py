"""Stage 5: Process. Turns cleaned collection rows into one summary per purok, and rolls the
puroks up into one summary per barangay (the municipal ENRO view).

Diversion rate = (biodegradable + recyclable kg) / total kg * 100.
A purok or barangay is "compliant" when its rate reaches TARGET_DIVERSION_PERCENT.
The target is OUR project assumption: the group can change it in one place.
"""
import math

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


# ---- helpers used by the monthly report ------------------------------------------------------

TRUCK_CAPACITY_KG = 1000          # one collection truck carries about 1,000 kg (a sample figure)


def build_tree(purok_summaries, name="Lingayen"):
    """Nest the summaries: municipality -> barangays -> puroks (a tree of dictionaries)."""
    barangays = {}
    for item in purok_summaries:
        barangays.setdefault(item["barangay"], []).append({"name": item["purok"], "kg": item["total_kg"]})
    return {"name": name,
            "children": [{"name": b, "children": barangays[b]} for b in sorted(barangays)]}


def tree_total(node):
    """Total kg of a tree node. Recursion fits because the tree has uneven depth: a purok is a
    leaf with its own kg, every other node is the sum of its children, however deep it goes."""
    if "children" not in node:
        return node["kg"]
    return round(sum(tree_total(child) for child in node["children"]), 2)


def truck_load(total_kg, capacity=TRUCK_CAPACITY_KG):
    """Return (full_trucks, leftover_kg, trucks_needed) as a tuple, using // and %."""
    full_trucks = int(total_kg // capacity)
    leftover = round(total_kg % capacity, 2)
    return full_trucks, leftover, full_trucks + (1 if leftover else 0)


def rate_spread(rates):
    """Standard deviation of the diversion rates: how uneven the puroks are (uses ** and the mean)."""
    if not rates:
        return 0.0
    mean = sum(rates) / len(rates)
    variance = sum((rate - mean) ** 2 for rate in rates) / len(rates)
    return round(math.sqrt(variance), 1)
