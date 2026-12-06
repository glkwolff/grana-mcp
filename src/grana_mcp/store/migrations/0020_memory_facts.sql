-- v20: memory that learns. Facts replace the loose notes: each one belongs to the house
-- or to one person (only that person's chat sees it), has a kind, where it came from,
-- and is replaced (superseded_by) instead of piling up versions. Never filled from
-- transaction text.
CREATE TABLE memory_facts (
    id            INTEGER PRIMARY KEY,
    scope         TEXT NOT NULL CHECK (scope IN ('casa', 'pessoa')),
    person        TEXT,                    -- web user, only for scope 'pessoa'
    kind          TEXT NOT NULL DEFAULT 'outro' CHECK (kind IN
                  ('resposta', 'gosto', 'rotina', 'porcao', 'financas', 'familia', 'plano', 'outro')),
    text          TEXT NOT NULL,
    quote         TEXT,                    -- what the person said (background extraction)
    source        TEXT NOT NULL CHECK (source IN ('chat', 'extracao', 'manual', 'migrado')),
    created_by    TEXT,
    thread        TEXT REFERENCES chat_threads(id) ON DELETE SET NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    last_used_at  TEXT,
    superseded_by INTEGER,                 -- the newer version; NULL = active
    pinned        INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    CHECK ((scope = 'pessoa') = (person IS NOT NULL))
);
CREATE UNIQUE INDEX idx_memory_facts_active
    ON memory_facts (scope, COALESCE(person, ''), lower(text)) WHERE superseded_by IS NULL;
CREATE INDEX idx_memory_facts_superseded ON memory_facts (superseded_by);

CREATE VIRTUAL TABLE memory_facts_fts USING fts5(
    text, content='memory_facts', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER memory_facts_ai AFTER INSERT ON memory_facts BEGIN
    INSERT INTO memory_facts_fts (rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER memory_facts_ad AFTER DELETE ON memory_facts BEGIN
    INSERT INTO memory_facts_fts (memory_facts_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER memory_facts_au AFTER UPDATE OF text ON memory_facts BEGIN
    INSERT INTO memory_facts_fts (memory_facts_fts, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO memory_facts_fts (rowid, text) VALUES (new.id, new.text);
END;

INSERT INTO memory_facts (id, scope, kind, text, source, created_by, created_at, updated_at)
    SELECT id, 'casa', 'outro', text, 'migrado', created_by, created_at, created_at
    FROM memory_notes;
DROP TRIGGER memory_notes_ai;
DROP TRIGGER memory_notes_ad;
DROP TABLE memory_fts;
DROP TABLE memory_notes;

-- Chat threads: the Claude Code session can change under the same conversation (a long
-- one restarts with a summary), what the extraction already read, and its summary.
ALTER TABLE chat_threads ADD COLUMN session_id TEXT;
UPDATE chat_threads SET session_id = id;
ALTER TABLE chat_threads ADD COLUMN summary TEXT;
ALTER TABLE chat_threads ADD COLUMN extracted_upto INTEGER NOT NULL DEFAULT 0;
ALTER TABLE chat_threads ADD COLUMN long INTEGER NOT NULL DEFAULT 0;

-- Search in one's own past conversations (search_chats).
CREATE VIRTUAL TABLE chat_fts USING fts5(
    text, content='chat_messages', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER chat_messages_ai AFTER INSERT ON chat_messages BEGIN
    INSERT INTO chat_fts (rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER chat_messages_ad AFTER DELETE ON chat_messages BEGIN
    INSERT INTO chat_fts (chat_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
INSERT INTO chat_fts (chat_fts) VALUES ('rebuild');

-- What each model call was for: the chat, a food photo, a receipt or the memory.
ALTER TABLE chat_usage ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat';
