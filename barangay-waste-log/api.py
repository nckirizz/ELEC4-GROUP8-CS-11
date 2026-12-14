"""REST API under /api. Every error is JSON: {"error": "..."} with a status code."""
import io
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

from werkzeug.utils import secure_filename
from flask import Blueprint, current_app, jsonify, request, session

from auth import ROLES, hash_password, login_required, roles_required, verify_password
from database import BARANGAY_FACTS, get_connection
from pipeline.clean import CleanStage
from pipeline import process as process_helpers
from pipeline.process import DIVERSION_TYPES, TARGET_DIVERSION_PERCENT, ProcessStage
from pipeline.store import StoreStage
from services import excel, importer, testrun, weather
from pipeline.run import run_pipeline
from pipeline.validate import ValidateStage, WASTE_TYPES, parse_date, today_in_lingayen

api = Blueprint("api", __name__, url_prefix="/api")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
USERNAME_RE = re.compile(r"^[a-z0-9._]{3,30}$")


def _db():
    return get_connection(current_app.config["DATABASE_PATH"])


def _name(value):
    """Tidy a typed name: single spaces, Title Case (matches what the Clean stage does)."""
    return " ".join(str(value).split()).title()


def _purok_name(value):
    """Tidy a purok name: "purok1" or "PUROK   1" both become "Purok 1"."""
    return re.sub(r"^Purok\s*(\d+)", r"Purok \1", _name(value))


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
    with closing(_db()) as conn:
        row = conn.execute("SELECT area FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    return jsonify({"id": session["user_id"], "name": session["name"], "role": session["role"],
                    "area": _area_list(row["area"] if row else "")}), 200


@api.get("/barangays")
@login_required
def list_barangays():
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT b.id, b.name, b.municipality, COUNT(p.id) AS puroks FROM barangays b "
            "LEFT JOIN puroks p ON p.barangay_id = b.id GROUP BY b.id ORDER BY b.name").fetchall()
    out = []
    for r in rows:                         # add the centre and population (PhilAtlas) when known
        lat, lng, population = BARANGAY_FACTS.get(r["name"], (None, None, None))
        out.append({**dict(r), "lat": lat, "lng": lng, "population": population})
    return jsonify(out), 200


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
        allowed = _my_purok_ids(conn) if request.args.get("mine") == "1" else None
    if allowed is not None:                            # ?mine=1: only the puroks a collector may log for
        rows = [r for r in rows if r["id"] in allowed]
    return jsonify([dict(r) for r in rows]), 200


@api.post("/puroks")
@roles_required("officer")
def add_purok():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    barangay = " ".join(str(data.get("barangay", "")).split()).title()
    name = _purok_name(data.get("name", ""))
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


@api.delete("/puroks/<int:purok_id>")
@roles_required("officer")
def delete_purok(purok_id):
    """Delete a purok that has no collections or violations (records are never thrown away).
    Its routes are removed with it, since a route cannot exist without its purok."""
    with closing(_db()) as conn:
        if not conn.execute("SELECT 1 FROM puroks WHERE id = ?", (purok_id,)).fetchone():
            return _error("purok not found", 404)
        used = {table: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE purok_id = ?", (purok_id,)).fetchone()[0]
                for table in ("collections", "violations")}         # fixed table names, no user input
        if used["collections"] or used["violations"]:
            return _error(f"this purok has {used['collections']} collection(s) and {used['violations']} violation(s); "
                          "it cannot be deleted, but you can rename it", 409)
        conn.execute("DELETE FROM route_done WHERE route_id IN (SELECT id FROM routes WHERE purok_id = ?)", (purok_id,))
        routes = conn.execute("DELETE FROM routes WHERE purok_id = ?", (purok_id,)).rowcount
        conn.execute("DELETE FROM puroks WHERE id = ?", (purok_id,))
        conn.commit()
    return jsonify({"deleted": purok_id, "routes_removed": routes}), 200


@api.put("/puroks/<int:purok_id>")
@roles_required("officer")
def rename_purok(purok_id):
    """Rename a purok. Its collections, violations and routes keep pointing at it (they use the id)."""
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    name = _purok_name(data.get("name", ""))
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


def _collection_rows(limit):
    """The collections the current user may see, with the list filters applied.
    Returns (rows, error message or None)."""
    month = request.args.get("month")
    if month is not None and month != "" and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        return None, "month must look like 2026-11"
    waste_type = request.args.get("waste_type")
    if waste_type and waste_type not in WASTE_TYPES:
        return None, "unknown waste_type"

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
    if month:
        sql += " AND substr(c.collected_on, 1, 7) = ?"
        params.append(month)
    with closing(_db()) as conn:
        allowed = _my_purok_ids(conn)                  # a collector sees his own puroks only
        if allowed is not None:
            sql += " AND c.purok_id IN (%s)" % (",".join("?" * len(allowed)) or "NULL")
            params.extend(sorted(allowed))
        sql += " ORDER BY c.collected_on DESC, c.id DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in conn.execute(sql, params).fetchall()], None


MAX_LIST = 10000          # every barangay has data now: about 4,300 sample collections


@api.get("/collections")
@login_required
def list_collections():
    try:
        limit = int(request.args.get("limit", 100))
    except ValueError:
        return _error("limit must be a whole number", 400)
    if not 1 <= limit <= MAX_LIST:
        return _error(f"limit must be between 1 and {MAX_LIST}", 400)
    rows, error = _collection_rows(limit)
    if error:
        return _error(error, 400)
    return jsonify(rows), 200


