"""Shared test setup.

The tests need a real PostgreSQL database, because the API talks to it with
plain SQL. They never use the DATABASE_URL from .env: the database comes from
TEST_DATABASE_URL (CI sets it to a throwaway Postgres service), or, when that
is not set, from a temporary local server started with the optional
`pgserver` package. The schema is created from schema.sql, and every test
starts with empty tables.
"""
import os
import pathlib
import shutil
import sys
import tempfile

import psycopg2
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TABLES = "workout_plan_exercises, exercises, workout_plans, users"


def _start_database():
    """Return (url, cleanup) for the database the tests may write to."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url, lambda: None
    try:
        import pgserver
    except ImportError:
        pytest.exit(
            "No test database. Set TEST_DATABASE_URL to an empty PostgreSQL "
            "database, or run: pip install -r requirements-dev.txt",
            returncode=2,
        )
    data_dir = tempfile.mkdtemp(prefix="chalk_test_pg_")
    server = pgserver.get_server(data_dir, cleanup_mode="stop")

    def cleanup():
        server.cleanup()
        shutil.rmtree(data_dir, ignore_errors=True)

    return server.get_uri(), cleanup


@pytest.fixture(scope="session")
def database_url():
    url, cleanup = _start_database()
    conn = psycopg2.connect(url)
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {TABLES} CASCADE")
            cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    yield url
    cleanup()


@pytest.fixture(scope="session")
def flask_app(database_url):
    # Set before the import: load_dotenv() does not override existing variables,
    # so the real DATABASE_URL in .env can never reach the tests.
    os.environ["DATABASE_URL"] = database_url
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"
    os.environ["GOOGLE_CLIENT_ID"] = "test-client-id.apps.googleusercontent.com"
    import config
    from app import app
    from extensions import limiter

    assert config.DATABASE_URL == database_url, "tests must not use the real database"
    app.config.update(TESTING=True)
    # The per-IP limits would trip after a few tests; one test turns them back on.
    limiter.enabled = False
    return app


@pytest.fixture(autouse=True)
def clean_tables(request):
    """Empty every table before each test that touches the API."""
    if "flask_app" not in request.fixturenames:
        yield
        return
    url = request.getfixturevalue("database_url")
    conn = psycopg2.connect(url)
    try:
        with conn.cursor() as cur:
            cur.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
        conn.commit()
    finally:
        conn.close()
    yield


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def db(database_url):
    """Direct connection, for checking what the API left in the tables."""
    conn = psycopg2.connect(database_url)
    conn.autocommit = True
    yield conn
    conn.close()


PASSWORD = "training123"


@pytest.fixture
def make_user(client):
    """Register an account and return the Authorization headers for it."""

    def _make(email="lifter@example.com"):
        assert client.post("/api/register", json={"email": email, "password": PASSWORD}).status_code == 201
        token = client.post("/api/login", json={"email": email, "password": PASSWORD}).get_json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _make


@pytest.fixture
def auth(make_user):
    return make_user()


@pytest.fixture
def other_auth(make_user):
    return make_user("someone-else@example.com")


@pytest.fixture
def plan_id(client, auth):
    return client.post("/api/workout_plans", json={"name": "Push Day"}, headers=auth).get_json()["id"]
