"""API routes, one Blueprint per area. All of them live under /api."""
from routes.auth import auth_bp
from routes.exercises import exercises_bp
from routes.health import health_bp
from routes.plans import plans_bp

ALL_BLUEPRINTS = (health_bp, auth_bp, plans_bp, exercises_bp)
