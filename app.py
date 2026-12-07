"""Chalk API. Entry point for gunicorn (`gunicorn app:app`) and local runs.

    config.py       settings from the environment
    extensions.py   bcrypt, JWT, rate limiter
    db.py           database connection and request helpers
    errors.py       JSON error responses
    validators.py   input validation rules
    routes/         one Blueprint per area: health, auth, plans, exercises
"""
import logging
import os

from flask import Flask
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

import config
from errors import register_error_handlers
from extensions import bcrypt, jwt, limiter
from routes import ALL_BLUEPRINTS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app():
    app = Flask(__name__)
    # Render (and Cloudflare in front of it) terminate TLS and forward the client
    # IP in X-Forwarded-For; trust one hop so rate limits key on the real client.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.config['JWT_SECRET_KEY'] = config.JWT_SECRET_KEY
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = config.JWT_ACCESS_TOKEN_EXPIRES

    CORS(app, origins=config.CORS_ORIGINS)
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)

    register_error_handlers(app)
    for blueprint in ALL_BLUEPRINTS:
        app.register_blueprint(blueprint, url_prefix="/api" + (blueprint.url_prefix or ""))
    return app


app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    # Never default to debug: the Werkzeug debugger allows remote code execution.
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
