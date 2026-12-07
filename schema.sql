-- LiftLog database schema (PostgreSQL / Neon).
--
-- Run once on an empty database:
--   psql "$DATABASE_URL" -f schema.sql
--
-- Incremental changes to an existing database live in migrations/ and are
-- applied in order; this file always reflects the final state.

CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,   -- stored lowercased by the API
    password_hash TEXT,                           -- bcrypt; NULL for Google-only accounts
    google_sub    VARCHAR(255) UNIQUE,            -- Google account id (ID token "sub")
    created_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workout_plans (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    name       VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT workout_plans_user_id_name_key UNIQUE (user_id, name)
);

-- An exercise belongs to a user and can appear in many of their plans.
CREATE TABLE IF NOT EXISTS exercises (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    name       VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT unique_user_exercise_name UNIQUE (user_id, name)
);

-- Junction: one row per (plan, exercise) holding the plan-specific numbers.
-- Removing an exercise from a plan soft-deletes the row (is_active = FALSE)
-- so re-adding it brings back the previous sets/reps/weight/notes.
CREATE TABLE IF NOT EXISTS workout_plan_exercises (
    id          SERIAL PRIMARY KEY,
    plan_id     INTEGER NOT NULL,
    exercise_id INTEGER NOT NULL,
    sets        INTEGER DEFAULT 0,
    reps        INTEGER DEFAULT 0,
    weight      NUMERIC(5, 2) DEFAULT 0,          -- in weight_unit, max 999.99
    weight_unit VARCHAR(2) NOT NULL DEFAULT 'kg' CHECK (weight_unit IN ('kg', 'lb')),
    video_url   VARCHAR(500),
    notes       TEXT,
    is_active   BOOLEAN DEFAULT TRUE,
    order_index INTEGER DEFAULT 0,                -- manual drag-and-drop order
    added_at    TIMESTAMPTZ NOT NULL DEFAULT now(), -- tie-break: insertion order
    CONSTRAINT fk_plan FOREIGN KEY (plan_id) REFERENCES workout_plans(id) ON DELETE CASCADE,
    CONSTRAINT fk_exercise FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE,
    CONSTRAINT workout_plan_exercises_plan_id_exercise_id_key UNIQUE (plan_id, exercise_id)
);
