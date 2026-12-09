-- v21: workout plan and the planned days marked as done, for the household's weekly
-- score, each person's grade and the streak counted in weeks.

-- A weekly template per person (Monday = 0). Days without rows are rest days.
CREATE TABLE workout_plan (
    id         INTEGER PRIMARY KEY,
    person_id  TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    weekday    INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    day_name   TEXT,                           -- e.g. 'Treino A'
    position   INTEGER NOT NULL,
    exercise   TEXT NOT NULL,                  -- free name, sanitized
    analysis   TEXT,                           -- reserved: key of a video analysis, when one exists
    sets       INTEGER NOT NULL CHECK (sets BETWEEN 1 AND 12),
    reps_min   INTEGER CHECK (reps_min BETWEEN 1 AND 100),
    reps_max   INTEGER CHECK (reps_max BETWEEN 1 AND 100),
    note       TEXT,
    updated_at TEXT NOT NULL,
    updated_by TEXT,
    UNIQUE (person_id, weekday, position)
);

-- A day marked as done (button on the page or the chat; 'video' is reserved).
CREATE TABLE workout_session (
    id        INTEGER PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    day       TEXT NOT NULL,                   -- YYYY-MM-DD (São Paulo)
    source    TEXT NOT NULL CHECK (source IN ('botao', 'chat', 'video')),
    at        TEXT NOT NULL,
    by        TEXT,
    UNIQUE (person_id, day)
);
