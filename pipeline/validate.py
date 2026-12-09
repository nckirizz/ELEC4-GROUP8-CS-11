"""Stage 2: Validate. Several Rule classes share one interface (polymorphism)."""
from datetime import date, datetime, timedelta, timezone

from pipeline.base import PipelineStage
from pipeline.exceptions import ValidationError

WASTE_TYPES = {"biodegradable", "recyclable", "residual", "special"}
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y")
MAX_WEIGHT_KG = 5000


def parse_date(text):
    """Try each accepted format; raise ValueError if none match."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognized date: {text!r}")


class Rule:
    field = ""

    def check(self, row):
        """Raise ValidationError if the row breaks this rule."""
        raise NotImplementedError


class RequiredRule(Rule):
    REQUIRED = ("date", "barangay", "purok", "waste_type", "weight_kg")

    def check(self, row):
        for name in self.REQUIRED:
            if not (row.get(name) or "").strip():
                raise ValidationError(name, "missing value", row.get("_row"))


class WasteTypeRule(Rule):
    def check(self, row):
        if row["waste_type"].strip().lower() not in WASTE_TYPES:
            raise ValidationError("waste_type", "unknown waste type", row.get("_row"))


class WeightRule(Rule):
    def check(self, row):
        try:
            weight = float(row["weight_kg"])
        except ValueError:
            raise ValidationError("weight_kg", "not a number", row.get("_row")) from None
        if not 0 < weight <= MAX_WEIGHT_KG:
            raise ValidationError("weight_kg",
                                  f"must be above 0 and at most {MAX_WEIGHT_KG}",
                                  row.get("_row"))


# Lingayen time (UTC+8). The server on Render runs on UTC, eight hours behind, so "today" must be
# worked out in Philippine time or a 6 AM collection would look like it is in the future.
MANILA = timezone(timedelta(hours=8))


def today_in_lingayen():
    return datetime.now(MANILA).date()


class DateRule(Rule):
    def __init__(self, today=None):
        self._today = today          # tests can pass a fixed "today"

    def check(self, row):
        try:
            when = parse_date(row["date"])
        except ValueError:
            raise ValidationError("date", "invalid date", row.get("_row")) from None
        if when > (self._today or today_in_lingayen()):
            raise ValidationError("date", "date is in the future", row.get("_row"))


class ValidateStage(PipelineStage):
    name = "validate"

    def __init__(self, rules=None):
        self.rules = rules or [RequiredRule(), WasteTypeRule(), WeightRule(), DateRule()]

    def process(self, records):
        kept, rejected = [], []
        for row in records:
            position = 0
            while position < len(self.rules):       # try the rules in order
                try:
                    self.rules[position].check(row)
                except ValidationError as err:
                    rejected.append({"row": err.row_no, "reason": f"{err.field}: {err.reason}"})
                    break           # first broken rule rejects the row
                position += 1
            else:
                kept.append(row)    # the loop ended without a break: no rule broke
        return kept, rejected
