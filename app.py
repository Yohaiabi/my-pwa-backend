import os
import psycopg2
import re
from flask import Flask, jsonify, request # Import 'request' to handle incoming data
from flask_cors import CORS
from dotenv import load_dotenv
from flask_bcrypt import Bcrypt # Import Bcrypt
from flask_jwt_extended import JWTManager, create_access_token, get_jwt_identity, jwt_required

# --- App Configuration ---
load_dotenv()
app = Flask(__name__)
CORS(app)
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = 3600 # 1 Hour token

# Get the database connection string from the environment
DATABASE_URL = os.getenv('DATABASE_URL')

# --- Initialize Extensions ---
bcrypt = Bcrypt(app) # Initialize Bcrypt for password hashing
jwt = JWTManager(app) # Initialize JWT (we'll configure it more later)

# --- JWT Error Handlers for Debugging ---
@jwt.unauthorized_loader
def unauthorized_callback(error_string):
    # Log the specific reason for the 401 error
    print(f"JWT Unauthorized Error: {error_string}")
    # Return the standard 401 response
    return jsonify(msg="Missing or invalid token"), 401

@jwt.invalid_token_loader
def invalid_token_callback(error_string):
    # Log if the token format itself is bad
    print(f"JWT Invalid Token Error: {error_string}")
    return jsonify(msg="Invalid token format"), 422 # Standard suggests 422 for invalid token

@jwt.expired_token_loader
def expired_token_callback(jwt_header, jwt_payload):
    # Log if the token has expired
    print("JWT Expired Token Error")
    return jsonify(msg="Token has expired"), 401

# --- End JWT Error Handlers ---


# Load the JWT secret key from environment variable
app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY')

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
    # Get data from the frontend (React)
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    # --- Email Validation ---
    email_regex = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-]{2,}$'
    if not re.match(email_regex, email):
        return jsonify({"error": "Invalid email format."}), 400

    # Hash the password
    password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    # Save the new user to the database
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur
    try:
        cur = conn.cursor()
        # Use placeholders (%s) to prevent SQL injection
        cur.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s)",
            (email, password_hash)
        )
        conn.commit() # Commit the transaction to save the change

    except psycopg2.IntegrityError:
        # This error happens if the email is already taken (due to UNIQUE constraint)
        conn.rollback() # Rollback the failed transaction
        return jsonify({"error": "Email already exists."}), 409
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    finally:
         # Ensure resources are closed regardless of success or failure
        if cur:
             cur.close()
        if conn:
             conn.close()

    # Return success only if try block completed without error
    return jsonify({"message": "User registered successfully!"}), 201


# --- Login Endpoint ---
@app.route('/api/login', methods=['POST'])
def login_user():
    """Logs in a user and returns an access token."""
    # Get data from the frontend
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    # Find the user in the database
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    user = None # Initialize user
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cur.fetchone()

    except Exception as e:
        return jsonify({"error": f"An error occurred during DB query: {str(e)}"}), 500
    finally:
        # Ensure resources are closed after query
        if cur:
            cur.close()
        if conn:
            conn.close()

    # Check if user exists and password is correct AFTER closing DB connection
    if user and bcrypt.check_password_hash(user[2], password):
        # Create a JWT token ("login pass")
        access_token = create_access_token(identity=str(user[0])) # Convert ID to string and save it
        return jsonify(access_token=access_token), 200
    else:
        # Invalid credentials
        return jsonify({"error": "Invalid email or password."}), 401


