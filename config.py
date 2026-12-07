"""Settings read from the environment (a local .env file is loaded first)."""
import os

from dotenv import load_dotenv

load_dotenv()

# Fail fast: a missing secret would let flask-jwt-extended sign tokens with
# an empty key, and a missing DB URL would only surface as 500s per request.
JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')
DATABASE_URL = os.getenv('DATABASE_URL')
if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY environment variable is not set")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set")

# 7 days: a personal app on one phone; re-login every hour was the top complaint.
JWT_ACCESS_TOKEN_EXPIRES = 7 * 24 * 3600

# Browser origins allowed to call the API. Override with a comma-separated
# CORS_ORIGINS env var (e.g. to add a Vercel preview deployment).
DEFAULT_CORS_ORIGINS = "https://my-pwa-frontend.vercel.app,http://localhost:5173"
CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', DEFAULT_CORS_ORIGINS).split(',') if o.strip()]

# Google sign-in is optional: without a client id the endpoint answers 503 and
# the frontend hides the button. The value is the OAuth "Web application"
# client id from Google Cloud Console (no secret is needed: the frontend gets
# an ID token from Google and the server only verifies its signature/audience).
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID')

# In-memory storage is per gunicorn worker, which is fine at this scale; set
# RATELIMIT_STORAGE_URI to a Redis URL if the service ever runs more workers.
RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
