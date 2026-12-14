"""Flask app: login, the dashboard page and the REST API (see api.py)."""
import json
import os
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, session

try:                                  # read settings from a local .env file when python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:                   # on Render the settings come from real environment variables
    pass

from api import api
from database import init_db
from seed import seed_if_empty


APP_NAME = "EcoTrack"                      # shown in the title bar, the navbar and the login page
APP_TAGLINE = "Solid Waste Collection Log and Segregation Compliance Report"


def create_app(db_path=None, seed=None):
    app = Flask(__name__)
    app.config["DATABASE_PATH"] = db_path or os.getenv("DATABASE_PATH", "waste.db")
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024        # uploads: 1 MB at most
    init_db(app.config["DATABASE_PATH"])
    if seed is None:
        seed = os.getenv("SEED_DEMO_DATA", "1") == "1"
    if seed:
        seed_if_empty(app.config["DATABASE_PATH"])
    app.register_blueprint(api)

    @app.context_processor
    def names():
        return {"app_name": APP_NAME, "app_tagline": APP_TAGLINE}

    @app.get("/")
    def index():
        if "user_id" not in session:
            return redirect("/login")
        return render_template("index.html")

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify({"error": "file too large (maximum 1 MB)"}), 413

    @app.get("/pipeline")
    def pipeline_page():
        return _page("pipeline.html", ("officer", "enro"))

    @app.get("/architecture")
    def architecture_page():
        return render_template("architecture.html")

    @app.get("/compare")
    def compare_page():
        results_file = Path(__file__).with_name("static") / "compare" / "results.json"
        try:
            results = json.loads(results_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            results = None                       # page explains that results are missing
        return render_template("compare.html", results=results)

    @app.get("/report")
    def report_page():
        return _page("report.html", ("officer", "enro"))

    @app.get("/routes")
    def routes_page():
        if "user_id" not in session:
            return redirect("/login")
        return render_template("routes.html")

    def _page(template, roles=None):
        if "user_id" not in session:
            return redirect("/login")
        if roles and session.get("role") not in roles:
            return redirect("/")
        return render_template(template)

    @app.get("/collections")
    def collections_page():
        return _page("collections.html")

    @app.get("/violations")
    def violations_page():
        return _page("violations.html")

    @app.get("/barangays")
    def barangays_page():
        return _page("barangays.html", ("officer",))

    @app.get("/contacts")
    def contacts_page():
        return _page("contacts.html")

    @app.get("/sms")
    def sms_page():
        return _page("sms.html", ("officer", "enro"))

    @app.get("/tests")
    def tests_page():
        return _page("tests.html", ("officer", "enro"))

    @app.get("/users")
    def users_page():
        if "user_id" not in session:
            return redirect("/login")
        if session.get("role") != "officer":
            return redirect("/")
        return render_template("users.html")

    @app.get("/login")
    def login_page():
        if "user_id" in session:
            return redirect("/")
        return render_template("login.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
