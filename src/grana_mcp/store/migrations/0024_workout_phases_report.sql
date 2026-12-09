-- v24: per filmed rep, its phases; per filmed set, an optional written report (Treino).
-- Still no column for landmarks, frames or coordinates. The phases are informative only:
-- never a flag nor a point. From this version a set's metrics and flags may reach the model,
-- but only when the person asks for the report of their own set: the report run gets a
-- read-only tool that answers for that person's sets only (see docs/treino.md).

ALTER TABLE workout_rep ADD COLUMN base_s REAL;       -- at the base (extended) before lifting
ALTER TABLE workout_rep ADD COLUMN ascent_s REAL;     -- lifting
ALTER TABLE workout_rep ADD COLUMN top_s REAL;        -- at the top (most flexed)
ALTER TABLE workout_rep ADD COLUMN descent_s REAL;    -- lowering
ALTER TABLE workout_rep ADD COLUMN ascent_deg REAL;   -- degrees lifted
ALTER TABLE workout_rep ADD COLUMN descent_deg REAL;  -- degrees lowered

ALTER TABLE workout_set ADD COLUMN report TEXT;       -- written by the model, from the metrics
ALTER TABLE workout_set ADD COLUMN report_state TEXT
    CHECK (report_state IN ('gerando', 'pronto', 'erro'));
ALTER TABLE workout_set ADD COLUMN report_at TEXT;    -- when it was asked for / finished
