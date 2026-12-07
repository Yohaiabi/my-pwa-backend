import logging
import os
import psycopg2
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from flask_cors import CORS
from dotenv import load_dotenv
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager, create_access_token, get_jwt_identity, jwt_required
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_requests
from werkzeug.middleware.proxy_fix import ProxyFix
from validators import (
    ValidationError, validate_email, validate_password, validate_name,
    validate_int, validate_number, validate_url, validate_text, validate_id_list,
    validate_weight_unit,
    SETS_MAX, REPS_MAX, WEIGHT_MAX,
)

# --- App Configuration ---
load_dotenv()

# Fail fast: a missing secret would let flask-jwt-extended sign tokens with
# an empty key, and a missing DB URL would only surface as 500s per request.
JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')
DATABASE_URL = os.getenv('DATABASE_URL')
if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY environment variable is not set")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set")

# Browser origins allowed to call the API. Override with a comma-separated
# CORS_ORIGINS env var (e.g. to add a Vercel preview deployment).
DEFAULT_CORS_ORIGINS = "https://my-pwa-frontend.vercel.app,http://localhost:5173"
CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', DEFAULT_CORS_ORIGINS).split(',') if o.strip()]

# Google sign-in is optional: without a client id the endpoint answers 503 and
# the frontend hides the button. The value is the OAuth "Web application"
# client id from Google Cloud Console (no secret is needed: the frontend gets
# an ID token from Google and the server only verifies its signature/audience).
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID')

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("liftlog")

app = Flask(__name__)
# Render (and Cloudflare in front of it) terminate TLS and forward the client
# IP in X-Forwarded-For; trust one hop so rate limits key on the real client.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
CORS(app, origins=CORS_ORIGINS)

# Per-IP rate limits on the unauthenticated endpoints (brute force / mass signup).
# In-memory storage is per gunicorn worker, which is fine at this scale; swap
# RATELIMIT_STORAGE_URI for a Redis URL if the service ever runs more workers.
limiter = Limiter(
    get_remote_address,
    app=app,
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
    default_limits=[],
    headers_enabled=True,
)

# Set JWT config before initializing JWTManager
app.config['JWT_SECRET_KEY'] = JWT_SECRET_KEY
# 7 days: a personal app on one phone; re-login every hour was the top complaint.
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = 7 * 24 * 3600
bcrypt = Bcrypt(app)
jwt = JWTManager(app)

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

def get_db_connection():
    """Open a connection. Raises on failure so the global error handler
    returns a clean 503 instead of an AttributeError from conn.cursor()."""
    return psycopg2.connect(DATABASE_URL, connect_timeout=10)

def top_order_index(cur, plan_id):
    """Position for a newly added (or revived) exercise: above the current first one.

    The default list order is newest first; manual drag-and-drop reassigns
    order_index from 0, so a negative value here is harmless."""
    cur.execute("SELECT COALESCE(MIN(order_index), 1) - 1 FROM workout_plan_exercises WHERE plan_id = %s AND is_active = TRUE", (plan_id,))
    return cur.fetchone()[0]

