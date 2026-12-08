"""REST API under /api. Every error is JSON: {"error": "..."} with a status code."""
import io
import re
import sqlite3
import uuid
from contextlib import closing

from werkzeug.utils import secure_filename
from flask import Blueprint, current_app, jsonify, request, session

from auth import ROLES, hash_password, login_required, roles_required, verify_password
from database import get_connection
from pipeline.clean import CleanStage
from pipeline import process as process_helpers
from pipeline.process import DIVERSION_TYPES, TARGET_DIVERSION_PERCENT, ProcessStage
from pipeline.store import StoreStage
from services import weather
from pipeline.run import run_pipeline
from pipeline.validate import ValidateStage, WASTE_TYPES, parse_date

api = Blueprint("api", __name__, url_prefix="/api")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
USERNAME_RE = re.compile(r"^[a-z0-9._]{3,30}$")


def _db():
    return get_connection(current_app.config["DATABASE_PATH"])


def _name(value):
    """Tidy a typed name: single spaces, Title Case (matches what the Clean stage does)."""
    return " ".join(str(value).split()).title()


def _purok_id(conn, barangay, purok):
    """Id of the purok under that barangay, or None when it does not exist."""
    row = conn.execute("SELECT p.id FROM puroks p JOIN barangays b ON b.id = p.barangay_id "
                       "WHERE b.name = ? AND p.name = ?", (barangay, purok)).fetchone()
    return row["id"] if row else None


def _error(message, status):
    return jsonify({"error": message}), status


def _json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


@api.get("/health")
def health():
    return jsonify({"status": "ok"}), 200


@api.post("/login")
def login():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        return _error("username and password are required", 400)
    with closing(_db()) as conn:
        user = conn.execute(
            "SELECT id, username, full_name, role, password_hash FROM users WHERE username = ?",
            (username,)).fetchone()
    if user is None or not verify_password(user["password_hash"], password):
        return _error("wrong username or password", 401)
    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["name"] = user["full_name"]
    return jsonify({"username": user["username"], "name": user["full_name"],
                    "role": user["role"]}), 200


@api.post("/logout")
def logout():
    session.clear()
    return jsonify({"status": "logged out"}), 200


@api.get("/me")
@login_required
def me():
    return jsonify({"id": session["user_id"], "name": session["name"], "role": session["role"]}), 200


@api.get("/barangays")
@login_required
def list_barangays():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT b.id, b.name, b.municipality, COUNT(p.id) AS puroks FROM barangays b "
            "LEFT JOIN puroks p ON p.barangay_id = b.id GROUP BY b.id ORDER BY b.name").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.get("/puroks")
