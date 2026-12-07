-- Lets each exercise in a plan keep its weight in kilograms or pounds, as the
-- equipment is marked. The number is stored as entered; nothing is converted.

ALTER TABLE workout_plan_exercises
    ADD COLUMN IF NOT EXISTS weight_unit VARCHAR(2) NOT NULL DEFAULT 'kg'
    CHECK (weight_unit IN ('kg', 'lb'));