# --- Exercises Endpoints ---
@app.route('/api/exercises', methods=['GET', 'POST'])
@jwt_required() # This decorator locks the endpoint
def handle_exercises():
    # Get the ID of the logged-in user from their token (already a string)
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    try:
        cur = conn.cursor()

        if request.method == 'POST':
            # --- Create a new exercise ---
            data = request.get_json()
            exercise_name = data.get('name')

            if not exercise_name:
                return jsonify({"error": "Exercise name is required."}), 400

            # Insert the new exercise linked to the user
            cur.execute(
                "INSERT INTO exercises (user_id, name) VALUES (%s, %s) RETURNING id",
                (current_user_id, exercise_name)
            )
            new_exercise_id = cur.fetchone()[0]
            conn.commit()

            return jsonify({
                "message": "Exercise added successfully!",
                "id": new_exercise_id,
                "name": exercise_name
            }), 201

        if request.method == 'GET':
            # --- Get all exercises for the logged-in user ---
            cur.execute(
                "SELECT id, name FROM exercises WHERE user_id = %s ORDER BY name",
                (current_user_id,)
            )
            exercises = cur.fetchall()

            # Convert list of tuples to list of dictionaries
            exercise_list = []
            for exercise in exercises:
                exercise_list.append({"id": exercise[0], "name": exercise[1]})

            return jsonify(exercise_list), 200

    except psycopg2.IntegrityError as e: # Catch specific IntegrityError for duplicate exercise name
         conn.rollback()
         # Check if the error is due to the unique constraint we added
         if 'unique_user_exercise_name' in str(e):
              return jsonify({"error": "An exercise with this name already exists for your account."}), 409 # 409 Conflict
         else:
              # Handle other potential IntegrityErrors if needed
              return jsonify({"error": f"Database integrity error: {str(e)}"}), 500

    except Exception as e:
        # General error handling
        conn.rollback()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    finally:
        # Ensure resources are closed regardless of path (GET/POST) or errors
        if cur:
             cur.close()
        if conn:
             conn.close()


# --- Delete Exercise Endpoint ---
@app.route('/api/exercises/<int:exercise_id>', methods=['DELETE'])
@jwt_required() # Protect this endpoint
def delete_exercise(exercise_id):
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    deleted_count = 0 # Track if deletion happened
    try:
        cur = conn.cursor()

        # Delete the exercise ONLY if it exists AND belongs to the current user
        cur.execute(
            "DELETE FROM exercises WHERE id = %s AND user_id = %s",
            (exercise_id, current_user_id)
        )
        deleted_count = cur.rowcount # Store the number of rows affected

        # Commit only if deletion was successful
        if deleted_count > 0:
            conn.commit()

    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"An error occurred during deletion: {str(e)}"}), 500
    finally:
         # Ensure resources are closed
        if cur:
            cur.close()
        if conn:
            conn.close()

    # Check if any row was actually deleted after closing resources
    if deleted_count == 0:
        # Return 404 if exercise not found or doesn't belong to user
        return jsonify({"error": "Exercise not found or you don't have permission."}), 404
    else:
        return jsonify({"message": "Exercise deleted successfully."}), 200

# --- Workout Plan Endpoints ---
# Add Workout Plan 
@app.route('/api/workout_plans', methods=['GET', 'POST'])
@jwt_required() # Protect this endpoint
def handle_workout_plans():
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    try:
        cur = conn.cursor()

        if request.method == 'POST':
            # --- Create a new workout plan ---
            data = request.get_json()
            plan_name = data.get('name')

            if not plan_name:
                return jsonify({"error": "Plan name is required."}), 400

            # Insert the new workout plan
            cur.execute(
                "INSERT INTO workout_plans (user_id, name) VALUES (%s, %s) RETURNING id",
                (current_user_id, plan_name)
            )
            new_plan_id = cur.fetchone()[0]
            conn.commit()

            return jsonify({
                "message": "Workout plan created successfully!",
                "id": new_plan_id,
                "name": plan_name
            }), 201

        if request.method == 'GET':
            # --- Get all workout plans for the logged-in user ---
            cur.execute(
                "SELECT id, name FROM workout_plans WHERE user_id = %s ORDER BY created_at",
                (current_user_id,)
            )
            plans = cur.fetchall()

            # Convert list of tuples to list of dictionaries
            plan_list = []
            for plan in plans:
                plan_list.append({"id": plan[0], "name": plan[1]})
            
            return jsonify(plan_list), 200

    except psycopg2.IntegrityError: # Catch specific IntegrityError for duplicate plan name
        conn.rollback()
        # This is triggered by the UNIQUE(user_id, name) constraint
        return jsonify({"error": "A workout plan with this name already exists."}), 409 # 409 Conflict
    
    except Exception as e:
        # General error handling
        conn.rollback()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    
    finally:
        # Ensure resources are closed
        if cur:
            cur.close()
        if conn:
            conn.close()