@login_required
def list_puroks():
    sql = ("SELECT p.id, b.name AS barangay, p.name FROM puroks p "
           "JOIN barangays b ON b.id = p.barangay_id")
    params = []
    if request.args.get("barangay"):
        sql += " WHERE b.name = ?"
        params.append(request.args["barangay"])
    sql += " ORDER BY b.name, LENGTH(p.name), p.name"
    with closing(_db()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/puroks")
@roles_required("officer")
def add_purok():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    barangay = " ".join(str(data.get("barangay", "")).split()).title()
    name = " ".join(str(data.get("name", "")).split()).title()
    if not barangay or not 1 <= len(name) <= 40:
        return _error("barangay and a purok name of 1 to 40 characters are required", 400)
    with closing(_db()) as conn:
        found = conn.execute("SELECT id FROM barangays WHERE name = ?", (barangay,)).fetchone()
        if not found:
            return _error("unknown barangay", 400)
        try:
            cur = conn.execute("INSERT INTO puroks (barangay_id, name) VALUES (?, ?)", (found["id"], name))
        except sqlite3.IntegrityError:
            return _error("that purok already exists in this barangay", 409)
        conn.commit()
    return jsonify({"id": cur.lastrowid, "barangay": barangay, "name": name}), 201


@api.put("/puroks/<int:purok_id>")
@roles_required("officer")
def rename_purok(purok_id):
    """Rename a purok. Its collections, violations and routes keep pointing at it (they use the id)."""
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    name = _name(data.get("name", ""))
    if not 1 <= len(name) <= 40:
        return _error("a purok name of 1 to 40 characters is required", 400)
    with closing(_db()) as conn:
        row = conn.execute("SELECT p.id, p.barangay_id, b.name AS barangay FROM puroks p "
                           "JOIN barangays b ON b.id = p.barangay_id WHERE p.id = ?", (purok_id,)).fetchone()
        if not row:
            return _error("purok not found", 404)
        try:
            conn.execute("UPDATE puroks SET name = ? WHERE id = ?", (name, purok_id))
        except sqlite3.IntegrityError:
            return _error("that purok already exists in this barangay", 409)
        conn.commit()
    return jsonify({"id": purok_id, "barangay": row["barangay"], "name": name}), 200


@api.get("/collections")
@login_required
def list_collections():
    try:
        limit = int(request.args.get("limit", 100))
    except ValueError:
        return _error("limit must be a whole number", 400)
    if not 1 <= limit <= 500:
        return _error("limit must be between 1 and 500", 400)

    waste_type = request.args.get("waste_type")
    if waste_type is not None and waste_type not in WASTE_TYPES:
        return _error("unknown waste_type", 400)

    sql = ("SELECT c.id, c.collected_on, b.name AS barangay, p.name AS purok, c.waste_type, c.weight_kg "
           "FROM collections c JOIN puroks p ON p.id = c.purok_id "
           "JOIN barangays b ON b.id = p.barangay_id WHERE 1 = 1")
    params = []
    if request.args.get("barangay"):
        sql += " AND b.name = ?"
        params.append(request.args["barangay"])
    if request.args.get("purok"):
        sql += " AND p.name = ?"
        params.append(request.args["purok"])
    if waste_type:
        sql += " AND c.waste_type = ?"
        params.append(waste_type)
    sql += " ORDER BY c.collected_on DESC, c.id DESC LIMIT ?"
    params.append(limit)

    with closing(_db()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/collections")
@roles_required("collector", "officer")
def add_collection():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)

    row = {key: str(data.get(key, "")).strip()
           for key in ("date", "barangay", "purok", "waste_type", "weight_kg", "collector")}
    row["_row"] = None

    _, rejected = ValidateStage().process([row])
    if rejected:
        return _error(rejected[0]["reason"], 400)

    cleaned, _ = CleanStage().process([row])
    stored, rejected = StoreStage(current_app.config["DATABASE_PATH"]).process(cleaned)
    if rejected:
        if rejected[0]["reason"].startswith("unknown purok"):
            return _error("unknown barangay or purok", 400)
        return _error("a record for that date, purok and waste type already exists", 409)

    record = {k: v for k, v in stored[0].items() if k != "_row"}
    return jsonify(record), 201


@api.get("/violations")
@login_required
def list_violations():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT v.id, v.recorded_on, b.name AS barangay, p.name AS purok, v.violation_type, "
            "v.description, v.resolved "
            "FROM violations v JOIN puroks p ON p.id = v.purok_id "
            "JOIN barangays b ON b.id = p.barangay_id "
            "ORDER BY v.recorded_on DESC, v.id DESC LIMIT 200").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/violations")
