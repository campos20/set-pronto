-- Initial schema. See docs/ARCHITECTURE.md §4.

CREATE TABLE sources (
    sha256            TEXT PRIMARY KEY,
    ext               TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    origin            TEXT NOT NULL CHECK (origin IN ('file', 'youtube')),
    origin_url        TEXT,
    duration_s        REAL,
    sample_rate       INTEGER,
    channels          INTEGER,
    imported_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE songs (
    id                TEXT PRIMARY KEY,
    source_sha256     TEXT NOT NULL REFERENCES sources (sha256),
    title             TEXT NOT NULL,
    artist            TEXT,
    separation_mode   TEXT NOT NULL DEFAULT 'instrumental'
                      CHECK (separation_mode IN ('instrumental', 'keep_backing_vocals', 'original')),
    quality           TEXT NOT NULL DEFAULT 'fast' CHECK (quality IN ('fast', 'best')),
    pitch_semitones   REAL NOT NULL DEFAULT 0,
    tempo_ratio       REAL NOT NULL DEFAULT 1,
    preserve_formants INTEGER NOT NULL DEFAULT 1,
    edits_json        TEXT NOT NULL DEFAULT '{"version":1,"segments":[]}',
    bpm               REAL,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX songs_source ON songs (source_sha256);

CREATE TABLE separations (
    id            INTEGER PRIMARY KEY,
    source_sha256 TEXT NOT NULL REFERENCES sources (sha256),
    model_id      TEXT NOT NULL,
    model_version TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('pending', 'done', 'failed')),
    stems_json    TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (source_sha256, model_id, model_version)
);

CREATE TABLE renders (
    cache_key    TEXT PRIMARY KEY,
    song_id      TEXT REFERENCES songs (id) ON DELETE SET NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('stretched', 'song', 'normalized', 'preview')),
    path         TEXT NOT NULL,
    params_json  TEXT NOT NULL,
    lufs_before  REAL,
    tp_before    REAL,
    lufs_after   REAL,
    tp_after     REAL,
    gain_db      REAL,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_used_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE setlists (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    between_songs TEXT NOT NULL DEFAULT 'stop' CHECK (between_songs IN ('stop', 'auto')),
    gap_s         REAL NOT NULL DEFAULT 3,
    target_lufs   REAL NOT NULL DEFAULT -14,
    target_tp     REAL NOT NULL DEFAULT -1,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE setlist_items (
    id               TEXT PRIMARY KEY,
    setlist_id       TEXT NOT NULL REFERENCES setlists (id) ON DELETE CASCADE,
    song_id          TEXT NOT NULL REFERENCES songs (id) ON DELETE CASCADE,
    position         INTEGER NOT NULL,
    between_override TEXT CHECK (between_override IN ('stop', 'auto'))
);
CREATE INDEX setlist_items_order ON setlist_items (setlist_id, position);

CREATE TABLE jobs (
    id            TEXT PRIMARY KEY,
    type          TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    payload_json  TEXT NOT NULL DEFAULT '{}',
    result_json   TEXT,
    progress      REAL NOT NULL DEFAULT 0,
    eta_s         REAL,
    attempts      INTEGER NOT NULL DEFAULT 0,
    batch_id      TEXT,
    depends_on    TEXT,
    error_code    TEXT,
    error_message TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    started_at    TEXT,
    finished_at   TEXT
);
CREATE INDEX jobs_status ON jobs (status, created_at);
CREATE INDEX jobs_batch ON jobs (batch_id);

CREATE TABLE installed_models (
    model_id     TEXT PRIMARY KEY,
    files_json   TEXT NOT NULL,
    size_bytes   INTEGER NOT NULL,
    installed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
