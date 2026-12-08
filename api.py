"""REST API under /api. Every error is JSON: {"error": "..."} with a status code."""
import re
from contextlib import closing

from flask import Blueprint, current_app, jsonify, request, session

from auth import login_required, roles_required, verify_password
from database import get_connection
from pipeline.clean import CleanStage
from pipeline.process import DIVERSION_TYPES, TARGET_DIVERSION_PERCENT, ProcessStage
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage, WASTE_TYPES, parse_date

api = Blueprint("api", __name__, url_prefix="/api")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _db():
    return get_connection(current_app.config["DATABASE_PATH"])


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
    return jsonify({"name": session["name"], "role": session["role"]}), 200


@api.get("/puroks")
@login_required
def list_puroks():
    with closing(_db()) as conn:
        rows = conn.execute("SELECT id, name, barangay FROM puroks ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows]), 200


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

    sql = ("SELECT c.id, c.collected_on, p.name AS purok, c.waste_type, c.weight_kg "
           "FROM collections c JOIN puroks p ON p.id = c.purok_id WHERE 1 = 1")
    params = []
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
           for key in ("date", "purok", "waste_type", "weight_kg", "collector")}
    row["_row"] = None

    _, rejected = ValidateStage().process([row])
    if rejected:
        return _error(rejected[0]["reason"], 400)

    cleaned, _ = CleanStage().process([row])
    stored, rejected = StoreStage(current_app.config["DATABASE_PATH"]).process(cleaned)
    if rejected:
        return _error("a record for that date, purok and waste type already exists", 409)

    record = {k: v for k, v in stored[0].items() if k != "_row"}
    return jsonify(record), 201


@api.get("/violations")
@login_required
def list_violations():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT v.id, v.recorded_on, p.name AS purok, v.violation_type, "
            "v.description, v.resolved "
            "FROM violations v JOIN puroks p ON p.id = v.purok_id "
            "ORDER BY v.recorded_on DESC, v.id DESC LIMIT 200").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/violations")
@roles_required("collector", "officer")
def add_violation():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)

    purok = str(data.get("purok", "")).strip().title()
    kind = str(data.get("violation_type", "")).strip()
    description = str(data.get("description", "")).strip()
    recorded_on = str(data.get("recorded_on", "")).strip()

    if not purok or not kind or not recorded_on:
        return _error("purok, violation_type and recorded_on are required", 400)
    if len(kind) > 60 or len(description) > 200:
        return _error("violation_type max 60 characters, description max 200", 400)
    try:
        recorded_on = parse_date(recorded_on).isoformat()
    except ValueError:
        return _error("recorded_on is not a valid date", 400)

    with closing(_db()) as conn:
        found = conn.execute("SELECT id FROM puroks WHERE name = ?", (purok,)).fetchone()
        if not found:
            return _error("unknown purok", 400)
        cur = conn.execute(
            "INSERT INTO violations (recorded_on, purok_id, violation_type, description) "
            "VALUES (?, ?, ?, ?)", (recorded_on, found["id"], kind, description))
        conn.commit()
        new_id = cur.lastrowid
    return jsonify({"id": new_id, "recorded_on": recorded_on, "purok": purok,
                    "violation_type": kind, "description": description}), 201


@api.get("/summary")
@login_required
def summary():
    with closing(_db()) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT p.name AS purok, c.waste_type, c.weight_kg "
            "FROM collections c JOIN puroks p ON p.id = c.purok_id").fetchall()]
        counts = {r["name"]: r["n"] for r in conn.execute(
            "SELECT p.name, COUNT(v.id) AS n FROM puroks p "
            "LEFT JOIN violations v ON v.purok_id = p.id GROUP BY p.name").fetchall()}
    summaries, _ = ProcessStage().process(rows)
    for item in summaries:
        item["violations"] = counts.get(item["purok"], 0)
    return jsonify(summaries), 200


@api.get("/pipeline/runs")
@login_required
def pipeline_runs():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT id, started_at, stage, status, records_in, records_out, seconds "
            "FROM pipeline_runs ORDER BY id DESC LIMIT 50").fetchall()
    return jsonify([dict(r) for r in rows]), 200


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
            "SELECT p.name AS purok, c.waste_type, c.weight_kg "
            "FROM collections c JOIN puroks p ON p.id = c.purok_id "
            "WHERE c.collected_on >= ? AND c.collected_on < ?", (start, following)).fetchall()]
        counts = {r["name"]: r["n"] for r in conn.execute(
            "SELECT p.name, COUNT(v.id) AS n FROM violations v "
            "JOIN puroks p ON p.id = v.purok_id "
            "WHERE v.recorded_on >= ? AND v.recorded_on < ? GROUP BY p.name",
            (start, following)).fetchall()}
        kinds = [dict(r) for r in conn.execute(
            "SELECT violation_type AS type, COUNT(*) AS count FROM violations "
            "WHERE recorded_on >= ? AND recorded_on < ? "
            "GROUP BY violation_type ORDER BY count DESC, type",
            (start, following)).fetchall()]

    summaries, _ = ProcessStage().process(rows)
    for item in summaries:
        item["violations"] = counts.get(item["purok"], 0)

    by_type = {}
    for item in summaries:
        for kind, kg in item["by_type"].items():
            by_type[kind] = round(by_type.get(kind, 0) + kg, 2)
    total = round(sum(by_type.values()), 2)
    diverted = sum(kg for kind, kg in by_type.items() if kind in DIVERSION_TYPES)

    return jsonify({
        "month": month,
        "target": TARGET_DIVERSION_PERCENT,
        "totals": {
            "total_kg": total,
            "by_type": by_type,
            "diversion_rate": round(100 * diverted / total, 1) if total else 0.0,
            "violations": sum(k["count"] for k in kinds),
            "puroks": len(summaries),
            "compliant_puroks": sum(1 for s in summaries if s["status"] == "compliant"),
        },
        "puroks": summaries,
        "violation_types": kinds,
    }), 200