@roles_required("collector", "officer")
def add_violation():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)

    barangay = _name(data.get("barangay", ""))
    purok = _name(data.get("purok", ""))
    kind = str(data.get("violation_type", "")).strip()
    description = str(data.get("description", "")).strip()
    recorded_on = str(data.get("recorded_on", "")).strip()

    if not barangay or not purok or not kind or not recorded_on:
        return _error("barangay, purok, violation_type and recorded_on are required", 400)
    if len(kind) > 60 or len(description) > 200:
        return _error("violation_type max 60 characters, description max 200", 400)
    try:
        recorded_on = parse_date(recorded_on).isoformat()
    except ValueError:
        return _error("recorded_on is not a valid date", 400)

    with closing(_db()) as conn:
        found = _purok_id(conn, barangay, purok)
        if found is None:
            return _error("unknown barangay or purok", 400)
        cur = conn.execute(
            "INSERT INTO violations (recorded_on, purok_id, violation_type, description) "
            "VALUES (?, ?, ?, ?)", (recorded_on, found, kind, description))
        conn.commit()
        new_id = cur.lastrowid
    return jsonify({"id": new_id, "recorded_on": recorded_on, "barangay": barangay, "purok": purok,
                    "violation_type": kind, "description": description}), 201


# ---- edit and delete: collections --------------------------------------------------------

def _collection_fields(data):
    """Run a request body through the Validate and Clean stages. Returns (row, error)."""
    row = {key: str(data.get(key, "")).strip()
           for key in ("date", "barangay", "purok", "waste_type", "weight_kg", "collector")}
    row["_row"] = None
    _, rejected = ValidateStage().process([row])
    if rejected:
        return None, rejected[0]["reason"]
    cleaned, _ = CleanStage().process([row])
    return cleaned[0], None


@api.put("/collections/<int:collection_id>")
@roles_required("officer")
def update_collection(collection_id):
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    row, error = _collection_fields(data)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        if not conn.execute("SELECT 1 FROM collections WHERE id = ?", (collection_id,)).fetchone():
            return _error("collection not found", 404)
        purok_id = _purok_id(conn, row["barangay"], row["purok"])
        if purok_id is None:
            return _error("unknown barangay or purok", 400)
        clash = conn.execute(
            "SELECT 1 FROM collections WHERE collected_on = ? AND purok_id = ? "
            "AND waste_type = ? AND id <> ?",
            (row["date"], purok_id, row["waste_type"], collection_id)).fetchone()
        if clash:
            return _error("a record for that date, purok and waste type already exists", 409)
        conn.execute("UPDATE collections SET collected_on = ?, purok_id = ?, waste_type = ?, "
                     "weight_kg = ? WHERE id = ?",
                     (row["date"], purok_id, row["waste_type"], row["weight_kg"], collection_id))
        conn.commit()
    return jsonify({"id": collection_id, "collected_on": row["date"], "barangay": row["barangay"], "purok": row["purok"],
                    "waste_type": row["waste_type"], "weight_kg": row["weight_kg"]}), 200


@api.delete("/collections/<int:collection_id>")
@roles_required("officer")
def delete_collection(collection_id):
    with closing(_db()) as conn:
        cur = conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
        conn.commit()
    if cur.rowcount == 0:
        return _error("collection not found", 404)
    return jsonify({"deleted": collection_id}), 200


# ---- edit and delete: violations ---------------------------------------------------------

def _violation_fields(data):
    """Validate a violation body. Returns (fields, error)."""
    barangay = _name(data.get("barangay", ""))
    purok = _name(data.get("purok", ""))
    kind = str(data.get("violation_type", "")).strip()
    description = str(data.get("description", "")).strip()
    recorded_on = str(data.get("recorded_on", "")).strip()
    if not barangay or not purok or not kind or not recorded_on:
        return None, "barangay, purok, violation_type and recorded_on are required"
    if len(kind) > 60 or len(description) > 200:
        return None, "violation_type max 60 characters, description max 200"
    try:
        recorded_on = parse_date(recorded_on).isoformat()
    except ValueError:
        return None, "recorded_on is not a valid date"
    resolved = data.get("resolved", 0)
    if resolved not in (0, 1, True, False):
        return None, "resolved must be true or false"
    return {"barangay": barangay, "purok": purok, "violation_type": kind, "description": description,
            "recorded_on": recorded_on, "resolved": int(bool(resolved))}, None


