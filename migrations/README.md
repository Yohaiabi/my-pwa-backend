# Migrations

Apply in filename order against an existing database:

    psql "$DATABASE_URL" -f migrations/001_added_at.sql
    psql "$DATABASE_URL" -f migrations/002_google_sign_in.sql

`schema.sql` in the repo root always shows the resulting schema and is what a
fresh database should be created from.
