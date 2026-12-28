"""Schema migrations, oldest first. Never edit a released one - add a new one instead.

MIGRATIONS[n] takes the database from version n to n + 1.
"""

V1 = """
CREATE TABLE schema_version (version INTEGER NOT NULL);
INSERT INTO schema_version VALUES (0);

CREATE TABLE sessions (
    id INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL
);

CREATE TABLE matches (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    started_at REAL NOT NULL,
    ended_at REAL,
    outcome TEXT,
    map TEXT,
    mode TEXT,
    source TEXT NOT NULL CHECK (source IN ('heroselect', 'endscreen', 'gap', 'hotkey'))
);

CREATE TABLE players (
    id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL,
    verdict TEXT CHECK (verdict IN ('friend', 'fun', 'neutral', 'avoid')),
    notes TEXT NOT NULL DEFAULT '',
    first_seen REAL,
    last_seen REAL
);

CREATE TABLE player_aliases (
    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    PRIMARY KEY (player_id, alias)
);

CREATE TABLE chat_messages (
    id INTEGER PRIMARY KEY,
    match_id INTEGER REFERENCES matches(id),
    ts REAL NOT NULL,
    channel TEXT NOT NULL,
    speaker_raw TEXT,
    player_id INTEGER REFERENCES players(id),
    hero TEXT,
    text TEXT NOT NULL,
    ocr_confidence REAL,
    flagged TEXT CHECK (flagged IN ('overwatch', 'manual'))
);
CREATE INDEX chat_messages_by_match ON chat_messages (match_id, ts);
CREATE INDEX chat_messages_by_player ON chat_messages (player_id);

CREATE TABLE capture_gaps (
    id INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL,
    reason TEXT NOT NULL
        CHECK (reason IN ('crash', 'no_frames', 'paused', 'window_lost', 'app_not_running'))
);

-- Full-text search over what was said and who said it, kept in sync by triggers.
CREATE VIRTUAL TABLE chat_fts USING fts5(
    text, speaker_raw, content='chat_messages', content_rowid='id'
);
CREATE TRIGGER chat_fts_insert AFTER INSERT ON chat_messages BEGIN
    INSERT INTO chat_fts (rowid, text, speaker_raw) VALUES (new.id, new.text, new.speaker_raw);
END;
CREATE TRIGGER chat_fts_delete AFTER DELETE ON chat_messages BEGIN
    INSERT INTO chat_fts (chat_fts, rowid, text, speaker_raw)
    VALUES ('delete', old.id, old.text, old.speaker_raw);
END;
CREATE TRIGGER chat_fts_update AFTER UPDATE OF text, speaker_raw ON chat_messages BEGIN
    INSERT INTO chat_fts (chat_fts, rowid, text, speaker_raw)
    VALUES ('delete', old.id, old.text, old.speaker_raw);
    INSERT INTO chat_fts (rowid, text, speaker_raw) VALUES (new.id, new.text, new.speaker_raw);
END;
"""

# Who said it (#74, #18): 'me', 'crew' or NULL, so transcripts, search and export can show it.
V2 = """
ALTER TABLE chat_messages ADD COLUMN role TEXT CHECK (role IN ('me', 'crew'));
"""

# The line had an emoji or icon OCR couldn't spell, marked as ◇ in the text (#128).
V3 = """
ALTER TABLE chat_messages ADD COLUMN has_glyphs INTEGER NOT NULL DEFAULT 0;
"""

# Quick fixes in the chat (#227): a line can be edited (the OCR reading stays in original_text)
# and deleted (soft: hidden everywhere, kept in the table). Every read goes through the view.
V4 = """
ALTER TABLE chat_messages ADD COLUMN original_text TEXT;
ALTER TABLE chat_messages ADD COLUMN edited_at REAL;
ALTER TABLE chat_messages ADD COLUMN deleted_at REAL;
CREATE VIEW live_messages AS SELECT * FROM chat_messages WHERE deleted_at IS NULL;
"""

# Heart a match to find it again (#282): when it was loved, NULL = not.
V5 = """
ALTER TABLE matches ADD COLUMN loved_at REAL;
"""

# A line's channel fixed by hand (#283): what OCR said stays in channel_ocr, set on the first
# change; a later reading of the line never overwrites a channel set by hand.
V6 = """
ALTER TABLE chat_messages ADD COLUMN channel_ocr TEXT;
"""

# Friend-list notices stored as chat before #306 ("[x] stopped playing Overwatch.",
# "[x] started spectating.") are system lines; lines fixed by hand stay as they are. And no
# system line belongs to a player: it's nothing they said, and no match met together.
V7 = """
UPDATE chat_messages
SET channel = 'system', text = '[' || speaker_raw || '] ' || text
WHERE channel != 'system' AND speaker_raw IS NOT NULL AND edited_at IS NULL
  AND channel_ocr IS NULL
  AND (text LIKE 'stopped playing%' OR text LIKE 'started spectating%');
UPDATE chat_messages SET player_id = NULL WHERE channel = 'system';
"""