@api.put("/violations/<int:violation_id>")
@roles_required("officer")
def update_violation(violation_id):
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    fields, error = _violation_fields(data)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        if not conn.execute("SELECT 1 FROM violations WHERE id = ?", (violation_id,)).fetchone():
            return _error("violation not found", 404)
        purok_id = _purok_id(conn, fields["barangay"], fields["purok"])
        if purok_id is None:
            return _error("unknown barangay or purok", 400)
        conn.execute("UPDATE violations SET recorded_on = ?, purok_id = ?, violation_type = ?, "
                     "description = ?, resolved = ? WHERE id = ?",
                     (fields["recorded_on"], purok_id, fields["violation_type"],
                      fields["description"], fields["resolved"], violation_id))
        conn.commit()
    return jsonify({"id": violation_id, **fields}), 200


@api.delete("/violations/<int:violation_id>")
@roles_required("officer")
def delete_violation(violation_id):
    with closing(_db()) as conn:
        cur = conn.execute("DELETE FROM violations WHERE id = ?", (violation_id,))
        conn.commit()
    if cur.rowcount == 0:
        return _error("violation not found", 404)
    return jsonify({"deleted": violation_id}), 200


# ---- user accounts (officer only) --------------------------------------------------------

def _user_fields(data, creating):
    """Validate a user body. Returns (fields, error). The password is optional when editing."""
    username = str(data.get("username", "")).strip().lower()
    full_name = " ".join(str(data.get("full_name", "")).split())
    role = str(data.get("role", "")).strip()
    password = data.get("password")
    if creating and not USERNAME_RE.match(username):
        return None, "username must be 3 to 30 characters: lowercase letters, numbers, dot or underscore"
    if not 2 <= len(full_name) <= 60:
        return None, "full_name must be 2 to 60 characters"
    if role not in ROLES:
        return None, "role must be one of: " + ", ".join(ROLES)
    if creating or password:
        if not isinstance(password, str) or not 8 <= len(password) <= 72:
            return None, "password must be 8 to 72 characters"
    return {"username": username, "full_name": full_name, "role": role, "password": password}, None


def _officer_count(conn, excluding=None):
    sql, params = "SELECT COUNT(*) FROM users WHERE role = 'officer'", []
    if excluding is not None:
        sql += " AND id <> ?"
        params.append(excluding)
    return conn.execute(sql, params).fetchone()[0]


@api.get("/users")
@roles_required("officer")
def list_users():
    with closing(_db()) as conn:
        rows = conn.execute("SELECT id, username, full_name, role, created_at FROM users "
                            "ORDER BY role, username").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/users")
@roles_required("officer")
def create_user():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    fields, error = _user_fields(data, creating=True)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (fields["username"],)).fetchone():
            return _error("that username is already taken", 409)
        cur = conn.execute("INSERT INTO users (username, full_name, role, password_hash) "
                           "VALUES (?, ?, ?, ?)",
                           (fields["username"], fields["full_name"], fields["role"],
                            hash_password(fields["password"])))
        conn.commit()
    return jsonify({"id": cur.lastrowid, "username": fields["username"],
                    "full_name": fields["full_name"], "role": fields["role"]}), 201


@api.put("/users/<int:user_id>")
@roles_required("officer")
def update_user(user_id):
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    fields, error = _user_fields(data, creating=False)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        user = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return _error("user not found", 404)
        if user["role"] == "officer" and fields["role"] != "officer" and _officer_count(conn, user_id) == 0:
            return _error("there must be at least one officer", 409)
        conn.execute("UPDATE users SET full_name = ?, role = ? WHERE id = ?",
                     (fields["full_name"], fields["role"], user_id))
        if fields["password"]:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                         (hash_password(fields["password"]), user_id))
        conn.commit()
    return jsonify({"id": user_id, "username": user["username"],
                    "full_name": fields["full_name"], "role": fields["role"]}), 200