# --- Get Single Workout Plan Details ---
@app.route('/api/workout_plans/<int:plan_id>', methods=['GET'])
@jwt_required() # Protect this endpoint
def get_workout_plan_details(plan_id):
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    try:
        cur = conn.cursor()

        # Fetch the plan details, ensuring it belongs to the current user
        cur.execute(
            "SELECT id, name FROM workout_plans WHERE id = %s AND user_id = %s",
            (plan_id, current_user_id)
        )
        plan = cur.fetchone()
        
        if not plan:
            # If plan is None, it either doesn't exist or doesn't belong to the user
            return jsonify({"error": "Plan not found or you don't have permission."}), 404

        # Convert tuple to dictionary
        plan_details = {"id": plan[0], "name": plan[1]}
        
        return jsonify(plan_details), 200

    except Exception as e:
        # General error handling
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    
    finally:
        # Ensure resources are closed
        if cur:
            cur.close()
        if conn:
            conn.close()

# Delete Workout Plan 
@app.route('/api/workout_plans/<int:plan_id>', methods=['DELETE'])
@jwt_required() # Protect this endpoint
def delete_workout_plan(plan_id):
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None # Initialize cur to None
    deleted_count = 0 # Track if deletion happened
    try:
        cur = conn.cursor()

        '''Delete the plan ONLY if it exists AND belongs to the current user
           Cascade delete in the DB will also remove its entries from workout_plan_exercises'''
        cur.execute(
            "DELETE FROM workout_plans WHERE id = %s AND user_id = %s",
            (plan_id, current_user_id)
        )
        deleted_count = cur.rowcount # Store the number of rows affected

        # Commit only if deletion was successful
        if deleted_count > 0:
            conn.commit()

    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"An error occurred during deletion: {str(e)}"}), 500
    finally:
        # Ensure resources are closed
        if cur:
            cur.close()
        if conn:
            conn.close()

    # Check if any row was actually deleted after closing resources
    if deleted_count == 0:
        # Return 404 if plan not found or doesn't belong to user
        return jsonify({"error": "Plan not found or you don't have permission."}), 404
    else:
        return jsonify({"message": "Workout plan deleted successfully."}), 200

