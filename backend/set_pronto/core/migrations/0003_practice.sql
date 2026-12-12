-- Practice mode (learn a song by ear): its own key, speed and loop, apart from the show settings.
ALTER TABLE songs ADD COLUMN practice_json TEXT NOT NULL DEFAULT '{}';
