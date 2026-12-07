"""REST API under /api. Every error is JSON: {"error": "..."} with a status code."""
from contextlib import closing

from flask import Blueprint, current_app, jsonify, request

from database import get_connection
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage, WASTE_TYPES, parse_date

api = Blueprint("api", __name__, url_prefix="/api")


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


@api.get("/puroks")
def list_puroks():
    with closing(_db()) as conn:
        rows = conn.execute("SELECT id, name, barangay FROM puroks ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.get("/collections")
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
def list_violations():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT v.id, v.recorded_on, p.name AS purok, v.violation_type, "
            "v.description, v.resolved "
            "FROM violations v JOIN puroks p ON p.id = v.purok_id "
            "ORDER BY v.recorded_on DESC, v.id DESC LIMIT 200").fetchall()
    return jsonify([dict(r) for r in rows]), 200


@api.post("/violations")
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
def pipeline_runs():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT id, started_at, stage, status, records_in, records_out, seconds "
            "FROM pipeline_runs ORDER BY id DESC LIMIT 50").fetchall()
    return jsonify([dict(r) for r in rows]), 200
