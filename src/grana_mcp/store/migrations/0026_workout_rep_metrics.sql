-- v26: video analysis for more exercises (push-up, squat, Romanian deadlift, hip thrust,
-- overhead press, row, bench press, triceps pushdown). Each exercise measures its own
-- metrics (exercises.toml "metrics"), kept per rep as a JSON object {metric: degrees}; the
-- curl's columns (extension_gap, shoulder_swing, trunk_swing) keep being filled too.
-- Still no landmarks, frames or coordinates. Additive only.

ALTER TABLE workout_rep ADD COLUMN metrics TEXT;  -- {"body_line": 8.2, ...}, NULL before v26
