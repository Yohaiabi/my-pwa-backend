"""Flask extensions, created once here and attached to the app in app.py.

Route modules import them from this file, which keeps them free of any
import of app.py itself."""
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import config

bcrypt = Bcrypt()
jwt = JWTManager()

# Per-IP rate limits on the unauthenticated endpoints (brute force / mass signup).
limiter = Limiter(
    get_remote_address,
    storage_uri=config.RATELIMIT_STORAGE_URI,
    default_limits=[],
    headers_enabled=True,
)