def get_body():
    """Request JSON as a dict. Never raises or returns None for a missing,
    malformed or non-object body, so handlers can call .get() safely."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

# --- Error handling ---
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

# --- Health & Authentication Endpoints ---
@app.route('/api/health')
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

@app.route('/api/register', methods=['POST'])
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

@app.route('/api/login', methods=['POST'])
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
        cur.execute("SELECT * FROM users WHERE LOWER(email) = %s", (email,))
        user = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if user and user[2] is None:
        return jsonify({"error": "This account signs in with Google."}), 401
    if user and bcrypt.check_password_hash(user[2], password):
        return jsonify(access_token=create_access_token(identity=str(user[0]))), 200
    return jsonify({"error": "Invalid credentials"}), 401

@app.route('/api/auth/google', methods=['POST'])
@limiter.limit("10 per minute")
def google_login():
    """Exchange a Google ID token (from the Sign in with Google button) for our JWT.

    Matches an existing account by Google id, else links an email/password
    account with the same (Google-verified) address, else creates one."""
    if not GOOGLE_CLIENT_ID:
        return jsonify({"error": "Google sign-in is not configured on the server."}), 503
    credential = get_body().get('credential')
    if not isinstance(credential, str) or not credential:
        return jsonify({"error": "Missing Google credential"}), 400
    try:
        info = google_id_token.verify_oauth2_token(credential, google_requests.Request(), GOOGLE_CLIENT_ID)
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
    return jsonify(access_token=create_access_token(identity=str(row[0]))), 200

# --- Workout Plan Endpoints ---
@app.route('/api/workout_plans', methods=['GET', 'POST', 'DELETE'])
@jwt_required()
def handle_workout_plans():
    current_user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    
    try:
        if request.method == 'POST':
            plan_name = validate_name(get_body().get('name'), "Plan name")
            try:
                cur.execute("INSERT INTO workout_plans (user_id, name) VALUES (%s, %s) RETURNING id", (current_user_id, plan_name))
            except psycopg2.IntegrityError:
                conn.rollback()
                return jsonify({"error": "You already have a plan with this name."}), 409
            new_id = cur.fetchone()[0]
            conn.commit()
            return jsonify({"id": new_id, "name": plan_name}), 201

        if request.method == 'GET':
            cur.execute("SELECT id, name FROM workout_plans WHERE user_id = %s ORDER BY created_at", (current_user_id,))
            plans = [{"id": r[0], "name": r[1]} for r in cur.fetchall()]
            return jsonify(plans), 200

        if request.method == 'DELETE':
            cur.execute("DELETE FROM workout_plans WHERE user_id = %s", (current_user_id,))
            conn.commit()
            return jsonify({"message": "All plans deleted successfully"}), 200

    finally:
        cur.close()
        conn.close()

@app.route('/api/workout_plans/<int:plan_id>', methods=['GET', 'DELETE'])
@jwt_required()
def single_workout_plan(plan_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'GET':
            cur.execute("SELECT id, name FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
            plan = cur.fetchone()
            return jsonify({"id": plan[0], "name": plan[1]}) if plan else (jsonify({"error": "Not found"}), 404)
        
        if request.method == 'DELETE':
            cur.execute("DELETE FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
            conn.commit()
            return jsonify({"message": "Plan deleted"}), 200
    finally:
        cur.close()
        conn.close()

# --- Workout Plan Exercises (Junction) Endpoints ---
@app.route('/api/workout_plans/<int:plan_id>/exercises', methods=['GET', 'POST', 'DELETE'])
@jwt_required()
def handle_plan_exercises(plan_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
        if not cur.fetchone(): 
            return jsonify({"error": "Access denied"}), 404

        if request.method == 'GET':
            # Fetch exercises ordered by order_index
            sql = """
                SELECT e.id, e.name, wpe.sets, wpe.reps, wpe.weight, wpe.weight_unit
                FROM exercises e 
                JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id 
                WHERE wpe.plan_id = %s AND wpe.is_active = TRUE
                ORDER BY wpe.order_index ASC, wpe.added_at DESC, wpe.id DESC
            """
            cur.execute(sql, (plan_id,))
            return jsonify([{"id":r[0],"name":r[1],"sets":r[2],"reps":r[3],"weight":float(r[4]) if r[4] else 0,"weight_unit":r[5]} for r in cur.fetchall()]), 200

        if request.method == 'POST':
            name = validate_name(get_body().get('name'), "Exercise name")

            cur.execute("SELECT id FROM exercises WHERE user_id = %s AND name = %s", (user_id, name))
            ex = cur.fetchone()
            ex_id = ex[0] if ex else None
            
            if not ex_id:
                cur.execute("INSERT INTO exercises (user_id, name) VALUES (%s, %s) RETURNING id", (user_id, name))
                ex_id = cur.fetchone()[0]
            
            cur.execute("SELECT is_active FROM workout_plan_exercises WHERE plan_id = %s AND exercise_id = %s", (plan_id, ex_id))
            row = cur.fetchone()

            if row:
                is_active = row[0]
                if is_active:
                    return jsonify({"error": "This exercise is already in the plan."}), 409
                else:
                    # Revive soft-deleted exercise: keeps its sets/reps/weight/notes
                    # (a feature: "remembered history"), but goes to the top like a new one.
                    cur.execute(
                        "UPDATE workout_plan_exercises SET is_active = TRUE, added_at = now(), order_index = %s "
                        "WHERE plan_id = %s AND exercise_id = %s",
                        (top_order_index(cur, plan_id), plan_id, ex_id))
            else:
                cur.execute(
                    "INSERT INTO workout_plan_exercises (plan_id, exercise_id, order_index) VALUES (%s, %s, %s)",
                    (plan_id, ex_id, top_order_index(cur, plan_id)))
            
            conn.commit()

            # Fetch record for UI sync
            cur.execute("SELECT e.id, e.name, wpe.sets, wpe.reps, wpe.weight, wpe.weight_unit FROM exercises e JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id WHERE wpe.plan_id = %s AND wpe.exercise_id = %s", (plan_id, ex_id))
            row = cur.fetchone()
            return jsonify({"id": row[0], "name": row[1], "sets": row[2] or 0, "reps": row[3] or 0, "weight": float(row[4]) if row[4] else 0, "weight_unit": row[5]}), 201

        if request.method == 'DELETE':
            cur.execute("UPDATE workout_plan_exercises SET is_active = FALSE WHERE plan_id = %s", (plan_id,))
            conn.commit()
            return jsonify({"message": "All exercises removed from plan"}), 200

    finally:
        cur.close()
        conn.close()

# --- Reorder Exercises Endpoint ---
@app.route('/api/workout_plans/<int:plan_id>/exercises/reorder', methods=['PUT'])
@jwt_required()
def reorder_exercises(plan_id):
    user_id = get_jwt_identity()
    exercise_ids = validate_id_list(get_body().get('exercise_ids'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Verify ownership
        cur.execute("SELECT id FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
        if not cur.fetchone(): 
            return jsonify({"error": "Access denied"}), 404

        # Update order_index for each exercise
        for index, ex_id in enumerate(exercise_ids):
            cur.execute(
                "UPDATE workout_plan_exercises SET order_index = %s WHERE plan_id = %s AND exercise_id = %s AND is_active = TRUE",
                (index, plan_id, ex_id)
            )
        
        conn.commit()
        return jsonify({"message": "Order updated"}), 200
    finally:
        cur.close()
        conn.close()

# --- Single Exercise Operations ---
@app.route('/api/workout_plans/<int:plan_id>/exercises/<int:exercise_id>', methods=['GET', 'PUT', 'DELETE'])
@jwt_required()
def handle_single_exercise(plan_id, exercise_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Ownership check: the plan must belong to the caller, otherwise PUT/DELETE
        # could modify another user's plan by guessing sequential IDs.
        cur.execute("SELECT id FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
        if not cur.fetchone():
            return jsonify({"error": "Access denied"}), 404

        if request.method == 'GET':
            sql = "SELECT e.name, wpe.video_url, wpe.notes, wpe.sets, wpe.reps, wpe.weight, wpe.weight_unit FROM exercises e JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id WHERE wpe.plan_id = %s AND wpe.exercise_id = %s AND e.user_id = %s AND wpe.is_active = TRUE"
            cur.execute(sql, (plan_id, exercise_id, user_id))
            r = cur.fetchone()
            return jsonify({"name":r[0],"video_url":r[1] or "","notes":r[2] or "","sets":r[3],"reps":r[4],"weight":float(r[5]) if r[5] else 0,"weight_unit":r[6]}) if r else (jsonify({"error":"Not found"}), 404)
        
        if request.method == 'PUT':
            d = get_body()
            sets = validate_int(d.get('sets'), "Sets", 0, SETS_MAX)
            reps = validate_int(d.get('reps'), "Reps", 0, REPS_MAX)
            weight = validate_number(d.get('weight'), "Weight", 0, WEIGHT_MAX)
            video_url = validate_url(d.get('video_url'))
            notes = validate_text(d.get('notes'))
            # Unit is optional so clients that predate it keep the stored one.
            weight_unit = validate_weight_unit(d.get('weight_unit'))
            cur.execute("UPDATE workout_plan_exercises SET sets=%s, reps=%s, weight=%s, weight_unit=COALESCE(%s, weight_unit), video_url=%s, notes=%s WHERE plan_id=%s AND exercise_id=%s", (sets, reps, weight, weight_unit, video_url, notes, plan_id, exercise_id))
            conn.commit()
            return jsonify({"message": "Updated"}), 200

        if request.method == 'DELETE':
            cur.execute("UPDATE workout_plan_exercises SET is_active = FALSE WHERE plan_id = %s AND exercise_id = %s", (plan_id, exercise_id))
            conn.commit()
            return jsonify({"message": "Removed"}), 200
    finally:
        cur.close()
        conn.close()
    
# --- Run the App ---
if __name__ == '__main__':
    # Use PORT from env or default to 5000
    port = int(os.environ.get("PORT", 5000))
    # Never default to debug: the Werkzeug debugger allows remote code execution.
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")