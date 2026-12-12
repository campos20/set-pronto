-- The key of the original recording when the user corrected the detected one ('' = use detection).
ALTER TABLE songs ADD COLUMN key_json TEXT NOT NULL DEFAULT '';
