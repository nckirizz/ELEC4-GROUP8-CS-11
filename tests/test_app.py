import unittest

from app import create_app


class TestApp(unittest.TestCase):
    def test_health_endpoint(self):
        client = create_app().test_client()
        res = client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
