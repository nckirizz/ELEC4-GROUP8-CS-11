import unittest

from pipeline.clean import CleanStage


def row(**over):
    base = {"_row": 2, "date": "11/03/2026", "barangay": " maniboc ", "purok": "Purok 1",
            "waste_type": "Special", "weight_kg": "12", "collector": "A"}
    base.update(over)
    return base


class TestCleanStage(unittest.TestCase):
    def test_normalizes_fields(self):
        kept, _ = CleanStage().process([row()])
        self.assertEqual(kept[0]["barangay"], "Maniboc")
        self.assertEqual(kept[0]["waste_type"], "special")
        self.assertEqual(kept[0]["date"], "2026-11-03")
        self.assertEqual(kept[0]["weight_kg"], 12.0)

    def test_duplicate_is_rejected(self):
        kept, rejected = CleanStage().process([row(), row(_row=3)])
        self.assertEqual((len(kept), len(rejected)), (1, 1))
        self.assertEqual(rejected[0]["reason"], "duplicate record")

    def test_empty_input(self):
        self.assertEqual(CleanStage().process([]), ([], []))


if __name__ == "__main__":
    unittest.main()
