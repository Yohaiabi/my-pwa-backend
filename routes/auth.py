"""Registration, password login and Sign in with Google."""
import psycopg2
from flask import Blueprint, jsonify
from flask_jwt_extended import create_access_token
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

import config
from db import get_body, get_db_connection
from extensions import bcrypt, limiter
from validators import validate_email, validate_password

auth_bp = Blueprint("auth", __name__)


def token_response(user_id):
    return jsonify(access_token=create_access_token(identity=str(user_id))), 200


@auth_bp.route('/register', methods=['POST'])
@limiter.limit("5 per hour")
def register_user():
    data = get_body()
    email = validate_email(data.get('email'))
    password = validate_password(data.get('password'))
    password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO users (email, password_hash) VALUES (%s, %s)", (email, password_hash))
        conn.commit()
        return jsonify({"message": "User registered"}), 201
    except psycopg2.IntegrityError:
        return jsonify({"error": "Email exists"}), 409
    finally:
        cur.close()
        conn.close()


@auth_bp.route('/login', methods=['POST'])
@limiter.limit("10 per minute")
def login_user():
    data = get_body()
    email, password = data.get('email'), data.get('password')
    if not isinstance(email, str) or not isinstance(password, str) or not email or not password:
        return jsonify({"error": "Required fields missing"}), 400
    email = email.strip().lower()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Case-insensitive match so accounts created before emails were normalized still log in.
        cur.execute("SELECT id, password_hash FROM users WHERE LOWER(email) = %s", (email,))
        user = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if user and user[1] is None:
        return jsonify({"error": "This account signs in with Google."}), 401
    if user and bcrypt.check_password_hash(user[1], password):
        return token_response(user[0])
    return jsonify({"error": "Invalid credentials"}), 401


@auth_bp.route('/auth/google', methods=['POST'])
@limiter.limit("10 per minute")
def google_login():
    """Exchange a Google ID token (from the Sign in with Google button) for our JWT.

    Matches an existing account by Google id, else links an email/password
    account with the same (Google-verified) address, else creates one."""
    if not config.GOOGLE_CLIENT_ID:
        return jsonify({"error": "Google sign-in is not configured on the server."}), 503
    credential = get_body().get('credential')
    if not isinstance(credential, str) or not credential:
        return jsonify({"error": "Missing Google credential"}), 400
    try:
        info = google_id_token.verify_oauth2_token(credential, google_requests.Request(), config.GOOGLE_CLIENT_ID)
    except ValueError:
        return jsonify({"error": "Invalid Google credential"}), 401
    email = info.get('email')
    if not info.get('email_verified') or not isinstance(email, str) or not email:
        return jsonify({"error": "Google account has no verified email"}), 401
    sub, email = info['sub'], email.strip().lower()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id FROM users WHERE google_sub = %s", (sub,))
        row = cur.fetchone()
        if not row:
            cur.execute("UPDATE users SET google_sub = %s WHERE LOWER(email) = %s AND google_sub IS NULL RETURNING id", (sub, email))
            row = cur.fetchone()
        if not row:
            try:
                cur.execute("INSERT INTO users (email, google_sub) VALUES (%s, %s) RETURNING id", (email, sub))
            except psycopg2.IntegrityError:
                conn.rollback()
                return jsonify({"error": "This email is already linked to a different Google account."}), 409
            row = cur.fetchone()
        conn.commit()
    finally:
        cur.close()
        conn.close()
    return token_response(row[0])
