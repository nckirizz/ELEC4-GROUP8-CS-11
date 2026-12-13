import unittest

from tests.contract import CATEGORY, Contract, EngineeredAdapter, SlopAdapter, run_contract


class TestEngineeredPassesEveryCheck(EngineeredAdapter, Contract, unittest.TestCase):
    """The real system runs the shared checks as ordinary unit tests."""


class TestSlopVersion(unittest.TestCase):
    """The unreviewed version must fail the validation, error and security checks."""

    @classmethod
    def setUpClass(cls):
        cls.results = run_contract(SlopAdapter)

    def test_it_only_gets_the_happy_path_right(self):
        passed = {name for name, (ok, _) in self.results.items() if ok}
        self.assertEqual(passed, {"test_valid_record_is_accepted"})

    def test_every_check_has_a_category(self):
        self.assertEqual(set(self.results), set(CATEGORY))

    def test_the_real_system_is_not_affected_by_the_slop_folder(self):
        import app
        routes = {rule.rule for rule in app.app.url_map.iter_rules()}
        self.assertNotIn("/add", routes)


if __name__ == "__main__":
    unittest.main()
