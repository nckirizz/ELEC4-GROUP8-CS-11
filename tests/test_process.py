import unittest

from pipeline.process import ProcessStage


def row(barangay="Poblacion", kind="biodegradable", kg=10.0, purok="Purok 1"):
    return {"barangay": barangay, "purok": purok, "waste_type": kind, "weight_kg": kg}


class TestProcessStage(unittest.TestCase):
    def test_diversion_rate_and_totals(self):
        rows = [row(kind="biodegradable", kg=30), row(kind="recyclable", kg=20),
                row(kind="residual", kg=50)]
        out, _ = ProcessStage().process(rows)
        self.assertEqual(out[0]["total_kg"], 100.0)
        self.assertEqual(out[0]["diversion_rate"], 50.0)

    def test_target_boundary_is_compliant(self):
        rows = [row(kind="recyclable", kg=50), row(kind="residual", kg=50)]
        out, _ = ProcessStage(target=50).process(rows)
        self.assertEqual(out[0]["status"], "compliant")

    def test_just_below_target_needs_improvement(self):
        rows = [row(kind="recyclable", kg=49), row(kind="residual", kg=51)]
        out, _ = ProcessStage(target=50).process(rows)
        self.assertEqual(out[0]["status"], "needs improvement")

    def test_one_summary_per_barangay_sorted(self):
        rows = [row("Pangapisan North"), row("Poblacion"), row("Pangapisan North")]
        out, _ = ProcessStage().process(rows)
        self.assertEqual([s["barangay"] for s in out], ["Pangapisan North", "Poblacion"])

    def test_one_summary_per_purok_and_rollup_per_barangay(self):
        rows = [row("Poblacion", "recyclable", 60, "Purok 1"), row("Poblacion", "residual", 40, "Purok 1"),
                row("Poblacion", "recyclable", 10, "Purok 2"), row("Poblacion", "residual", 90, "Purok 2"),
                row("Maniboc", "biodegradable", 80, "Purok 1"), row("Maniboc", "residual", 20, "Purok 1")]
        stage = ProcessStage(target=50)
        puroks, _ = stage.process(rows)
        self.assertEqual([(p["barangay"], p["purok"], p["diversion_rate"]) for p in puroks],
                         [("Maniboc", "Purok 1", 80.0), ("Poblacion", "Purok 1", 60.0),
                          ("Poblacion", "Purok 2", 10.0)])
        barangays = stage.rollup(puroks)
        self.assertEqual([(b["barangay"], b["puroks"], b["total_kg"], b["diversion_rate"], b["status"])
                          for b in barangays],
                         [("Maniboc", 1, 100.0, 80.0, "compliant"),
                          ("Poblacion", 2, 200.0, 35.0, "needs improvement")])

    def test_empty_input(self):
        self.assertEqual(ProcessStage().process([]), ([], []))


if __name__ == "__main__":
    unittest.main()


class TestHelpers(unittest.TestCase):
    def test_tree_total_adds_up_every_level_recursively(self):
        from pipeline.process import build_tree, tree_total
        summaries = [{"barangay": "A", "purok": "Purok 1", "total_kg": 10.5},
                     {"barangay": "A", "purok": "Purok 2", "total_kg": 4.25},
                     {"barangay": "B", "purok": "Purok 1", "total_kg": 5}]
        tree = build_tree(summaries)
        self.assertEqual(tree_total(tree), 19.75)
        self.assertEqual(tree_total(tree["children"][0]), 14.75)
        self.assertEqual(tree_total({"name": "leaf", "kg": 3}), 3)

    def test_truck_load_returns_a_tuple(self):
        from pipeline.process import truck_load
        self.assertEqual(truck_load(2500), (2, 500, 3))
        self.assertEqual(truck_load(2000), (2, 0, 2))
        self.assertEqual(truck_load(0), (0, 0, 0))

    def test_rate_spread(self):
        from pipeline.process import rate_spread
        self.assertEqual(rate_spread([]), 0.0)
        self.assertEqual(rate_spread([50, 50, 50]), 0.0)
        self.assertEqual(rate_spread([40, 60]), 10.0)
