# Chalk API

REST API for [Chalk](https://my-pwa-frontend.vercel.app), a workout tracker built for use between sets. Flask, PostgreSQL, JWT.

The web client lives in [my-pwa-frontend](https://github.com/Yohaiabi/my-pwa-frontend), which also has screenshots of the app.

[![Tests](https://github.com/Yohaiabi/my-pwa-backend/actions/workflows/tests.yml/badge.svg)](https://github.com/Yohaiabi/my-pwa-backend/actions/workflows/tests.yml)

## Stack

| Area | Choice |
| --- | --- |
| Framework | Flask 3, one Blueprint per area |
| Database | PostgreSQL (Neon), plain SQL through psycopg2 |
| Auth | JWT (`flask-jwt-extended`), bcrypt password hashes, Sign in with Google (ID token verified on the server) |
| Protection | Server-side validation of every input, per-IP rate limits on the public endpoints, CORS allow-list |
| Tests | pytest against a real PostgreSQL database, run by GitHub Actions on every pull request |
| Hosting | Render, gunicorn |

## Endpoints

All routes are under `/api`. Everything except health, register and login needs `Authorization: Bearer <token>`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Process and database check |
| POST | `/register` | Create an account with email and password |
| POST | `/login` | Exchange email and password for a token |
| POST | `/auth/google` | Exchange a Google ID token for a token |
| GET, POST, DELETE | `/workout_plans` | List, create, or delete all of the caller's plans |
| GET, DELETE | `/workout_plans/{plan}` | Read or delete one plan |
| GET, POST, DELETE | `/workout_plans/{plan}/exercises` | List, add, or remove all exercises in a plan |
| PUT | `/workout_plans/{plan}/exercises/reorder` | Save a manual order |
| GET, PUT, DELETE | `/workout_plans/{plan}/exercises/{exercise}` | Read, update, or remove one exercise |

Errors always come back as JSON: `{"error": "message"}` with a fitting status code (400 validation, 401 not signed in, 404 not found or not yours, 409 conflict, 429 rate limited, 503 database unavailable).

## A few decisions worth knowing

- **Every plan route checks ownership first.** IDs are sequential, so a request for someone else's plan answers 404, the same as a plan that does not exist.
- **The server validates, the client only helps.** `validators.py` holds the rules (lengths, ranges, allowed URL schemes, weight units). Anything that fails becomes a 400 with a message the client can show.
- **Removing an exercise is a soft delete.** The exercise's numbers for that plan are kept, so adding it again restores its sets, reps, weight and notes.
- **Weight unit per exercise.** Each exercise stores `kg` or `lb` next to its weight. An older client that does not send a unit keeps the stored one.
- **Google sign-in links accounts.** A Google account with a verified email that matches an existing password account signs into that account instead of creating a second one.
- **Schema changes are scripts.** `schema.sql` is the full current schema; `migrations/` holds the numbered steps that brought an existing database there.

## Run locally

Requires Python 3.10 or newer and a PostgreSQL database.

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
psql "$DATABASE_URL" -f schema.sql
python app.py                   # http://localhost:5000
```

Environment variables (a `.env` file in the project root is loaded automatically):

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | Required. PostgreSQL connection string. |
| `JWT_SECRET_KEY` | Required. Long random string used to sign tokens. |
| `GOOGLE_CLIENT_ID` | Optional. OAuth web client id. Without it `/auth/google` answers 503. |
| `CORS_ORIGINS` | Optional. Comma-separated browser origins allowed to call the API. |
| `RATELIMIT_STORAGE_URI` | Optional. Defaults to in-memory. |

In production the app is started with `gunicorn app:app` (settings in `gunicorn.conf.py`).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests create the schema from `schema.sql` and exercise the API end to end: auth, plans, exercises, ordering, soft delete, and access between two users. They never touch the database from `.env`. They use `TEST_DATABASE_URL` when it is set (CI points it at a throwaway Postgres service); otherwise the `pgserver` package from `requirements-dev.txt` starts a temporary local server.

## Structure

```
app.py            create_app() and the app object
config.py         settings from the environment
extensions.py     bcrypt, JWT, rate limiter
db.py             connection and request helpers
errors.py         JSON error responses
validators.py     input validation rules
routes/           health, auth, plans, exercises
schema.sql        current database schema
migrations/       numbered schema changes
tests/            pytest suite
```
