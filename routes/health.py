import logging

from flask import Blueprint, jsonify

from db import get_db_connection

log = logging.getLogger("chalk")
health_bp = Blueprint("health", __name__)


@health_bp.route('/health')
def health():
    """Liveness + DB check. Point Render's health check and any keep-alive ping here:
    a 200 means both the web process and the database answered."""
    try:
        conn = get_db_connection()
    except Exception as e:
        log.error("Health check: database unreachable: %s", e)
        return jsonify({"status": "error", "db": "unreachable"}), 503
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
        cur.close()
        return jsonify({"status": "ok", "db": "ok"}), 200
    except Exception as e:
        log.error("Health check: query failed: %s", e)
        return jsonify({"status": "error", "db": "query_failed"}), 503
    finally:
        conn.close()
