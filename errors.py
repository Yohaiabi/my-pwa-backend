"""Every error leaves the API as JSON: {"error": "..."}."""
import logging

import psycopg2
from flask import jsonify, request
from werkzeug.exceptions import HTTPException

from extensions import jwt
from validators import ValidationError

log = logging.getLogger("chalk")


# flask-jwt-extended answers 422 for a token it cannot decode (malformed or
# tampered). To the client that is the same as an expired one: not logged in.
@jwt.invalid_token_loader
def handle_invalid_token(reason):
    return jsonify({"error": "Invalid token"}), 401


@jwt.expired_token_loader
def handle_expired_token(jwt_header, jwt_payload):
    return jsonify({"error": "Token expired"}), 401


@jwt.unauthorized_loader
def handle_missing_token(reason):
    return jsonify({"error": "Authorization required"}), 401


def register_error_handlers(app):
    @app.errorhandler(ValidationError)
    def handle_validation_error(e):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(429)
    def handle_rate_limited(e):
        # Flask-Limiter adds Retry-After / X-RateLimit-* headers to the response itself.
        return jsonify({"error": "Too many attempts. Please try again later."}), 429

    @app.errorhandler(HTTPException)
    def handle_http_error(e):
        # Keep Flask's semantics (404, 405, ...) but answer in JSON like every other route.
        return jsonify({"error": e.description}), e.code

    @app.errorhandler(psycopg2.OperationalError)
    def handle_db_unavailable(e):
        log.error("Database unavailable: %s", e)
        return jsonify({"error": "Database unavailable"}), 503

    @app.errorhandler(Exception)
    def handle_unexpected_error(e):
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return jsonify({"error": "Internal server error"}), 500
