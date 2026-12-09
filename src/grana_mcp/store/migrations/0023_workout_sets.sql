-- v23: filmed sets of exercises with a video analysis (Treino). The video is analysed on the
-- phone and never leaves it; the phone sends pose landmarks, the server keeps only what is
-- below and drops the landmarks. There is deliberately no column for landmarks or frames.
-- Visible only to the person themselves: not in the household snapshot nor in MCP tools.

CREATE TABLE workout_set (
    id            INTEGER PRIMARY KEY,
    person_id     TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    day           TEXT NOT NULL,                  -- YYYY-MM-DD (São Paulo)
    at            TEXT NOT NULL,
    exercise      TEXT NOT NULL,                  -- analysis key, e.g. 'rosca_halter'
    rules_version INTEGER NOT NULL,               -- rules that judged it (exercises.toml)
    side          TEXT NOT NULL CHECK (side IN ('esquerdo', 'direito')),
    fps           REAL NOT NULL,
    frames        INTEGER NOT NULL,
    missing       REAL NOT NULL,                  -- share of frames without the arm
    extension_ref REAL NOT NULL,                  -- full-extension reference used, degrees
    planned       INTEGER NOT NULL CHECK (planned IN (0, 1)),  -- exercise in that day's plan
    label         TEXT CHECK (label IN ('boa', 'ruim', 'roubei', 'nao_sei')),
    labeled_at    TEXT
);
CREATE INDEX workout_set_person_day ON workout_set (person_id, day);

-- Per-rep metrics (degrees, seconds) and the flags raised, for the person's own feedback
-- and to calibrate the thresholds against the labels (scripts/workout_eval.py).
CREATE TABLE workout_rep (
    set_id         INTEGER NOT NULL REFERENCES workout_set(id) ON DELETE CASCADE,
    n              INTEGER NOT NULL,
    start_s        REAL NOT NULL,
    end_s          REAL NOT NULL,
    extension      REAL,
    flexion        REAL,
    extension_gap  REAL,
    shoulder_swing REAL,
    trunk_swing    REAL,
    flags          TEXT NOT NULL,                 -- JSON list of rule keys
    PRIMARY KEY (set_id, n)
);