def _my_purok_ids(conn):
    """Which puroks a collector may log for and see: the puroks on his own routes. A collector with
    no routes yet falls back to the puroks of his area, and one with no area is not limited.
    Officers and the ENRO are never limited. Returns a set of purok ids, or None for "no limit"."""
    if session.get("role") != "collector":
        return None
    ids = {r[0] for r in conn.execute("SELECT purok_id FROM routes WHERE collector_id = ?", (session["user_id"],))}
    if ids:
        return ids
    row = conn.execute("SELECT area FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    area = _area_list(row["area"] if row else "")
    if not area:
        return None
    marks = ",".join("?" * len(area))
    return {r[0] for r in conn.execute(
        f"SELECT p.id FROM puroks p JOIN barangays b ON b.id = p.barangay_id WHERE b.name IN ({marks})", area)}


def _not_my_purok(barangay, purok):
    """Error message when a collector logs for a purok outside his routes, otherwise None."""
    with closing(_db()) as conn:
        allowed = _my_purok_ids(conn)
        found = _purok_id(conn, _name(barangay), _purok_name(purok))
    if allowed is None or found is None or found in allowed:    # an unknown purok gets its own 400 later
        return None
    return "you can only log records for the puroks on your own routes"


@api.post("/collections")
@roles_required("collector", "officer")
def add_collection():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    error = _not_my_purok(data.get("barangay", ""), data.get("purok", ""))
    if error:
        return _error(error, 403)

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
    with closing(_db()) as conn:                       # remember who logged it
        conn.execute("UPDATE collections SET collector_id = ? WHERE id = ?", (session["user_id"], record["id"]))
        conn.commit()
    return jsonify(record), 201


@api.get("/violations")
@login_required
def list_violations():
    with closing(_db()) as conn:
        allowed = _my_purok_ids(conn)                  # a collector sees his own puroks only
        sql = ("SELECT v.id, v.recorded_on, b.name AS barangay, p.name AS purok, v.violation_type, "
               "v.description, v.resolved FROM violations v JOIN puroks p ON p.id = v.purok_id "
               "JOIN barangays b ON b.id = p.barangay_id ")
        params = []
        if allowed is not None:
            sql += "WHERE v.purok_id IN (%s) " % (",".join("?" * len(allowed)) or "NULL")
            params = sorted(allowed)
        rows = conn.execute(sql + "ORDER BY v.recorded_on DESC, v.id DESC LIMIT 1000", params).fetchall()
    return jsonify([dict(r) for r in rows]), 200


def _check_new_violation(conn, data):
    """Check one new violation (from the form or an import row).
    Returns (fields, None) when it is fine, or (None, reason) when it is not."""
    barangay = _name(data.get("barangay", ""))
    purok = _purok_name(data.get("purok", ""))
    kind = str(data.get("violation_type", "")).strip()
    description = str(data.get("description", "") or "").strip()
    recorded_on = str(data.get("recorded_on", "")).strip()

    if not barangay or not purok or not kind or not recorded_on:
        return None, "barangay, purok, violation_type and recorded_on are required"
    if len(kind) > 60 or len(description) > 200:
        return None, "violation_type max 60 characters, description max 200"
    try:
        when = parse_date(recorded_on)
    except ValueError:
        return None, "recorded_on is not a valid date"
    if when > today_in_lingayen():
        return None, "recorded_on is in the future"
    found = _purok_id(conn, barangay, purok)
    if found is None:
        return None, "unknown barangay or purok"
    return {"recorded_on": when.isoformat(), "purok_id": found, "barangay": barangay, "purok": purok,
            "violation_type": kind, "description": description}, None


@api.post("/violations")
@roles_required("collector", "officer")
def add_violation():
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    error = _not_my_purok(data.get("barangay", ""), data.get("purok", ""))
    if error:
        return _error(error, 403)

    with closing(_db()) as conn:
        fields, error = _check_new_violation(conn, data)
        if error:
            return _error(error, 400)
        cur = conn.execute(
            "INSERT INTO violations (recorded_on, purok_id, violation_type, description, recorded_by) "
            "VALUES (?, ?, ?, ?, ?)", (fields["recorded_on"], fields["purok_id"], fields["violation_type"],
                                       fields["description"], session["user_id"]))
        conn.commit()
        new_id = cur.lastrowid
    fields.pop("purok_id")
    return jsonify({"id": new_id, **fields}), 201


# ---- import: the other half of "Download Excel" ------------------------------------------

def _uploaded_rows(columns, required):
    """Read the uploaded file into rows. Returns (rows, filename, None) or (None, None, error)."""
    file = request.files.get("file")
    if file is None or not file.filename:
        return None, None, "choose an Excel (.xlsx) or CSV file to import"
    name = secure_filename(file.filename)[:80] or "import"
    try:
        rows = importer.read_rows(file.filename, file.stream.read(importer.MAX_BYTES + 1), columns, required)
    except importer.ImportFileError as exc:
        return None, None, str(exc)
    return rows, name, None


@api.post("/collections/import")
@roles_required("officer")            # a file can hold any purok, so only officers may import
def import_collections():
    rows, name, error = _uploaded_rows(importer.COLLECTION_COLUMNS, importer.COLLECTION_REQUIRED)
    if error:
        return _error(error, 400)
    run_id = uuid.uuid4().hex[:12]
    _, results = run_pipeline(rows=rows, db_path=current_app.config["DATABASE_PATH"],
                              source="import: " + name, run_id=run_id)
    if results[0].status == "failed":
        return _error(results[0].error, 400)
    stored = next((r for r in results if r.stage == "store"), None)
    rejected = [{"row": bad.get("row"), "stage": r.stage, "reason": bad["reason"]}
                for r in results for bad in r.rejected if bad["reason"] != "already stored"]
    already = sum(1 for r in results for bad in r.rejected if bad["reason"] == "already stored")
    return jsonify({"file": name, "run_id": run_id, "rows": len(rows),
                    "saved": stored.records_out if stored else 0, "already_saved": already,
                    "rejected": rejected[:200], "rejected_total": len(rejected)}), 200


@api.post("/violations/import")
@roles_required("officer")
def import_violations():
    rows, name, error = _uploaded_rows(importer.VIOLATION_COLUMNS, importer.VIOLATION_REQUIRED)
    if error:
        return _error(error, 400)
    saved, already, rejected = 0, 0, []
    with closing(_db()) as conn:
        for row in rows:
            fields, reason = _check_new_violation(conn, row)
            status = row.get("status", "").strip().lower()
            if not reason and status not in ("", "open", "resolved", "yes", "no", "1", "0", "true", "false"):
                reason = "status must be Open or Resolved"
            if not reason and conn.execute(
                    "SELECT 1 FROM violations WHERE recorded_on = ? AND purok_id = ? AND violation_type = ? "
                    "AND COALESCE(description, '') = ?", (fields["recorded_on"], fields["purok_id"],
                                                          fields["violation_type"], fields["description"])).fetchone():
                already += 1
                continue
            if reason:
                rejected.append({"row": row["_row"], "reason": reason})
                continue
            conn.execute(
                "INSERT INTO violations (recorded_on, purok_id, violation_type, description, resolved, recorded_by) "
                "VALUES (?, ?, ?, ?, ?, ?)", (fields["recorded_on"], fields["purok_id"], fields["violation_type"],
                                              fields["description"], 1 if status in ("resolved", "yes", "1", "true") else 0,
                                              session["user_id"]))
            saved += 1
        conn.commit()
    return jsonify({"file": name, "rows": len(rows), "saved": saved, "already_saved": already,
                    "rejected": rejected[:200], "rejected_total": len(rejected)}), 200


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
    purok = _purok_name(data.get("purok", ""))
    kind = str(data.get("violation_type", "")).strip()
    description = str(data.get("description", "")).strip()
    recorded_on = str(data.get("recorded_on", "")).strip()
    if not barangay or not purok or not kind or not recorded_on:
        return None, "barangay, purok, violation_type and recorded_on are required"
    if len(kind) > 60 or len(description) > 200:
        return None, "violation_type max 60 characters, description max 200"
    try:
        when = parse_date(recorded_on)
    except ValueError:
        return None, "recorded_on is not a valid date"
    if when > today_in_lingayen():
        return None, "recorded_on is in the future"
    recorded_on = when.isoformat()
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

PHONE_RE = re.compile(r"09\d{9}")


def _clean_phone(value):
    """Return (phone, error). Empty is allowed; otherwise a Philippine mobile number 09XX XXX XXXX."""
    digits = re.sub(r"[\s-]", "", str(value or ""))
    if not digits:
        return "", None
    if not PHONE_RE.fullmatch(digits):
        return None, "phone must be a Philippine mobile number like 0917 123 4567"
    return f"{digits[:4]} {digits[4:7]} {digits[7:]}", None


def _area_list(text):
    """Stored "Maniboc,Pangapisan North" -> ["Maniboc", "Pangapisan North"]."""
    return [name for name in (text or "").split(",") if name]


def _check_area(conn, fields):
    """A collector's area must be real barangays of Lingayen. Other roles have no area.
    Returns (stored text, error)."""
    if fields["role"] != "collector":
        return "", None
    names = []
    for name in fields["area"]:
        if not conn.execute("SELECT 1 FROM barangays WHERE name = ?", (name,)).fetchone():
            return None, "unknown barangay in area: " + name
        if name not in names:
            names.append(name)
    return ",".join(names), None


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
    phone, error = _clean_phone(data.get("phone"))
    if error:
        return None, error
    area = data.get("area", [])
    if isinstance(area, str):
        area = area.split(",")
    if not isinstance(area, list):
        return None, "area must be a list of barangay names"
    area = [_name(x) for x in area if str(x).strip()]
    return {"username": username, "full_name": full_name, "role": role, "password": password,
            "phone": phone, "area": area}, None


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
        rows = conn.execute("SELECT id, username, full_name, role, phone, area, created_at FROM users "
                            "ORDER BY role, username").fetchall()
    return jsonify([{**dict(r), "area": _area_list(r["area"])} for r in rows]), 200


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
        area, error = _check_area(conn, fields)
        if error:
            return _error(error, 400)
        cur = conn.execute("INSERT INTO users (username, full_name, role, password_hash, phone, area) "
                           "VALUES (?, ?, ?, ?, ?, ?)",
                           (fields["username"], fields["full_name"], fields["role"],
                            hash_password(fields["password"]), fields["phone"], area))
        conn.commit()
    return jsonify({"id": cur.lastrowid, "username": fields["username"],
                    "full_name": fields["full_name"], "role": fields["role"], "phone": fields["phone"],
                    "area": _area_list(area)}), 201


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
        area, error = _check_area(conn, fields)
        if error:
            return _error(error, 400)
        conn.execute("UPDATE users SET full_name = ?, role = ?, phone = ?, area = ? WHERE id = ?",
                     (fields["full_name"], fields["role"], fields["phone"], area, user_id))
        if fields["password"]:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                         (hash_password(fields["password"]), user_id))
        conn.commit()
    return jsonify({"id": user_id, "username": user["username"],
                    "full_name": fields["full_name"], "role": fields["role"], "phone": fields["phone"],
                    "area": _area_list(area)}), 200


