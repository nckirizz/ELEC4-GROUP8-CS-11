import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

from scripts import seed as seed_script


class TestSeedScript(unittest.TestCase):
    def run_script(self, db, *args):
        out = StringIO()
        with mock.patch.dict(os.environ, {"DATABASE_PATH": db}), redirect_stdout(out):
            seed_script.main(list(args))
        return out.getvalue()

    def test_seeds_an_empty_database_once(self):
        db = os.path.join(tempfile.mkdtemp(), "s.db")
        first = self.run_script(db)
        self.assertIn("Seeded", first)
        self.assertIn("users=60", first)
        self.assertIn("Already had data", self.run_script(db))

    def test_reset_starts_again(self):
        db = os.path.join(tempfile.mkdtemp(), "s.db")
        self.run_script(db)
        self.assertIn("Seeded", self.run_script(db, "--reset"))


if __name__ == "__main__":
    unittest.main()
