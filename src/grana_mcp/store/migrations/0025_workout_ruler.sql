-- v25: per filmed rep, the ruler (C1): how far the wrist went on the way up, in cm, and its
-- peak speed then, in m/s. Scaled from the person's height (diet_people.height_cm) and the
-- body segment proportions of Drillis & Contini (Winter, 4th ed., Fig. 4.1). Null without a
-- height, with the legs out of the picture or with the camera not clearly from the side.
-- Informative only: never a flag, a point nor a "reps in reserve" estimate. Additive only.

ALTER TABLE workout_rep ADD COLUMN wrist_travel_cm REAL;   -- straight line, start -> top
ALTER TABLE workout_rep ADD COLUMN peak_velocity_ms REAL;  -- peak wrist speed while lifting