@api.delete("/users/<int:user_id>")
@roles_required("officer")
def delete_user(user_id):
    if user_id == session.get("user_id"):
        return _error("you cannot delete the account you are logged in with", 409)
    with closing(_db()) as conn:
        user = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return _error("user not found", 404)
        if user["role"] == "officer" and _officer_count(conn, user_id) == 0:
            return _error("there must be at least one officer", 409)
        conn.execute("UPDATE collections SET collector_id = NULL WHERE collector_id = ?", (user_id,))
        conn.execute("UPDATE routes SET collector_id = NULL WHERE collector_id = ?", (user_id,))
        conn.execute("UPDATE violations SET recorded_by = NULL WHERE recorded_by = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    return jsonify({"deleted": user_id}), 200


# ---- collection routes and schedules -------------------------------------------------------

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ROUTE_SQL = ("SELECT r.id, r.name, b.name AS barangay, p.name AS purok, r.collection_day AS day, "
             "r.collection_time AS time, r.stops, r.collector_id, u.full_name AS collector FROM routes r "
             "JOIN puroks p ON p.id = r.purok_id JOIN barangays b ON b.id = p.barangay_id "
             "LEFT JOIN users u ON u.id = r.collector_id")


def _route_fields(data):
    """Validate a route body. Returns (fields, error)."""
    name = " ".join(str(data.get("name", "")).split())
    barangay = _name(data.get("barangay", ""))
    purok = _name(data.get("purok", ""))
    day = str(data.get("day", "")).strip().title()[:3]
    stops = " ".join(str(data.get("stops", "")).split())
    time = str(data.get("time", "06:00") or "06:00").strip()
    collector_id = data.get("collector_id")
    if not 1 <= len(name) <= 40:
        return None, "name must be 1 to 40 characters"
    if not barangay or not purok:
        return None, "barangay and purok are required"
    if day not in DAYS:
        return None, "day must be one of: " + ", ".join(DAYS)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
        return None, "time must look like 06:30 (24-hour, HH:MM)"
    if len(stops) > 200:
        return None, "stops can be at most 200 characters"
    if collector_id in ("", None):
        collector_id = None
    elif not isinstance(collector_id, int) or isinstance(collector_id, bool):
        return None, "collector_id must be a whole number"
    return {"name": name, "barangay": barangay, "purok": purok, "day": day, "stops": stops,
            "time": time, "collector_id": collector_id}, None


def _check_route_refs(conn, fields):
    """Look up the purok and the collector. Returns (purok_id, error)."""
    purok_id = _purok_id(conn, fields["barangay"], fields["purok"])
    if purok_id is None:
        return None, "unknown barangay or purok"
    if fields["collector_id"] is not None:
        who = conn.execute("SELECT role FROM users WHERE id = ?", (fields["collector_id"],)).fetchone()
        if not who or who["role"] != "collector":
            return None, "collector_id must be the id of a collector account"
    return purok_id, None


@api.get("/routes")
@login_required
def list_routes():
    sql, params = ROUTE_SQL + " WHERE 1 = 1", []
    if request.args.get("barangay"):
        sql += " AND b.name = ?"
        params.append(request.args["barangay"])
    if request.args.get("mine") == "1":
        sql += " AND r.collector_id = ?"
        params.append(session["user_id"])
    sql += " ORDER BY b.name, LENGTH(p.name), p.name, r.id"
    with closing(_db()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/routes")
@roles_required("officer")
def add_route():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    fields, error = _route_fields(data)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        purok_id, error = _check_route_refs(conn, fields)
        if error:
            return _error(error, 400)
        cur = conn.execute("INSERT INTO routes (name, purok_id, stops, collection_day, collector_id, collection_time) "
                           "VALUES (?, ?, ?, ?, ?, ?)",
                           (fields["name"], purok_id, fields["stops"], fields["day"], fields["collector_id"],
                            fields["time"]))
        conn.commit()
        row = conn.execute(ROUTE_SQL + " WHERE r.id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(row)), 201


@api.put("/routes/<int:route_id>")
@roles_required("officer")
def update_route(route_id):
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    fields, error = _route_fields(data)
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        if not conn.execute("SELECT 1 FROM routes WHERE id = ?", (route_id,)).fetchone():
            return _error("route not found", 404)
        purok_id, error = _check_route_refs(conn, fields)
        if error:
            return _error(error, 400)
        conn.execute("UPDATE routes SET name = ?, purok_id = ?, stops = ?, collection_day = ?, "
                     "collector_id = ?, collection_time = ? WHERE id = ?",
                     (fields["name"], purok_id, fields["stops"], fields["day"],
                      fields["collector_id"], fields["time"], route_id))
        conn.commit()
        row = conn.execute(ROUTE_SQL + " WHERE r.id = ?", (route_id,)).fetchone()
    return jsonify(dict(row)), 200


@api.delete("/routes/<int:route_id>")
@roles_required("officer")
def delete_route(route_id):
    with closing(_db()) as conn:
        conn.execute("UPDATE collections SET route_id = NULL WHERE route_id = ?", (route_id,))
        cur = conn.execute("DELETE FROM routes WHERE id = ?", (route_id,))
        conn.commit()
    if cur.rowcount == 0:
        return _error("route not found", 404)
    return jsonify({"deleted": route_id}), 200


@api.get("/weather")
@login_required
def weather_forecast():
    """Always answers 200. When Open-Meteo is down the body says available: false."""
    return jsonify(weather.get_forecast()), 200


@api.get("/summary")
@login_required
def summary():
    with closing(_db()) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, c.waste_type, c.weight_kg "
            "FROM collections c JOIN puroks p ON p.id = c.purok_id "
            "JOIN barangays b ON b.id = p.barangay_id").fetchall()]
        counts = {(r["barangay"], r["purok"]): r["n"] for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, COUNT(v.id) AS n FROM violations v "
            "JOIN puroks p ON p.id = v.purok_id JOIN barangays b ON b.id = p.barangay_id "
            "GROUP BY b.name, p.name").fetchall()}
    summaries, _ = ProcessStage().process(rows)
    for item in summaries:
        item["violations"] = counts.get((item["barangay"], item["purok"]), 0)
    return jsonify(summaries), 200


