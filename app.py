import os
import psycopg2
import re
from flask import Flask, jsonify, request # Import 'request' to handle incoming data
from flask_cors import CORS
from dotenv import load_dotenv
from flask_bcrypt import Bcrypt # Import Bcrypt
from flask_jwt_extended import JWTManager, create_access_token, get_jwt_identity

# --- App Configuration ---
load_dotenv()
app = Flask(__name__)
CORS(app)

# Get the database connection string from the environment
DATABASE_URL = os.getenv('DATABASE_URL')

# --- Initialize Extensions ---
bcrypt = Bcrypt(app) # Initialize Bcrypt for password hashing
jwt = JWTManager(app) # Initialize JWT (we'll configure it more later)
# We need a 'JWT_SECRET_KEY' for JWT to work. Add it to your .env file.
# For now, we'll set a temporary one, but we MUST change it.
app.config['JWT_SECRET_KEY'] = 'temp-secret-key-please-change-me' # This is temporary

# --- Database Connection Function ---
def get_db_connection():
    """Establishes a connection to the database."""
    try:
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    except Exception as e:
        print(f"Error connecting to database: {e}")
        return None

# --- API Endpoints (Routes) ---
@app.route('/api/test')
def test_api():
    """A simple test endpoint to see if the server is running."""
    return jsonify({"message": "Hello from Flask Backend!"})

@app.route('/api/db-test')
def test_db_connection():
    """Tests the connection to the Neon database."""
    conn = get_db_connection()
    if conn:
        try:
            cur = conn.cursor()
            cur.execute('SELECT NOW();')
            db_time = cur.fetchone()[0]
            cur.close()
            conn.close()
            return jsonify({
                "message": "Database connection successful!",
                "database_time": db_time
            })
        except Exception as e:
            return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    else:
        return jsonify({"error": "Could not connect to the database."}), 500

# --- Authentication Endpoints ---
@app.route('/api/register', methods=['POST'])
def register_user():
    """Registers a new user."""
    # 1. Get data from the frontend (React)
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    # --- Email Validation ---
    # A simple regex to check basic email format
    email_regex = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-]{2,}$'
    if not re.match(email_regex, email):
        return jsonify({"error": "Invalid email format."}), 400

    # 2. Hash the password
    # We never store the plain text password
    password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    # 3. Save the new user to the database
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500
    
    try:
        cur = conn.cursor()
        # Use placeholders (%s) to prevent SQL injection
        cur.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s)",
            (email, password_hash)
        )
        conn.commit() # Commit the transaction to save the change
        cur.close()
        conn.close()
        
        return jsonify({"message": "User registered successfully!"}), 201
    
    except psycopg2.IntegrityError:
        # This error happens if the email is already taken (due to UNIQUE constraint)
        conn.rollback() # Rollback the failed transaction
        cur.close()
        conn.close()
        return jsonify({"error": "Email already exists."}), 409
    except Exception as e:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500

# --- NEW: Login Endpoint ---

@app.route('/api/login', methods=['POST'])
def login_user():
    """Logs in a user and returns an access token."""
    # 1. Get data from the frontend
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    # 2. Find the user in the database
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        # 3. Check if user exists and password is correct
        # user[0] = id, user[1] = email, user[2] = password_hash
        if user and bcrypt.check_password_hash(user[2], password):
            # 4. Create a JWT token (our "login pass")
            # We store the user's ID inside the token
            access_token = create_access_token(identity=user[0])
            return jsonify(access_token=access_token), 200
        else:
            # Invalid credentials
            return jsonify({"error": "Invalid email or password."}), 401

    except Exception as e:
        if conn:
            conn.close()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    
# --- Run the App ---
if __name__ == '__main__':
    app.run(debug=True, port=5000)