# Chat frames kept to be read after the match, lost to a crash or quitting (#335): a gap too.
# SQLite can't change a CHECK, so the table is copied over (nothing refers to it).
V8 = """
CREATE TABLE capture_gaps_v8 (
    id INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL,
    reason TEXT NOT NULL
        CHECK (reason IN ('crash', 'no_frames', 'paused', 'window_lost', 'app_not_running',
                          'deferred_lost'))
);
INSERT INTO capture_gaps_v8 (id, started_at, ended_at, reason)
    SELECT id, started_at, ended_at, reason FROM capture_gaps;
DROP TABLE capture_gaps;
ALTER TABLE capture_gaps_v8 RENAME TO capture_gaps;
"""

# A line's translation (#470): DeepL's text, the language it came from (DeepL's code, "ES") and
# the one it went to ("EN"/"DE"). A new text (a better reading, an edit) drops it in the same
# UPDATE (repo.py), no stale translation. Search covers it: the full-text index is built again.
V9 = """
ALTER TABLE chat_messages ADD COLUMN translation TEXT;
ALTER TABLE chat_messages ADD COLUMN translation_from TEXT;
ALTER TABLE chat_messages ADD COLUMN translation_to TEXT;
DROP TRIGGER chat_fts_insert;
DROP TRIGGER chat_fts_delete;
DROP TRIGGER chat_fts_update;
DROP TABLE chat_fts;
CREATE VIRTUAL TABLE chat_fts USING fts5(
    text, speaker_raw, translation, content='chat_messages', content_rowid='id'
);
CREATE TRIGGER chat_fts_insert AFTER INSERT ON chat_messages BEGIN
    INSERT INTO chat_fts (rowid, text, speaker_raw, translation)
    VALUES (new.id, new.text, new.speaker_raw, new.translation);
END;
CREATE TRIGGER chat_fts_delete AFTER DELETE ON chat_messages BEGIN
    INSERT INTO chat_fts (chat_fts, rowid, text, speaker_raw, translation)
    VALUES ('delete', old.id, old.text, old.speaker_raw, old.translation);
END;
CREATE TRIGGER chat_fts_update AFTER UPDATE OF text, speaker_raw, translation ON chat_messages
BEGIN
    INSERT INTO chat_fts (chat_fts, rowid, text, speaker_raw, translation)
    VALUES ('delete', old.id, old.text, old.speaker_raw, old.translation);
    INSERT INTO chat_fts (rowid, text, speaker_raw, translation)
    VALUES (new.id, new.text, new.speaker_raw, new.translation);
END;
INSERT INTO chat_fts (chat_fts) VALUES ('rebuild');
"""

# How the queue is known (#554): 'read' from hero select, 'previous' a guess from the match just
# before (shown as "probably Unranked", never Competitive); NULL: unknown, or read before v1.2.
V10 = """
ALTER TABLE matches ADD COLUMN queue_source TEXT CHECK (queue_source IN ('read', 'previous'));
"""

# AI correction (#637): a doubtful line re-read from its picture by a vision model. The OCR
# reading stays in original_text (as for a hand edit, #227); ai_corrected_at says the text is the
# AI's; speaker_ocr keeps OCR's name when the AI changed it (as channel_ocr, #283). A hand edit
# always wins and clears the mark.
V11 = """
ALTER TABLE chat_messages ADD COLUMN ai_corrected_at REAL;
ALTER TABLE chat_messages ADD COLUMN speaker_ocr TEXT;
"""

# Plain language for slang (#665): the AI's word note for a plain version ("mandem = the guys ·
# styll = for real"), shown on hover. A plain version is a translation with from == to.
V12 = """
ALTER TABLE chat_messages ADD COLUMN translation_note TEXT;
"""

# Read chat aloud (#982): the voice (0-9) you picked for a yapper on their profile; NULL: one
# of the ticked voices by itself, from their id.
V13 = """
ALTER TABLE players ADD COLUMN voice INTEGER CHECK (voice BETWEEN 0 AND 9);
"""

# Characters (#1033, #1045): a picked voice can be one of our own characters too (ids from 10
# on), and SQLite can't widen V13's CHECK. So the pick moves to a column without one; `voice`
# stays as it was and is no longer read or written.
V14 = """
ALTER TABLE players ADD COLUMN voice_pick INTEGER;
UPDATE players SET voice_pick = voice;
"""

MIGRATIONS = [V1, V2, V3, V4, V5, V6, V7, V8, V9, V10, V11, V12, V13, V14]