# --- Workout Plan Exercises (Junction) Endpoints ---
@app.route('/api/workout_plans/<int:plan_id>/exercises', methods=['GET', 'POST'])
@jwt_required()
def handle_plan_exercises(plan_id):
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None
    try:
        cur = conn.cursor()

        # 1. Verify the plan belongs to the user
        cur.execute(
            "SELECT id FROM workout_plans WHERE id = %s AND user_id = %s",
            (plan_id, current_user_id)
        )
        if not cur.fetchone():
            return jsonify({"error": "Plan not found or access denied."}), 404

        # --- GET: Fetch all active exercises in this plan ---
        if request.method == 'GET':
            sql = """
                SELECT e.id, e.name, wpe.sets, wpe.reps, wpe.weight
                FROM exercises e
                JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id
                WHERE wpe.plan_id = %s AND wpe.is_active = TRUE
                ORDER BY e.name
            """
            cur.execute(sql, (plan_id,))
            exercises = cur.fetchall()

            exercise_list = []
            for ex in exercises:
                exercise_list.append({
                    "id": ex[0], 
                    "name": ex[1],
                    "sets": ex[2] or 0,
                    "reps": ex[3] or 0,
                    "weight": float(ex[4]) if ex[4] is not None else 0
                })
            
            return jsonify(exercise_list), 200

        # --- POST: Add an exercise to this plan ---
        if request.method == 'POST':
            data = request.get_json()
            exercise_name = data.get('name')

            if not exercise_name:
                return jsonify({"error": "Exercise name is required."}), 400

            # Step A: Find the exercise ID if it exists in global library, or create it
            cur.execute(
                "SELECT id FROM exercises WHERE user_id = %s AND name = %s",
                (current_user_id, exercise_name)
            )
            existing_exercise = cur.fetchone()

            if existing_exercise:
                exercise_id = existing_exercise[0]
            else:
                cur.execute(
                    "INSERT INTO exercises (user_id, name) VALUES (%s, %s) RETURNING id",
                    (current_user_id, exercise_name)
                )
                exercise_id = cur.fetchone()[0]

            # Step B: Link the exercise or revive it if it was soft-deleted
            cur.execute(
                "SELECT is_active FROM workout_plan_exercises WHERE plan_id = %s AND exercise_id = %s",
                (plan_id, exercise_id)
            )
            junction_row = cur.fetchone()

            if junction_row:
                is_active = junction_row[0]
                if is_active:
                    return jsonify({"error": "This exercise is already in the plan."}), 409
                else:
                    # Revive the soft-deleted exercise (keeps old stats/notes)
                    cur.execute(
                        "UPDATE workout_plan_exercises SET is_active = TRUE WHERE plan_id = %s AND exercise_id = %s",
                        (plan_id, exercise_id)
                    )
            else:
                # Insert fresh link
                cur.execute(
                    "INSERT INTO workout_plan_exercises (plan_id, exercise_id) VALUES (%s, %s)",
                    (plan_id, exercise_id)
                )

            conn.commit()

            return jsonify({
                "message": "Exercise added to plan successfully!",
                "id": exercise_id,
                "name": exercise_name
            }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# --- Single Exercise Details inside a Plan (GET, PUT, DELETE) ---
@app.route('/api/workout_plans/<int:plan_id>/exercises/<int:exercise_id>', methods=['GET', 'PUT', 'DELETE'])
@jwt_required()
def handle_single_plan_exercise(plan_id, exercise_id):
    # Get the ID of the logged-in user
    current_user_id = get_jwt_identity()

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed."}), 500

    cur = None
    try:
        cur = conn.cursor()

        # 1. Verify plan ownership first
        cur.execute(
            "SELECT id FROM workout_plans WHERE id = %s AND user_id = %s",
            (plan_id, current_user_id)
        )
        if not cur.fetchone():
             return jsonify({"error": "Plan not found or access denied."}), 404

        # --- GET: Fetch specific active exercise details ---
        if request.method == 'GET':
            sql = """
                SELECT e.name, wpe.video_url, wpe.notes, wpe.sets, wpe.reps, wpe.weight
                FROM exercises e
                JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id
                WHERE wpe.plan_id = %s AND wpe.exercise_id = %s AND e.user_id = %s AND wpe.is_active = TRUE
            """
            cur.execute(sql, (plan_id, exercise_id, current_user_id))
            row = cur.fetchone()

            if not row:
                return jsonify({"error": "Exercise not found in this plan."}), 404

            return jsonify({
                "name": row[0],
                "video_url": row[1] or "",
                "notes": row[2] or "",
                "sets": row[3] or 0,
                "reps": row[4] or 0,
                "weight": float(row[5]) if row[5] is not None else 0
            }), 200

        # --- PUT: Update specific exercise details (only in junction table) ---
        elif request.method == 'PUT':
            data = request.get_json()
            video_url = data.get('video_url', '')
            notes = data.get('notes', '')
            sets = data.get('sets', 0)
            reps = data.get('reps', 0)
            weight = data.get('weight', 0)

            # Update specific plan info (sets, reps, weight, video_url, notes)
            cur.execute(
                "UPDATE workout_plan_exercises SET sets = %s, reps = %s, weight = %s, video_url = %s, notes = %s WHERE plan_id = %s AND exercise_id = %s",
                (sets, reps, weight, video_url, notes, plan_id, exercise_id)
            )

            conn.commit()
            return jsonify({"message": "Exercise details updated successfully."}), 200

        # --- DELETE: Soft delete exercise from plan ---
        elif request.method == 'DELETE':
            # This does NOT delete the row, it just hides it by setting is_active to FALSE
            cur.execute(
                "UPDATE workout_plan_exercises SET is_active = FALSE WHERE plan_id = %s AND exercise_id = %s",
                (plan_id, exercise_id)
            )
            deleted_count = cur.rowcount

            if deleted_count > 0:
                conn.commit()
                return jsonify({"message": "Exercise removed from plan."}), 200
            else:
                return jsonify({"error": "Exercise not found in this plan."}), 404

    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"An error occurred: {str(e)}"}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()
    
# --- Run the App ---
if __name__ == '__main__':
    app.run(debug=True, port=5000)