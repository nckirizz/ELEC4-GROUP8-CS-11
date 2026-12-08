import os
import tempfile
import unittest

from app import create_app


class TestApp(unittest.TestCase):
    def setUp(self):
        self.client = create_app(os.path.join(tempfile.mkdtemp(), "t.db"), seed=False).test_client()

    def test_health_is_public(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})

    def test_home_redirects_to_login_when_logged_out(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/login"))

    def test_login_page_loads(self):
        res = self.client.get("/login")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Log in", res.data)

    def test_compare_page_is_public_and_shows_results(self):
        res = self.client.get("/compare")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"AI slop vs. engineered", res.data)
        self.assertIn(b"slop-desktop.png", res.data)


if __name__ == "__main__":
    unittest.main()
