-- Lead sheets: the parts of a song the musician marked as solos (written with notes), in source
-- time, and which audio the notes are transcribed from ("auto": the best stem available).
ALTER TABLE songs ADD COLUMN solos_json TEXT NOT NULL DEFAULT '{"version":1,"source":"auto","regions":[]}';
