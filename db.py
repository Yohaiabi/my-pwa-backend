"""Database access and small request helpers shared by the routes."""
import psycopg2
from flask import jsonify, request

import config


def get_db_connection():
    """Open a connection. Raises on failure so the global error handler
    returns a clean 503 instead of an AttributeError from conn.cursor()."""
    return psycopg2.connect(config.DATABASE_URL, connect_timeout=10)


def get_body():
    """Request JSON as a dict. Never raises or returns None for a missing,
    malformed or non-object body, so handlers can call .get() safely."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def owns_plan(cur, plan_id, user_id):
    """True if the plan belongs to the user. Every exercise route checks this
    first, otherwise a caller could reach another user's plan by guessing
    sequential IDs."""
    cur.execute("SELECT id FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
    return cur.fetchone() is not None


def access_denied():
    # 404 rather than 403: do not reveal that the plan exists.
    return jsonify({"error": "Access denied"}), 404