RUN_ID_RE = re.compile(r"^[0-9a-f]{12}$")


@api.get("/pipeline/runs")
@login_required
def pipeline_runs():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT id, run_id, started_at, source, stage, status, records_in, "
            "records_out, rejected, seconds FROM pipeline_runs "
            "ORDER BY id DESC LIMIT 200").fetchall()
    runs = {}
    for row in rows:                      # newest first; group the stages of one run
        key = row["run_id"] or f"row-{row['id']}"
        run = runs.setdefault(key, {"run_id": row["run_id"], "started_at": row["started_at"],
                                    "source": row["source"], "stages": []})
        run["stages"].append({"stage": row["stage"], "status": row["status"],
                              "records_in": row["records_in"], "records_out": row["records_out"],
                              "rejected": row["rejected"], "seconds": row["seconds"]})
    result = list(runs.values())[:20]
    for run in result:
        run["stages"].reverse()           # back to stage order
    return jsonify(result), 200


@api.get("/pipeline/runs/<run_id>/rejects")
@login_required
def run_rejects(run_id):
    if not RUN_ID_RE.match(run_id):
        return _error("invalid run id", 400)
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT stage, row_no AS row, reason FROM pipeline_rejects "
            "WHERE run_id = ? ORDER BY id LIMIT 500", (run_id,)).fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/pipeline/upload")
