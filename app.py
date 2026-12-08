"""Flask app: login, the dashboard page and the REST API (see api.py)."""
import os

from flask import Flask, redirect, render_template, session

from api import api
from database import init_db
from seed import seed_if_empty


def create_app(db_path=None, seed=None):
    app = Flask(__name__)
    app.config["DATABASE_PATH"] = db_path or os.getenv("DATABASE_PATH", "waste.db")
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    init_db(app.config["DATABASE_PATH"])
    if seed is None:
        seed = os.getenv("SEED_DEMO_DATA", "1") == "1"
    if seed:
        seed_if_empty(app.config["DATABASE_PATH"])
    app.register_blueprint(api)

    @app.get("/")
    def index():
        if "user_id" not in session:
            return redirect("/login")
        return render_template("index.html")

    @app.get("/report")
    def report_page():
        if "user_id" not in session:
            return redirect("/login")
        return render_template("report.html")

    @app.get("/login")
    def login_page():
        if "user_id" in session:
            return redirect("/")
        return render_template("login.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
