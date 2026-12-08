import unittest

from pipeline.acquire import AcquireStage
from pipeline.exceptions import DataSourceError
from pipeline.run import run_pipeline


class TestPipeline(unittest.TestCase):
    def test_full_run_on_sample_csv(self):
        records, results = run_pipeline("data/raw/collections_sample.csv")
        self.assertEqual([r.stage for r in results], ["acquire", "validate", "clean", "process"])
        self.assertEqual(results[0].records_out, 10)
        self.assertEqual(len(results[1].rejected), 5)
        self.assertEqual(len(results[2].rejected), 1)   # the duplicate row
        self.assertEqual(len(records), 3)   # 3 barangay summaries

    def test_missing_file_raises(self):
        with self.assertRaises(DataSourceError):
            AcquireStage("nope.csv").process([])

    def test_missing_file_marks_stage_failed(self):
        _, results = run_pipeline("nope.csv")
        self.assertEqual(results[0].status, "failed")


if __name__ == "__main__":
    unittest.main()


class TestDecemberSample(unittest.TestCase):
    def test_sample_file_has_20_plus_rows_and_the_pipeline_rejects_the_bad_ones(self):
        from pipeline.run import run_pipeline
        _, results = run_pipeline("data/raw/collections_december.csv")
        by_stage = {r.stage: r for r in results}
        self.assertGreaterEqual(by_stage["acquire"].records_out, 20)
        self.assertEqual(len(by_stage["validate"].rejected), 4)    # unknown type, negative, zero, future
        self.assertEqual(len(by_stage["clean"].rejected), 1)       # the duplicate