@roles_required("collector", "officer")
def upload_csv():
    file = request.files.get("file")
    if file is None or not file.filename:
        return _error("choose a CSV file to upload", 400)
    if not file.filename.lower().endswith(".csv"):
        return _error("only .csv files are accepted", 400)
    try:
        text = file.stream.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return _error("the file must be UTF-8 text", 400)

    run_id = uuid.uuid4().hex[:12]
    source = secure_filename(file.filename)[:80] or "upload.csv"
    _, results = run_pipeline(stream=io.StringIO(text, newline=""),
                              db_path=current_app.config["DATABASE_PATH"],
                              source=source, run_id=run_id)

    if results[0].status == "failed":
        return jsonify({"error": results[0].error, "run_id": run_id}), 400

    stored = next((r for r in results if r.stage == "store"), None)
    rejected = [{"stage": r.stage, **bad} for r in results for bad in r.rejected]
    return jsonify({
        "run_id": run_id,
        "source": source,
        "stages": [{"stage": r.stage, "status": r.status, "records_in": r.records_in,
                    "records_out": r.records_out, "rejected": len(r.rejected),
                    "ms": round(r.seconds * 1000, 1)} for r in results],
        "saved": stored.records_out if stored else 0,
        "rejected": rejected[:100],
        "rejected_total": len(rejected),
    }), 200


@api.get("/reports/months")
@login_required
def report_months():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT strftime('%Y-%m', collected_on) AS m FROM collections "
            "ORDER BY m DESC").fetchall()
    return jsonify([r["m"] for r in rows]), 200


@api.get("/reports/monthly")
@login_required
def monthly_report():
    month = request.args.get("month", "")
    if not MONTH_RE.match(month):
        return _error("month must look like 2026-11", 400)
    year, mon = int(month[:4]), int(month[5:])
    start = f"{month}-01"
    following = f"{year + 1}-01-01" if mon == 12 else f"{year}-{mon + 1:02d}-01"

    with closing(_db()) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, c.waste_type, c.weight_kg "
            "FROM collections c JOIN puroks p ON p.id = c.purok_id "
            "JOIN barangays b ON b.id = p.barangay_id "
            "WHERE c.collected_on >= ? AND c.collected_on < ?", (start, following)).fetchall()]
        counts = {(r["barangay"], r["purok"]): r["n"] for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, COUNT(v.id) AS n FROM violations v "
            "JOIN puroks p ON p.id = v.purok_id JOIN barangays b ON b.id = p.barangay_id "
            "WHERE v.recorded_on >= ? AND v.recorded_on < ? GROUP BY b.name, p.name",
            (start, following)).fetchall()}
        kinds = [dict(r) for r in conn.execute(
            "SELECT violation_type AS type, COUNT(*) AS count FROM violations "
            "WHERE recorded_on >= ? AND recorded_on < ? "
            "GROUP BY violation_type ORDER BY count DESC, type",
            (start, following)).fetchall()]

    process = ProcessStage()
    summaries, _ = process.process(rows)
    for item in summaries:
        item["violations"] = counts.get((item["barangay"], item["purok"]), 0)
    barangays = process.rollup(summaries)
    for item in barangays:
        item["violations"] = sum(s["violations"] for s in summaries if s["barangay"] == item["barangay"])

    by_type = {}
    for item in summaries:
        for kind, kg in item["by_type"].items():
            by_type[kind] = round(by_type.get(kind, 0) + kg, 2)
    total = process_helpers.tree_total(process_helpers.build_tree(summaries))     # recursive sum of the tree
    full_trucks, leftover_kg, trucks_needed = process_helpers.truck_load(total)
    diverted = sum(kg for kind, kg in by_type.items() if kind in DIVERSION_TYPES)

    return jsonify({
        "month": month,
        "target": TARGET_DIVERSION_PERCENT,
        "totals": {
            "total_kg": total,
            "trucks_needed": trucks_needed,
            "rate_spread": process_helpers.rate_spread([item["diversion_rate"] for item in summaries]),
            "by_type": by_type,
            "diversion_rate": round(100 * diverted / total, 1) if total else 0.0,
            "violations": sum(k["count"] for k in kinds),
            "puroks": len(summaries),
            "compliant_puroks": sum(1 for s in summaries if s["status"] == "compliant"),
            "barangays": len(barangays),
        },
        "puroks": summaries,
        "barangays": barangays,
        "violation_types": kinds,
    }), 200
