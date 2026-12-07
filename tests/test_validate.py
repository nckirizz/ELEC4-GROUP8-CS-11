import unittest

from pipeline.validate import ValidateStage


def row(**over):
    base = {"_row": 2, "date": "2026-11-02", "purok": "Purok 1",
            "waste_type": "biodegradable", "weight_kg": "10", "collector": "A"}
    base.update(over)
    return base


class TestValidateStage(unittest.TestCase):
    def setUp(self):
        self.stage = ValidateStage()

    def test_valid_row_is_kept(self):
        kept, rejected = self.stage.process([row()])
        self.assertEqual((len(kept), len(rejected)), (1, 0))

    def test_negative_weight_is_rejected_with_reason(self):
        kept, rejected = self.stage.process([row(weight_kg="-5")])
        self.assertEqual(kept, [])
        self.assertIn("weight_kg", rejected[0]["reason"])

    def test_weight_boundaries(self):
        self.assertEqual(len(self.stage.process([row(weight_kg="5000")])[0]), 1)
        self.assertEqual(len(self.stage.process([row(weight_kg="0")])[0]), 0)
        self.assertEqual(len(self.stage.process([row(weight_kg="5000.01")])[0]), 0)

    def test_unknown_waste_type_and_bad_date_rejected(self):
        _, rejected = self.stage.process([row(waste_type="plastic"), row(date="2026-13-45")])
        self.assertEqual(len(rejected), 2)


if __name__ == "__main__":
    unittest.main()
