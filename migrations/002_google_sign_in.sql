-- Google sign-in: a user may have no password (Google-only account) and is
-- identified by Google's stable account id ("sub" claim of the ID token).
ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255) UNIQUE;