@api.get("/contacts")
@login_required
def list_contacts():
    """Who to call: name, role and phone of every account. No usernames or passwords."""
    with closing(_db()) as conn:
        rows = conn.execute("SELECT id, full_name AS name, role, phone, area FROM users "
                            "ORDER BY CASE role WHEN 'officer' THEN 0 WHEN 'collector' THEN 1 ELSE 2 END, "
                            "full_name").fetchall()
    return jsonify([{**dict(r), "area": _area_list(r["area"])} for r in rows]), 200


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
        conn.execute("UPDATE route_done SET done_by = NULL WHERE done_by = ?", (user_id,))   # keep the history
        conn.execute("DELETE FROM messages WHERE sender_id = ? OR recipient_id = ?", (user_id, user_id))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    return jsonify({"deleted": user_id}), 200


# ---- collection routes and schedules -------------------------------------------------------

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ROUTE_SQL = ("SELECT r.id, r.name, b.name AS barangay, p.name AS purok, r.collection_day AS day, "
             "r.collection_time AS time, r.stops, r.path, r.collector_id, u.full_name AS collector, u.phone AS collector_phone FROM routes r "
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
        who = conn.execute("SELECT role, full_name, area FROM users WHERE id = ?", (fields["collector_id"],)).fetchone()
        if not who or who["role"] != "collector":
            return None, "collector_id must be the id of a collector account"
        area = _area_list(who["area"])
        if area and fields["barangay"] not in area:          # an empty area means "any barangay"
            return None, f"{who['full_name']} only covers {', '.join(area)}; choose a collector for {fields['barangay']}"
    return purok_id, None


# Lingayen time (UTC+8, no daylight saving). A fixed offset needs no time-zone database on Windows.
MANILA = timezone(timedelta(hours=8))


def _today_manila():
    """Today's date and the time now in Lingayen, e.g. ("2026-12-10", "07:45")."""
    now = datetime.now(MANILA)
    return now.date().isoformat(), now.strftime("%H:%M")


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
    today, _ = _today_manila()
    with closing(_db()) as conn:
        rows = conn.execute(sql, params).fetchall()
        done = {r["route_id"]: r["done_at"] for r in conn.execute(
            "SELECT route_id, done_at FROM route_done WHERE done_on = ?", (today,))}
    # done_today: the time the collector marked the route finished today, or null
    return jsonify([{**dict(r), "path": _path_list(r["path"]), "done_today": done.get(r["id"])} for r in rows]), 200


# A route counts as late when it is still not marked done this long after its start time.
LATE_AFTER_MINUTES = 120
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _late_rows(conn, now):
    """Today's routes that are more than LATE_AFTER_MINUTES past their start and not done yet."""
    today, day = now.date().isoformat(), WEEKDAYS[now.weekday()]
    minutes_now = now.hour * 60 + now.minute
    rows = conn.execute(ROUTE_SQL + " WHERE r.collection_day = ? AND r.id NOT IN "
                        "(SELECT route_id FROM route_done WHERE done_on = ?) ORDER BY r.collection_time",
                        (day, today)).fetchall()
    late = []
    for r in rows:
        hour, minute = map(int, r["time"].split(":"))
        behind = minutes_now - (hour * 60 + minute)
        if behind > LATE_AFTER_MINUTES:
            late.append({"id": r["id"], "name": r["name"], "barangay": r["barangay"], "purok": r["purok"],
                         "time": r["time"], "collector_id": r["collector_id"], "collector": r["collector"],
                         "collector_phone": r["collector_phone"], "minutes_late": behind - LATE_AFTER_MINUTES})
    return late


@api.get("/routes/late")
@roles_required("officer", "enro")
def late_routes():
    """Today's routes (Lingayen time) that are more than LATE_AFTER_MINUTES past their start time
    and not marked done yet, with the collector's phone so the officer can call or message him."""
    now = datetime.now(MANILA)
    today, day = now.date().isoformat(), WEEKDAYS[now.weekday()]
    with closing(_db()) as conn:
        late = _late_rows(conn, now)
        scheduled = conn.execute("SELECT COUNT(*) FROM routes WHERE collection_day = ?", (day,)).fetchone()[0]
        messaged = _late_messaged_today(conn, today)
    for r in late:
        r["messaged"] = r["id"] in messaged
    return jsonify({"day": day, "date": today, "now": now.strftime("%H:%M"), "scheduled_today": scheduled,
                    "late_after_minutes": LATE_AFTER_MINUTES, "late": late}), 200


# ---- messages inside EcoTrack (no SMS, no app: the chat icon next to the name) -----------

MAX_MESSAGE = 1000
MAX_RECIPIENTS = 60


def _now_text():
    return datetime.now(MANILA).strftime("%Y-%m-%d %H:%M:%S")


def _may_message(me_role, other_role):
    """Officers may message anyone; collectors and ENRO staff message officers."""
    return me_role == "officer" or other_role == "officer"


def _send_message(conn, sender_id, recipient_id, body, kind="chat", route_id=None):
    cur = conn.execute("INSERT INTO messages (sender_id, recipient_id, body, kind, route_id, sent_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (sender_id, recipient_id, body, kind, route_id, _now_text()))
    return cur.lastrowid


def _late_messaged_today(conn, today):
    return {r[0] for r in conn.execute("SELECT route_id FROM messages WHERE kind = 'late' "
                                       "AND substr(sent_at, 1, 10) = ?", (today,))}


def _message_body(value):
    body = str(value or "").strip()
    body = "\n".join(" ".join(line.split()) for line in body.splitlines()).strip()
    if not body:
        return None, "the message is empty"
    if len(body) > MAX_MESSAGE:
        return None, f"the message is too long (maximum {MAX_MESSAGE} characters)"
    return body, None


@api.get("/messages/unread")
@login_required
def unread_messages():
    """How many messages are waiting: the red number on the chat icon."""
    with closing(_db()) as conn:
        count = conn.execute("SELECT COUNT(*) FROM messages WHERE recipient_id = ? AND read_at IS NULL",
                             (session["user_id"],)).fetchone()[0]
    return jsonify({"unread": count}), 200


@api.get("/messages")
@login_required
def message_threads():
    """One entry per person I have messages with: the last message and how many are unread."""
    me = session["user_id"]
    with closing(_db()) as conn:
        rows = conn.execute(
            "SELECT m.*, CASE WHEN m.sender_id = :me THEN m.recipient_id ELSE m.sender_id END AS other "
            "FROM messages m WHERE m.sender_id = :me OR m.recipient_id = :me ORDER BY m.id DESC", {"me": me}).fetchall()
        people = {r["id"]: r for r in conn.execute("SELECT id, full_name, role, phone FROM users")}
    threads = {}
    for r in rows:
        other = r["other"]
        if other not in people:
            continue
        t = threads.get(other)
        if t is None:
            p = people[other]
            t = threads[other] = {"user_id": other, "name": p["full_name"], "role": p["role"], "phone": p["phone"],
                                  "last": r["body"], "last_at": r["sent_at"], "last_from_me": r["sender_id"] == me,
                                  "unread": 0}
        if r["recipient_id"] == me and r["read_at"] is None:
            t["unread"] += 1
    return jsonify(list(threads.values())), 200


@api.get("/messages/people")
@login_required
def message_people():
    """Who I can start a chat with."""
    role = session.get("role")
    with closing(_db()) as conn:
        rows = conn.execute("SELECT id, full_name AS name, role, area FROM users WHERE id != ? "
                            "ORDER BY CASE role WHEN 'officer' THEN 0 WHEN 'collector' THEN 1 ELSE 2 END, full_name",
                            (session["user_id"],)).fetchall()
    return jsonify([{**dict(r), "area": _area_list(r["area"])} for r in rows if _may_message(role, r["role"])]), 200


@api.get("/messages/with/<int:user_id>")
@login_required
def message_chat(user_id):
    """The whole chat with one person, oldest first. Opening it marks their messages as read."""
    me = session["user_id"]
    with closing(_db()) as conn:
        other = conn.execute("SELECT id, full_name, role, phone FROM users WHERE id = ?", (user_id,)).fetchone()
        if not other or user_id == me:
            return _error("user not found", 404)
        rows = conn.execute("SELECT id, sender_id, body, kind, sent_at, read_at FROM messages "
                            "WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?) "
                            "ORDER BY id", (me, user_id, user_id, me)).fetchall()
        conn.execute("UPDATE messages SET read_at = ? WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL",
                     (_now_text(), user_id, me))
        conn.commit()
    return jsonify({"with": {"user_id": other["id"], "name": other["full_name"], "role": other["role"],
                             "phone": other["phone"], "can_reply": _may_message(session["role"], other["role"])},
                    "messages": [{**dict(r), "mine": r["sender_id"] == me} for r in rows]}), 200


@api.post("/messages")
@login_required
def send_message():
    """Body: {"to": [user ids], "body": "..."}. One copy per person, each in its own chat."""
    data = _json_body()
    if data is None:
        return _error("body must be a JSON object", 400)
    ids = data.get("to")
    if isinstance(ids, int) and not isinstance(ids, bool):
        ids = [ids]
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        return _error("choose who gets the message", 400)
    ids = sorted(set(ids) - {session["user_id"]})
    if not ids:
        return _error("you cannot message yourself", 400)
    if len(ids) > MAX_RECIPIENTS:
        return _error(f"at most {MAX_RECIPIENTS} people at a time", 400)
    body, error = _message_body(data.get("body"))
    if error:
        return _error(error, 400)
    with closing(_db()) as conn:
        people = conn.execute("SELECT id, role FROM users WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
        if len(people) != len(ids):
            return _error("unknown account in the list", 400)
        if not all(_may_message(session["role"], p["role"]) for p in people):
            return _error("collectors and ENRO staff can message barangay officers only", 403)
        sent = [_send_message(conn, session["user_id"], p["id"], body) for p in people]
        conn.commit()
    return jsonify({"sent": len(sent), "ids": sent}), 201


@api.post("/messages/late")
@roles_required("officer")
def message_late_collectors():
    """Message every collector whose route is late today. A route already messaged today is skipped."""
    now = datetime.now(MANILA)
    today = now.date().isoformat()
    sent, skipped = 0, 0
    with closing(_db()) as conn:
        done_before = _late_messaged_today(conn, today)
        for r in _late_rows(conn, now):
            if r["id"] in done_before or not r["collector_id"]:
                skipped += 1
                continue
            _send_message(conn, session["user_id"], r["collector_id"],
                          f"Hi {r['collector']}, your {r['time']} route in {r['purok']}, {r['barangay']} is not "
                          f"marked done yet. Please finish it and tap Mark as done, or reply here if there is a problem.",
                          "late", r["id"])
            sent += 1
        conn.commit()
    return jsonify({"sent": sent, "skipped": skipped}), 200


@api.post("/messages/reminders")
@roles_required("officer")
def message_route_reminders():
    """Message each collector who has routes today one reminder listing them (once a day)."""
    now = datetime.now(MANILA)
    today, day = now.date().isoformat(), WEEKDAYS[now.weekday()]
    sent, skipped = 0, 0
    with closing(_db()) as conn:
        already = {r[0] for r in conn.execute("SELECT recipient_id FROM messages WHERE kind = 'reminder' "
                                              "AND substr(sent_at, 1, 10) = ?", (today,))}
        routes = conn.execute(ROUTE_SQL + " WHERE r.collection_day = ? AND r.collector_id IS NOT NULL "
                              "ORDER BY u.full_name, r.collection_time", (day,)).fetchall()
        mine = {}
        for r in routes:
            mine.setdefault(r["collector_id"], []).append(r)
        for collector_id, list_ in mine.items():
            if collector_id in already:
                skipped += 1
                continue
            stops = "\n".join(f"- {r['time']} {r['purok']}, {r['barangay']}" for r in list_)
            _send_message(conn, session["user_id"], collector_id,
                          f"Good morning! Your routes today ({day}):\n{stops}\nTap Mark as done after each route.",
                          "reminder")
            sent += 1
        conn.commit()
    return jsonify({"sent": sent, "skipped": skipped, "day": day}), 200


# A drawn route must stay in and around Lingayen (a wrong click far away is refused).
LINGAYEN_BOX = (15.92, 16.10, 120.10, 120.32)     # south, north, west, east (Lasip is at 15.94)
MAX_PATH_POINTS = 500


def _path_list(text):
    """Stored JSON text -> list of [lat, lng]; anything unreadable counts as "not drawn"."""
    try:
        path = json.loads(text) if text else []
        return path if isinstance(path, list) else []
    except ValueError:
        return []


@api.put("/routes/<int:route_id>/path")
@roles_required("officer")
def save_route_path(route_id):
    """Save the line an officer drew on the map: {"path": [[lat, lng], ...]}; an empty list clears it."""
    data = _json_body()
    if data is None or not isinstance(data.get("path"), list):
        return _error("path must be a list of [lat, lng] points", 400)
    points = data["path"]
    if len(points) == 1 or len(points) > MAX_PATH_POINTS:
        return _error(f"a route line needs 2 to {MAX_PATH_POINTS} points (or none to clear it)", 400)
    south, north, west, east = LINGAYEN_BOX
    clean = []
    for p in points:
        try:
            lat, lng = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            return _error("every point must be [lat, lng] numbers", 400)
        if not (south <= lat <= north and west <= lng <= east):
            return _error("the route line must stay inside Lingayen", 400)
        clean.append([round(lat, 6), round(lng, 6)])
    with closing(_db()) as conn:
        cur = conn.execute("UPDATE routes SET path = ? WHERE id = ?", (json.dumps(clean) if clean else "", route_id))
        conn.commit()
    if cur.rowcount == 0:
        return _error("route not found", 404)
    return jsonify({"id": route_id, "path": clean}), 200


@api.post("/routes/<int:route_id>/done")
@roles_required("collector", "officer")
def mark_route_done(route_id):
    """The collector finishes today's route: the kilograms he enters per waste type are saved as
    collections (through the same Validate, Clean and Store stages as the form), then the route is
    marked done. Body: {"weights": {"biodegradable": 120, "recyclable": 40, ...}}; empty or 0 is skipped."""
    data = _json_body() or {}
    weights = data.get("weights") or {}
    if not isinstance(weights, dict) or any(k not in WASTE_TYPES for k in weights):
        return _error("weights must map waste types to kilograms", 400)
    today, now = _today_manila()
    with closing(_db()) as conn:
        route = conn.execute(
            "SELECT r.collector_id, b.name AS barangay, p.name AS purok FROM routes r "
            "JOIN puroks p ON p.id = r.purok_id JOIN barangays b ON b.id = p.barangay_id WHERE r.id = ?",
            (route_id,)).fetchone()
        if not route:
            return _error("route not found", 404)
        if session["role"] == "collector" and route["collector_id"] != session["user_id"]:
            return _error("you can only finish your own routes", 403)
        if conn.execute("SELECT 1 FROM route_done WHERE route_id = ? AND done_on = ?", (route_id, today)).fetchone():
            return _error("this route is already marked done today", 409)

    rows = [{"date": today, "barangay": route["barangay"], "purok": route["purok"], "waste_type": kind,
             "weight_kg": str(kg).strip(), "collector": "", "_row": kind}
            for kind, kg in weights.items() if str(kg).strip() not in ("", "0", "0.0")]
    if rows:                                       # check every weight before saving any of them
        _, rejected = ValidateStage().process(rows)
        if rejected:
            return _error(f"{rejected[0]['row']}: {rejected[0]['reason']}", 400)
    cleaned, _ = CleanStage().process(rows)
    stored, skipped = StoreStage(current_app.config["DATABASE_PATH"]).process(cleaned)

    with closing(_db()) as conn:
        for rec in stored:                         # remember who collected it and on which route
            conn.execute("UPDATE collections SET collector_id = ?, route_id = ? WHERE id = ?",
                         (session["user_id"], route_id, rec["id"]))
        conn.execute("INSERT INTO route_done (route_id, done_on, done_at, done_by) VALUES (?, ?, ?, ?)",
                     (route_id, today, now, session["user_id"]))
        conn.commit()
    return jsonify({"route_id": route_id, "done_on": today, "done_at": now,
                    "saved": [{"waste_type": r["waste_type"], "weight_kg": r["weight_kg"]} for r in stored],
                    "already_logged": [r["row"] for r in skipped]}), 201


@api.delete("/routes/<int:route_id>/done")
@roles_required("collector", "officer")
def undo_route_done(route_id):
    """Undo a mistaken tap (today only). The collections saved with that tap (this route, today,
    logged by the same person) are removed too; collections typed in on the Collections page stay."""
    today, _ = _today_manila()
    with closing(_db()) as conn:
        route = conn.execute("SELECT collector_id FROM routes WHERE id = ?", (route_id,)).fetchone()
        if not route:
            return _error("route not found", 404)
        if session["role"] == "collector" and route["collector_id"] != session["user_id"]:
            return _error("you can only change your own routes", 403)
        done = conn.execute("SELECT done_by FROM route_done WHERE route_id = ? AND done_on = ?",
                            (route_id, today)).fetchone()
        if not done:
            return _error("this route is not marked done today", 404)
        removed = conn.execute("DELETE FROM collections WHERE route_id = ? AND collected_on = ? AND collector_id = ?",
                               (route_id, today, done["done_by"])).rowcount
        conn.execute("DELETE FROM route_done WHERE route_id = ? AND done_on = ?", (route_id, today))
        conn.commit()
    return jsonify({"route_id": route_id, "done_today": None, "collections_removed": removed}), 200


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
    return jsonify({**dict(row), "path": _path_list(row["path"])}), 201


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
    return jsonify({**dict(row), "path": _path_list(row["path"])}), 200


@api.delete("/routes/<int:route_id>")
@roles_required("officer")
def delete_route(route_id):
    with closing(_db()) as conn:
        conn.execute("UPDATE collections SET route_id = NULL WHERE route_id = ?", (route_id,))
        conn.execute("DELETE FROM route_done WHERE route_id = ?", (route_id,))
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
    # optional ?month=2026-11 limits collections and violations to that month
    month = request.args.get("month") or ""
    if month and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        return _error("month must look like 2026-11", 400)
    with closing(_db()) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, c.waste_type, c.weight_kg "
            "FROM collections c JOIN puroks p ON p.id = c.purok_id "
            "JOIN barangays b ON b.id = p.barangay_id WHERE ? = '' OR substr(c.collected_on, 1, 7) = ?",
            (month, month)).fetchall()]
        counts = {(r["barangay"], r["purok"]): r["n"] for r in conn.execute(
            "SELECT b.name AS barangay, p.name AS purok, COUNT(v.id) AS n FROM violations v "
            "JOIN puroks p ON p.id = v.purok_id JOIN barangays b ON b.id = p.barangay_id "
            "WHERE ? = '' OR substr(v.recorded_on, 1, 7) = ? GROUP BY b.name, p.name", (month, month)).fetchall()}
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
@roles_required("officer")                 # a CSV can hold any purok, so only officers may upload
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


# ---- Excel downloads (.xlsx, built with openpyxl in services/excel.py) ----------------------------
# The same filters and the same "collectors see only their own puroks" rule as the lists on screen.
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def _month_label(month):
    return f"{MONTH_NAMES[int(month[5:]) - 1]} {month[:4]}"


def _filters_text(pairs):
    """("Barangay", "Maniboc"), ("Month", "") ... -> 'Filters: Barangay Maniboc' or 'All records'."""
    used = [f"{label}: {value}" for label, value in pairs if value]
    return "Filters — " + ", ".join(used) if used else "All records"


def _xlsx_response(wb, filename):
    from flask import Response
    return Response(excel.to_bytes(wb), mimetype=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@api.get("/collections.xlsx")
@login_required
def collections_xlsx():
    rows, error = _collection_rows(100000)
    if error:
        return _error(error, 400)
    month = request.args.get("month") or ""
    wb = excel.workbook()
    excel.add_sheet(
        wb, "Collections", "EcoTrack — Collections",
        _filters_text([("Barangay", request.args.get("barangay")), ("Purok", request.args.get("purok")),
                       ("Waste type", request.args.get("waste_type")),
                       ("Month", _month_label(month) if month else "")]) + f" · {len(rows):,} records",
        ["Date", "Barangay", "Purok", "Waste type", "Weight"],
        [[r["collected_on"], r["barangay"], r["purok"], r["waste_type"].capitalize(), r["weight_kg"]] for r in rows],
        ["date", "text", "text", "text", "kg"], totals={4: "sum"})
    return _xlsx_response(wb, f"EcoTrack-collections-{_today_manila()[0]}.xlsx")


@api.get("/violations.xlsx")
@login_required
def violations_xlsx():
    status = request.args.get("status") or ""
    if status not in ("", "open", "resolved"):
        return _error("status must be open or resolved", 400)
    barangay = request.args.get("barangay") or ""
    with closing(_db()) as conn:
        allowed = _my_purok_ids(conn)
        sql = ("SELECT v.recorded_on, b.name AS barangay, p.name AS purok, v.violation_type, v.description, "
               "v.resolved FROM violations v JOIN puroks p ON p.id = v.purok_id "
               "JOIN barangays b ON b.id = p.barangay_id WHERE 1 = 1")
        params = []
        if allowed is not None:
            sql += " AND v.purok_id IN (%s)" % (",".join("?" * len(allowed)) or "NULL")
            params.extend(sorted(allowed))
        if barangay:
            sql += " AND b.name = ?"
            params.append(barangay)
        if status:
            sql += " AND v.resolved = ?"
            params.append(1 if status == "resolved" else 0)
        rows = conn.execute(sql + " ORDER BY v.recorded_on DESC, v.id DESC", params).fetchall()
    wb = excel.workbook()
    excel.add_sheet(
        wb, "Violations", "EcoTrack — Segregation violations",
        _filters_text([("Barangay", barangay), ("Status", status)]) + f" · {len(rows):,} records",
        ["Date", "Barangay", "Purok", "Violation", "Notes", "Status"],
        [[r["recorded_on"], r["barangay"], r["purok"], r["violation_type"], r["description"] or "",
          "Resolved" if r["resolved"] else "Open"] for r in rows],
        ["date", "text", "text", "text", "text", "text"])
    return _xlsx_response(wb, f"EcoTrack-violations-{_today_manila()[0]}.xlsx")


@api.get("/reports/monthly.xlsx")
@roles_required("officer", "enro")
def monthly_report_xlsx():
    """The monthly compliance report as a workbook: Summary, Barangays and Puroks sheets."""
    response, status = monthly_report()
    if status != 200:
        return response, status
    data = response.get_json()
    label, totals = _month_label(data["month"]), data["totals"]
    types = ["biodegradable", "recyclable", "residual", "special"]
    wb = excel.workbook()
    excel.add_sheet(
        wb, "Summary", f"EcoTrack — Monthly compliance report, {label}",
        f"Diversion target {data['target']}% (group assumption; RA 9003 minimum is 25%)",
        ["Measure", "Value"],
        [["Total collected (kg)", totals["total_kg"]],
         *[[f"{k.capitalize()} (kg)", totals["by_type"].get(k, 0)] for k in types],
         ["Diversion rate", totals["diversion_rate"] / 100],
         ["Puroks compliant", f"{totals['compliant_puroks']} of {totals['puroks']}"],
         ["Segregation violations", totals["violations"]],
         ["Trucks needed (1,000 kg each)", totals["trucks_needed"]]],
        ["text", "text"])
    ws = wb["Summary"]                                 # number formats per row on the 2-column summary
    for r in range(6, 11):
        ws.cell(row=r, column=2).number_format = excel.FORMATS["kg"]
    ws.cell(row=11, column=2).number_format = excel.FORMATS["percent"]
    for r in (13, 14):
        ws.cell(row=r, column=2).number_format = excel.FORMATS["int"]
    for r in range(6, 15):
        ws.cell(row=r, column=2).alignment = excel.Alignment(horizontal="right")
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 32, 18

    def status_text(s):
        return "Compliant" if s == "compliant" else "Needs improvement"
    excel.add_sheet(
        wb, "Barangays", f"EcoTrack — Compliance per barangay, {label}",
        f"Compliant when the diversion rate is at least {data['target']}%",
        ["Barangay", *[k.capitalize() for k in types], "Total", "Diversion rate", "Violations", "Status"],
        [[b["barangay"], *[b["by_type"].get(k, 0) for k in types], b["total_kg"], b["diversion_rate"] / 100,
          b["violations"], status_text(b["status"])] for b in data["barangays"]],
        ["text", "kg", "kg", "kg", "kg", "kg", "percent", "int", "text"], totals={1: "sum", 2: "sum", 3: "sum", 4: "sum", 5: "sum", 7: "sum"})
    excel.add_sheet(
        wb, "Puroks", f"EcoTrack — Compliance per purok, {label}",
        f"Compliant when the diversion rate is at least {data['target']}%",
        ["Barangay", "Purok", *[k.capitalize() for k in types], "Total", "Diversion rate", "Violations", "Status"],
        [[p["barangay"], p["purok"], *[p["by_type"].get(k, 0) for k in types], p["total_kg"],
          p["diversion_rate"] / 100, p["violations"], status_text(p["status"])] for p in data["puroks"]],
        ["text", "text", "kg", "kg", "kg", "kg", "kg", "percent", "int", "text"],
        totals={2: "sum", 3: "sum", 4: "sum", 5: "sum", 6: "sum", 8: "sum"})
    excel.add_sheet(
        wb, "Violations by type", f"EcoTrack \u2014 Segregation violations by type, {label}", "Most common first",
        ["Violation", "Count"], [[k["type"], k["count"]] for k in data["violation_types"]],
        ["text", "int"], totals={1: "sum"})
    return _xlsx_response(wb, f"EcoTrack-compliance-report-{data['month']}.xlsx")


# ---- system tests: the unit test results on a page ----------------------------------------

@api.get("/tests")
@roles_required("officer", "enro")
def test_results():
    """The saved results (docs/test-results.txt) and the last run started from the page."""
    return jsonify({"saved": testrun.saved_results(), "live": testrun.runner.snapshot(),
                    "command": "python -m unittest discover -s tests -v"}), 200


@api.post("/tests/run")
@roles_required("officer")
def run_tests():
    if not testrun.runner.start():
        return _error("the tests are already running", 409)
    return jsonify(testrun.runner.snapshot()), 202
