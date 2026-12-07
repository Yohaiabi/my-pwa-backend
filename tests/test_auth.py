"""Registration, login, Google sign-in and token handling."""
import pytest

from conftest import PASSWORD

EMAIL = "lifter@example.com"


def register(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/register", json={"email": email, "password": password})


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/login", json={"email": email, "password": password})


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json() == {"status": "ok", "db": "ok"}


def test_unknown_route_answers_json(client):
    res = client.get("/api/nope")
    assert res.status_code == 404
    assert "error" in res.get_json()


def test_register_then_login(client):
    assert register(client).status_code == 201
    res = login(client)
    assert res.status_code == 200
    assert res.get_json()["access_token"]


def test_password_is_stored_hashed(client, db):
    register(client)
    with db.cursor() as cur:
        cur.execute("SELECT password_hash FROM users WHERE email = %s", (EMAIL,))
        stored = cur.fetchone()[0]
    assert stored != PASSWORD
    assert stored.startswith("$2")


def test_register_same_email_twice(client):
    register(client)
    res = register(client, email="  LIFTER@example.com ")
    assert res.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"email": EMAIL},
        {"email": "not-an-email", "password": PASSWORD},
        {"email": EMAIL, "password": "short1"},
        {"email": EMAIL, "password": "nonumbershere"},
    ],
)
def test_register_rejects_bad_input(client, body):
    res = client.post("/api/register", json=body)
    assert res.status_code == 400
    assert res.get_json()["error"]


def test_register_survives_a_body_that_is_not_json(client):
    res = client.post("/api/register", data="hello", content_type="text/plain")
    assert res.status_code == 400


def test_login_ignores_email_case(client):
    register(client)
    assert login(client, email="Lifter@Example.com").status_code == 200


def test_login_wrong_password(client):
    register(client)
    res = login(client, password="wrongpass1")
    assert res.status_code == 401
    assert "access_token" not in res.get_json()


def test_login_unknown_email(client):
    assert login(client).status_code == 401


def test_login_missing_fields(client):
    assert client.post("/api/login", json={"email": EMAIL}).status_code == 400


def test_protected_route_needs_a_token(client):
    assert client.get("/api/workout_plans").status_code == 401


def test_malformed_token_is_401_not_422(client):
    res = client.get("/api/workout_plans", headers={"Authorization": "Bearer not.a.token"})
    assert res.status_code == 401


def test_login_is_rate_limited(client, flask_app):
    import app as app_module

    app_module.limiter.enabled = True
    try:
        codes = [login(client).status_code for _ in range(11)]
    finally:
        app_module.limiter.reset()
        app_module.limiter.enabled = False
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


# --- Sign in with Google -------------------------------------------------


@pytest.fixture
def google(monkeypatch):
    """Replace Google's token check: the "credential" names the fake account."""
    accounts = {
        "new": {"sub": "g-100", "email": "Lifter@Example.com", "email_verified": True},
        "other": {"sub": "g-200", "email": EMAIL, "email_verified": True},
        "unverified": {"sub": "g-300", "email": "x@example.com", "email_verified": False},
    }

    def fake_verify(credential, request, audience):
        assert audience == "test-client-id.apps.googleusercontent.com"
        if credential not in accounts:
            raise ValueError("bad token")
        return accounts[credential]

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", fake_verify)


def google_login(client, credential):
    return client.post("/api/auth/google", json={"credential": credential})


def test_google_creates_an_account_once(client, google, db):
    first = google_login(client, "new")
    second = google_login(client, "new")
    assert first.status_code == 200 and second.status_code == 200
    with db.cursor() as cur:
        cur.execute("SELECT email, password_hash, google_sub FROM users")
        assert cur.fetchall() == [(EMAIL, None, "g-100")]


def test_google_token_works_on_protected_routes(client, google):
    token = google_login(client, "new").get_json()["access_token"]
    res = client.get("/api/workout_plans", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200


def test_google_links_an_existing_password_account(client, google, db, auth):
    client.post("/api/workout_plans", json={"name": "Push Day"}, headers=auth)
    token = google_login(client, "new").get_json()["access_token"]
    plans = client.get("/api/workout_plans", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert [p["name"] for p in plans] == ["Push Day"]
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM users")
        assert cur.fetchone()[0] == 1


def test_google_email_already_linked_to_another_google_account(client, google):
    google_login(client, "new")
    assert google_login(client, "other").status_code == 409


def test_google_rejects_invalid_and_unverified(client, google):
    assert google_login(client, "forged").status_code == 401
    assert google_login(client, "unverified").status_code == 401
    assert client.post("/api/auth/google", json={}).status_code == 400


def test_google_only_account_cannot_log_in_with_a_password(client, google):
    google_login(client, "new")
    assert login(client).status_code == 401
