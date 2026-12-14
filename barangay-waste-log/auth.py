"""Login helpers: password hashing and role checks for the API."""
from contextlib import closing
from functools import wraps

from flask import jsonify, session
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_connection

ROLES = ("officer", "collector", "enro")


def hash_password(password):
    return generate_password_hash(password, method="pbkdf2:sha256:200000")


def verify_password(password_hash, password):
    return check_password_hash(password_hash, password)


def add_user(db_path, username, full_name, role, password):
    """Create one user (used by tests and tools; the seed hashes once for speed)."""
    if role not in ROLES:
        raise ValueError(f"unknown role: {role}")
    with closing(get_connection(db_path)) as conn:
        conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash) VALUES (?, ?, ?, ?)",
            (username, full_name, role, hash_password(password)))
        conn.commit()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "login required"}), 401
        return view(*args, **kwargs)
    return wrapper


def roles_required(*allowed):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return jsonify({"error": "login required"}), 401
            if session.get("role") not in allowed:
                return jsonify({"error": "your role is not allowed to do this"}), 403
            return view(*args, **kwargs)
        return wrapper
    return decorator
