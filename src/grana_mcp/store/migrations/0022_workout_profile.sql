-- v22: training profile per person (what the assistant needs to put a plan together) and,
-- in the plan, the catalog exercise behind each row and its superset group.
-- Restrictions are health data (LGPD): they only live in this local database and reach the
-- model only through the training_profile tool, never through the household snapshot.
CREATE TABLE workout_profile (
    person_id    TEXT PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
    goal         TEXT CHECK (goal IN ('hipertrofia', 'forca', 'saude')),
    days         TEXT,                         -- JSON list of weekdays (0 = Monday)
    minutes      INTEGER CHECK (minutes BETWEEN 10 AND 240),
    equipment    TEXT,                         -- JSON list of equipment keys
    level        TEXT CHECK (level IN ('iniciante', 'intermediario', 'avancado')),
    likes        TEXT,                         -- JSON list of catalog keys
    avoid        TEXT,                         -- JSON list of catalog keys
    priorities   TEXT,                         -- JSON list of muscle group keys
    restrictions TEXT,                         -- short free text, sanitized
    updated_at   TEXT NOT NULL,
    updated_by   TEXT
);

ALTER TABLE workout_plan ADD COLUMN catalog_key TEXT;  -- key in workout/catalog.json
ALTER TABLE workout_plan ADD COLUMN superset TEXT;     -- same label = done back to back
