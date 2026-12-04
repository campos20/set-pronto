-- Stems mode: songs can be split into instruments (vocals, drums, bass, other), each with its own
-- volume in the show mix. SQLite cannot alter a CHECK constraint, so the songs table is rebuilt
-- (migrate() runs with foreign keys off, so setlist items and renders keep their rows).

CREATE TABLE songs_new (
    id                TEXT PRIMARY KEY,
    source_sha256     TEXT NOT NULL REFERENCES sources (sha256),
    title             TEXT NOT NULL,
    artist            TEXT,
    separation_mode   TEXT NOT NULL DEFAULT 'instrumental'
                      CHECK (separation_mode IN
                             ('instrumental', 'keep_backing_vocals', 'stems', 'original')),
    quality           TEXT NOT NULL DEFAULT 'fast' CHECK (quality IN ('fast', 'best')),
    pitch_semitones   REAL NOT NULL DEFAULT 0,
    tempo_ratio       REAL NOT NULL DEFAULT 1,
    preserve_formants INTEGER NOT NULL DEFAULT 1,
    edits_json        TEXT NOT NULL DEFAULT '{"version":1,"segments":[]}',
    stem_volumes_json TEXT NOT NULL DEFAULT '{}',
    bpm               REAL,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

INSERT INTO songs_new (id, source_sha256, title, artist, separation_mode, quality, pitch_semitones,
                       tempo_ratio, preserve_formants, edits_json, bpm, created_at, updated_at)
SELECT id, source_sha256, title, artist, separation_mode, quality, pitch_semitones,
       tempo_ratio, preserve_formants, edits_json, bpm, created_at, updated_at
FROM songs;

DROP TABLE songs;
ALTER TABLE songs_new RENAME TO songs;
CREATE INDEX songs_source ON songs (source_sha256);
