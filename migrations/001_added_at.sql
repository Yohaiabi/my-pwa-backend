-- Adds insertion-order tracking to plan exercises so new exercises list in
-- the order they were added (order_index alone defaulted to 0 for every row).
-- Existing rows are backfilled from their id, which is monotonic.

ALTER TABLE workout_plan_exercises
    ADD COLUMN IF NOT EXISTS added_at TIMESTAMPTZ NOT NULL DEFAULT now();

UPDATE workout_plan_exercises
SET added_at = now() - make_interval(secs => (SELECT max(id) FROM workout_plan_exercises) - id)
WHERE added_at >= now() - interval '1 minute';
