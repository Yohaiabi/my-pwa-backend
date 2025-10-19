import os
import psycopg2
from flask import Flask, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# --- App Configuration ---
app = Flask(__name__)

"""
Enable CORS (Cross-Origin Resource Sharing)
In order to make requests to this Flask server.
"""
CORS(app)

# Get the database connection string from the environment
DATABASE_URL = os.getenv('DATABASE_URL')

# --- Database Connection Function ---
def get_db_connection():
    # Establishes a connection to the database.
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
            # Create a cursor object
            cur = conn.cursor()
            
            # Execute a simple query to get the current time from Postgres
            cur.execute('SELECT NOW();')
            
            # Fetch the result
            db_time = cur.fetchone()[0]
            
            # Close communication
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

# --- Run the App ---
if __name__ == '__main__':
    # Runs the Flask app
    # debug=True --> restart automatically when you save changes
    app.run(debug=True, port=5000)