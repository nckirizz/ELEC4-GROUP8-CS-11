import os
import tempfile
import unittest

from app import create_app


class TestApp(unittest.TestCase):
    def setUp(self):
        self.client = create_app(os.path.join(tempfile.mkdtemp(), "t.db")).test_client()

    def test_health_endpoint(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})

    def test_home_page_loads(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Compliance by purok", res.data)


if __name__ == "__main__":
    unittest.main()
