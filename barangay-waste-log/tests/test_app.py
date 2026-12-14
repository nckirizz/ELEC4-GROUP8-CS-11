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

    def test_dashboard_has_browser_fallback_for_weather(self):
        db = os.path.join(tempfile.mkdtemp(), "w.db")
        from auth import add_user
        app = create_app(db, seed=False)
        add_user(db, "enro", "Enro", "enro", "pw-enro")
        c = app.test_client()
        c.post("/api/login", json={"username": "enro", "password": "pw-enro"})
        self.assertIn(b"/static/weather.js", c.get("/").data)
        with c.get("/static/weather.js") as res:           # close the static file after reading it
            script = res.data
        self.assertIn(b"weatherFromBrowser", script)
        self.assertIn(b"api.open-meteo.com", script)

    def test_architecture_page_is_public_and_has_legend(self):
        res = self.client.get("/architecture")
        self.assertEqual(res.status_code, 200)
        for word in (b"LIVE", b"SIMULATED", b"PLANNED", b"INACTIVE", b"What is not built"):
            self.assertIn(word, res.data)


if __name__ == "__main__":
    unittest.main()

    def test_routes_page_needs_login(self):
        res = self.client.get("/routes")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/login"))

    def test_routes_page_renders_for_a_collector(self):
        db = os.path.join(tempfile.mkdtemp(), "r.db")
        from auth import add_user
        app = create_app(db, seed=False)
        add_user(db, "col", "Col", "collector", "pw-collector")
        c = app.test_client()
        c.post("/api/login", json={"username": "col", "password": "pw-collector"})
        res = c.get("/routes")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Collection routes and schedule", res.data)



class TestArchitecturePage(unittest.TestCase):
    def test_layers_are_in_the_required_order(self):
        html = create_app(os.path.join(tempfile.mkdtemp(), "a.db"), seed=False).test_client() \
            .get("/architecture").get_data(as_text=True)
        order = ["1. Users", "2. Hosting and delivery", "3. Frontend", "4. Backend", "5. Data", "6. External APIs"]
        positions = [html.index(name) for name in order]
        self.assertEqual(positions, sorted(positions))
        for word in ("LIVE", "INACTIVE", "SIMULATED", "PLANNED", "Build and deploy pipeline",
                     "Processing pipeline", "Two runtime flows", "What is not built"):
            self.assertIn(word, html)

    def test_saved_copy_exists_and_stands_alone(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parent.parent / "docs" / "architecture.html").read_text(encoding="utf-8")
        self.assertIn("2. Hosting and delivery", text)
        self.assertNotIn('href="/static/app.css"', text)
