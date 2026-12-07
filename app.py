"""Flask app: the dashboard page plus the REST API (see api.py)."""
import os

from flask import Flask, render_template

from api import api
from database import init_db


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DATABASE_PATH"] = db_path or os.getenv("DATABASE_PATH", "waste.db")
    init_db(app.config["DATABASE_PATH"])
    app.register_blueprint(api)

    @app.get("/")
    def index():
        return render_template("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
