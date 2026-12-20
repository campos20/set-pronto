# Set Pronto: Architecture

Status: approved v1 plan. Update this file when structure or behavior changes.

## Decisions

| Topic | Decision |
|---|---|
| Primary target | macOS arm64 (MacBook Pro M1, 8 GB RAM). Windows x64 and Linux x64 must build and run. No Intel macOS build: PyTorch has no x86_64 macOS wheels after 2.2. |
| UI language | pt-BR default, English selectable. |
| Separation modes | `instrumental` and `keep_backing_vocals` (karaoke models): the vocals stem is kept and can be played as a guide. `stems`: vocals, drums, bass, other (Demucs), each with a saved volume per song, a live fader in the show and optional per-stem export. |
| Live output | System default output (headphone out to PA). One output abstraction so a device picker can be added later. |
| Working format | 44.1 kHz float32 WAV internally. |
| Export | WAV 44.1 kHz 24-bit default. Options: 48 kHz, 16-bit, MP3 320. Numbered files per setlist. |
| Loudness | −14 LUFS integrated, −1 dBTP (Advanced, per setlist). pyloudnorm (MIT) for LUFS; true peak and the limiter are our own (`audio/loudness.py`). |
| Pitch/tempo UI | Pitch −6…+6 st, tempo 80–120 %. Warning at \|pitch\| ≥ 4 or tempo < 85 % / > 115 %. Formants preserved by default. |
| Pitch/tempo engine | Rubber Band 4.0.0 **command-line tool** (R3 engine, `--centre-focus`, `-F` formants), run as a separate process like ffmpeg. Not `pylibrb`: it is GPL-2.0-only and cannot be combined in-process with this GPL-3.0 app or its Apache-2.0 dependencies; the CLI is GPL-2.0-or-later. Official macOS/Windows builds; Linux built from pinned sources in CI (`build-rubberband-linux.sh`). |
| Practice mode | Learn a song by ear with the original recording: own key (−6…+6 st), speed (50–120 %) and loop, saved per song and never mixed with the show settings (§9). |
| Between songs | Stop and wait (default) or auto-advance with a gap (default 3 s). Per setlist, per-song override. |
| Storage | Library + DB in the app-data folder (`~/Library/Application Support/Set Pronto/library` on macOS), reachable via "Open songs folder" and movable in Settings. Not `~/Documents`: it is privacy-protected on macOS, so first access blocks on a permission prompt, repeated after every ad-hoc signed update. Models in the OS cache dir. Logs in the OS log dir. |
| Distribution | Developer-installed, unsigned (macOS ad-hoc signed). Auto-update on Windows/Linux; "new version" notice on macOS. Signing hooks env-gated in CI. Installers carry GitHub build provenance attestations. |
| License | GPL-3.0 (bundled ffmpeg/Rubber Band are GPL). |
| Telemetry | None. Local logs, "Help → Open logs", "Copy diagnostic info". |

## 1. Processes

```
Electron main (TS)
 ├─ spawns the sidecar: 127.0.0.1, random port, random token, health check, restart on crash, kill on quit
 ├─ powerSaveBlocker while jobs run, notifications, menus, update check
 ├─ preload: minimal contextBridge API
 └─ renderer: React + TS + Vite, TanStack Query, Zustand, i18next, custom canvas waveform, Web Audio

Python sidecar (PyInstaller onedir): `set-pronto-backend serve`
 ├─ FastAPI REST + SSE /events, audio served with HTTP Range
 ├─ SQLite (WAL), plain sqlite3 + numbered SQL migrations (PRAGMA user_version)
 ├─ scheduler: 1 heavy slot + 2 light slots
 └─ per job: `set-pronto-backend run-job <id>` subprocess (torch, audio-separator, pylibrb, librosa, pyloudnorm)
     progress → JSON lines on stdout → DB → SSE
Bundled binaries: ffmpeg, ffprobe, yt-dlp, rubberband
```

Why each job gets its own subprocess: clean cancel (kill), crash isolation, torch memory released after
every job, and the API starts without importing heavy libraries.

Why a custom canvas waveform instead of wavesurfer.js: the editor plays a virtual timeline (kept segments, fades,
tempo-scaled axis). The backend precomputes multi-resolution peaks.

Playback: the editor uses Web Audio (scheduled segments with gain ramps, no render needed). The live player uses
`HTMLAudioElement` streaming the final rendered files, with the next song preloaded.

API types are generated from FastAPI's OpenAPI schema (`openapi-typescript`).

## 2. Pipeline and caches

```
original ──sha256──► sources/<sha>.<ext>                         (never modified)
  │ separate(model_id, model_ver)             key = sha + model + ver
  ▼
stems/<key>/{instrumental,vocals}.wav   (stems mode: {vocals,drums,bass,other}.wav)
  │ pitch/tempo (Rubber Band CLI, R3)         key = stem + pitch + tempo + formant + RB version
  ▼
stretched/<key>.wav
  │ edit list (segments, fades, 10 ms join crossfades)
  ▼
renders/final/<key>.wav ──LUFS/TP──► gain ──► true-peak limiter (+ makeup passes)
  ▼
renders/normalized/<key>.wav                key = final + target LUFS + target TP + version
```

- Separation reads the original source. Pitch/tempo reuse stems. Edits reuse the stretched file.
- Edits are stored in **source time** and displayed scaled by tempo.
- Preview: a 20 s excerpt (start chosen by the user) rendered with R3, the same engine as the final render.
  R2 ("fast") measured 6–26 cents flat on pure tones, and R3 takes ~1 s for 20 s of audio (~15 s for a 4-min song).
- Render jobs carry a snapshot of the song's settings, so editing a song while it renders never mixes settings.
  `stretched` is rendered when key/tempo are applied (the editor works on it); `final` when the user asks to
  hear the final version (and later for setlists). Beat detection (librosa) runs as a light job after import.
  Lead sheets (§8) cache their chord analysis per source + chord model, like the other stages.
- With stems, gain is computed on the mix and applied to every stem.

**Stems mode.** Every stem goes through `stretched` and `final` on its own, keyed exactly like a single file, so
the keys do not depend on the volumes. The song's `base` and `stretched` are *mixes* of the stems at the song's
volumes (`renders/stemmix/<key>.wav`, key = stem keys + volumes, written block by block in `audio/mix.py`); the
editor, waveform and the song's `final` work on them unchanged. Previews mix 20 s excerpts of the stems.
`normalized` sums the stems' finals at their volumes, normalizes that mix and applies the same gain curve to each
stem: `renders/normalized/<key>/<stem>.wav` (unity gain), written before the mix `<key>.wav`, so an existing mix
means every stem exists. The stems at their volumes sum to the normalized mix. Changing a volume costs a new mix and
a new normalization, never a Rubber Band run. Muted stems are still stretched: the show mixer can bring them back.

## 3. Models

`backend/set_pronto/separation/registry.yaml` lists each model: `id, version, label_key, mode
(instrumental|karaoke|stems|chords), tier (fast|best), engine, arch, entry_file, outputs, engine_passes, min_ram_gb,
license, source_url, files`.
Adding an entry makes it appear in the Model Manager without UI changes. The registry allows one model per mode/tier.

| Mode | Fast (default) | Best |
|---|---|---|
| instrumental | UVR-MDX-NET-Inst_HQ_4 (ONNX, 59 MB) | BS-Roformer viperx ep_317 (639 MB) |
| karaoke (keep backing vocals) | UVR_MDXNET_KARA_2 (ONNX, 53 MB) | Mel-Roformer karaoke aufr33/viperx (913 MB) |
| stems (vocals, drums, bass, other) | Demucs v4 `htdemucs` (84 MB, MIT) | Demucs v4 `htdemucs_ft` (4 × 84 MB, MIT, ~4× slower) |
| chords (lead sheets, §8) | ISMIR 2019 large-vocabulary chord net, 5-model ensemble (29 MB, MIT) | — |

**Sources.** Weights come from the Hugging Face Hub (`nomadkaraoke/public_uvr_models`, maintained by the
audio-separator author), pinned to a commit. Demucs weights come from Meta's download server
(`dl.fbaipublicfiles.com/demucs/…`, file names carry their hash) and their small bag-of-models YAML from UVR's
GitHub release; all pinned by SHA-256 like every other file. The Roformer YAML configs and the three UVR parameter tables
audio-separator needs are only published on GitHub, so they are pinned to immutable URLs (release assets / a commit).
Every file has a SHA-256 in the registry, verified before the file is moved into place. Downloads resume after
interruption (`.part` + HTTP Range). Files sit flat in `<cache>/models`, where audio-separator finds them and never
downloads anything itself, so separation works offline.

**Adapter.** `SeparatorAdapter.separate(audio_path, out_dir, progress) -> {stem: path}`. The audio-separator adapter
reports progress by intercepting the engine's `tqdm` loops (`engine_passes` splits it across passes; Demucs runs one
loop per shift (2) per model of the bag). Measured on Apple Silicon (M-series, MPS): `htdemucs` separates an 8 s clip
in ~10 s including model load.

**Device.** Torch: CUDA → MPS → CPU. ONNX: CoreML only with ≥ 12 GB RAM. Measured with Inst_HQ_4 on Apple Silicon,
peak RSS does not depend on song length:

| Provider | 2-min song | Peak RSS |
|---|---|---|
| CPU | 55 s | 2.6 GB |
| CoreML | 31 s | 4.0 GB |

4 GB on an 8 GB machine risks heavy swapping, so 8 GB Macs use CPU. A GPU out-of-memory error retries on CPU.

**Known inefficiency.** audio-separator's MDX path runs a second "match mix" inference pass whose output is unused with
default settings (the secondary stem comes from subtraction). Skipping it would save roughly a third of MDX time but
means patching library internals; not done.

## 4. Jobs

- Table `jobs` is the queue. `Scheduler` (API process) starts each job as `set-pronto-backend run-job <id>`: one heavy
  slot (separation, rendering) and two light slots (import, model download). Jobs can depend on others
  (`depends_on`): a separation waits for its model download; if a dependency fails, dependents fail with
  `dependency_failed` and are requeued when it is retried.
- Runner → scheduler protocol: JSON lines prefixed with `@@set-pronto@@ ` on the runner's original stdout; everything
  else libraries print goes to stderr (the backend log).
- Progress is throttled (4/s from the runner, DB writes every 0.5 s) and pushed to clients via SSE `GET /events`
  (`job`, `job_progress`, `library_changed`). ETA is linear on elapsed time.
- Cancel kills the subprocess. On quit, running jobs are killed but stay `running`; the next start requeues them.
  Handlers are idempotent (work in `*.tmp`, rename at the end).
- Electron's main process follows `/events` on its own: keeps the computer awake (`powerSaveBlocker`) while any job is
  active and shows a notification when the last job of a batch finishes and the window is not focused.

## 5. Loudness, setlists and the live player

- **Normalization is the last stage.** Gain = target − integrated loudness (capped at +20 dB). A lookahead true-peak
  limiter (4× oversampled detection, 5 ms lookahead, 150 ms release) guarantees the ceiling: the smoothed gain is a
  moving average of a minimum filter twice as wide, so it can never exceed what the peak needs. Limiting lowers
  loudness, so up to two makeup passes re-measure and add the difference (tolerance 0.2 LU). Oversampling runs in
  overlapping ~6 s chunks (a 4-min song: 2.3 GB → 1.0 GB extra memory, ~10 s). With stems, the mix's gain curve is
  applied to every stem.
- Normalized renders are cached per target, so setlists with the same target share them. `renders` stores loudness
  before/after and the gain, which the setlist screen shows.
- **Prepare for the show** queues, per song, whatever is missing: separation (one consent prompt for all model
  downloads of the set) → render `normalized` (which runs key/tempo and edits on the way). While a song waits for its
  separation, the setlist shows the separation's progress.
- **Live player** is driven by a pure state machine (`features/player/machine.ts`): `ready → playing ⇄ paused`,
  then `gap` (auto-advance countdown: play now / wait) or cue the next song (stop and wait), `finished` after the last
  one. Interrupting a playing song or leaving asks first; a lock leaves only play/pause and next. Two decks
  (`features/player/decks.ts`) alternate so the next song is already loaded: a streamed `<audio>` for single-file
  songs, or for stems-mode songs every normalized stem as a Web Audio buffer started on the same audio-clock instant
  (`lib/multitrack.ts`; separate `<audio>` elements could drift apart). The show mixer (`features/player/mixer.ts`,
  unit-tested) starts each song at its saved volumes; live changes are per song, not saved, locked by the lock, and
  never interrupt the music. Decoded stems cost ~85 MB per stem for a 4-minute song (current + next song ≈ 700 MB
  with four stems), so a deck releases its buffers as soon as its song is no longer current or next. While open,
  Electron prevents display sleep.
- **Export**: job writing `<folder>/<setlist>/01 - Title.ext` as WAV 24-bit 44.1 kHz (default), WAV 16-bit
  (triangular dither), WAV 24-bit 48 kHz, or MP3 320; never overwrites an existing non-empty folder. `item_ids`
  limits it to some songs, which keep their number in the show. Optionally,
  every stems-mode song also gets `01 - Title/01 - Title - <Stem>.ext`, each stem at its show volume (ffmpeg
  `volume` filter, before dithering) so the files sum to the song; muted stems are left out. Stem file names come
  from the renderer, in the user's language.
- **Save original**: `POST /songs/{id}/save-original` copies a song's source file, byte for byte, to a path from a save
  dialog. It is a plain file copy, so it is not a job; the extension must stay the same and the library is off limits.

## 6. YouTube, updates and maintenance

- **YouTube import** (`youtube/download.py`): only single-video YouTube links are accepted (playlists are reduced to
  the video; look-alike hosts are rejected). The bundled yt-dlp downloads the best audio without re-encoding
  (`bestaudio[ext=m4a]` first), then the regular import runs with `origin = youtube` and the canonical URL. Titles
  drop "(Official Video)"-style suffixes; channels drop " - Topic"/"VEVO". yt-dlp errors map to friendly codes. The UI
  shows a one-time rights notice.
- **Update downloader**: YouTube breaks downloaders often, so this deliberately ignores the 14-day rule. It installs
  the latest yt-dlp release into `<cache>/bin` after verifying it against the release's `SHA2-256SUMS` and test-running
  it; that copy is preferred over the bundled one. The app bundle is never modified (it would break the macOS signature).
- **App updates** (`main/updates.ts`, rules in `update-policy.ts`): electron-updater against published GitHub
  Releases. Windows/Linux download in the background and install only when the user chooses to restart, never while
  the show player is open. Unsigned macOS cannot self-install, so it only shows a "new version" notice with a link.
  Development builds never check (state `disabled`). Only a strictly newer SemVer version counts (`isNewer`).
- **Version**: SemVer, single source `apps/desktop/package.json`, copied to the backend by `scripts/set-version.mjs`
  (also run by the release workflow from the tag). Shown in the "About" card of the System page.
- **Free up space** (`library/cleanup.py`): removes only files no current song setting or setlist target points at
  (old stretched/final/normalized renders, previews, temporary decodes, sources and separations of deleted songs).
  Separations of songs still in the library are kept. Refuses to run while separations/renders are running.

## 7. Editor

- Works on the **timeline** the user hears (after key/tempo). Edits are converted to source time
  (`× tempo`) only when saved, so they survive later tempo changes.
- Removed parts stay visible (greyed out), so nothing is ever lost. Operations: trim start/end, split, delete
  selection/part, per-segment fade handles, "ending" helper (2 s fade or hard stop), snapping to detected beats
  (bars drawn stronger) or a time grid.
- Playback uses Web Audio: only kept segments are scheduled, one gain curve per segment (fades + 10 ms ramps at cuts,
  matching the render). Undo/redo is a reducer where a drag counts as one step. Autosave is debounced (600 ms).
- The pure operations (`editlist.ts`, `history.ts`) are unit-tested; the smoke test drives the real editor.

## 8. Lead sheets

"Create lead sheet" writes a MusicXML file the user opens in MuseScore (free) to fix, add their solos and export a
PDF: chord symbols on every bar, rests for the beats they last, key signature, tempo, repeats and section letters.

- **Job** `leadsheet` (heavy, torch): `analysis` = beats (the `analyze` job's librosa beats, reused) + chord segments,
  cached in `peaks/chords-<sha>-<model revision>-v<N>.json` (source time). The sheet is rebuilt from it with the
  song's *current* settings on every request, so changing the key and asking again takes a moment.
- **Chords** (`leadsheet/chordnet.py`): Junyan Jiang et al., "Large-Vocabulary Chord Transcription via Chord Structure
  Decomposition" (ISMIR 2019, MIT, music-x-lab). Only the inference path is vendored (with its MIT notice): hybrid CQT
  (22050 Hz, hop 512, 288 bins) → CNN + BiLSTM per checkpoint → averaged structured outputs (triad, bass, 7th, 9th,
  11th, 13th) → HMM over the authors' "submission" chord list (25 qualities incl. inversions × 12 roots), with chord
  changes allowed only on beats. Weights come from the authors' repo pinned to a commit (raw GitHub URLs + SHA-256),
  loaded with `weights_only=True`. Runs on the CPU. Convolutions run in 1024-frame chunks (bit-for-bit the same as
  the whole-song pass; instance norm still sees the whole song): a 5-minute song needs ~0.6 GB on top of the
  ~0.5 GB of imports, instead of 2.2 GB, and takes 10–15 s (measured on Apple Silicon, not yet on the M1 8 GB).
- **Sheet** (`leadsheet/sheet.py`, pure, unit-tested): the beat grid is extended to the start and end
  (trackers start late). Time signature: 4/4, 3/4 or 6/8 chosen by the user, or "auto", which picks 3/4 over 4/4
  only when clearly more chord changes land on beat 1 of 3-beat bars (at least 6 changes, 15-point margin). 6/8 cannot
  be told from 3/4 by chord changes, so it is never auto-detected; when chosen, the tracked beat may be the eighth,
  quarter or dotted quarter (6, 3 or 2 per bar), picked by chord-change fit and then a ~2 s bar. The downbeat is the
  beat phase where most chord changes land; each bar gets its chords per tracked beat. Bars whose middle is in a
  removed part of the edit list are dropped, chords are transposed by the song's pitch (rounded) and the BPM scaled
  by its tempo (and converted to the counted beat). Key: the major scale whose diatonic chords sound longest (V of the
  relative minor counts half), minor when the relative minor chord outweighs the tonic. Spelling follows the key
  (b3, #4, b6, b7 for borrowed notes). Consecutive identical 4- or 8-bar phrases become one repeat (an offset of up
  to 3 bars is tried for intros); phrases that come back (≥ 75 % of bars equal) share a letter.
- **Writer** (`leadsheet/musicxml.py`): MusicXML 4.0 partwise (2 divisions per quarter: an eighth is 1), one treble
  part, `<time>` from the meter, metronome in quarters or dotted quarters (6/8), rests split into lengths that read
  well (groups of 3 eighths in 6/8), `<harmony>` per chord (kind + text, slash bass, 7sus4 as an added b7), rehearsal
  marks, repeat barlines (`times`), a system break every 4 bars.
- **UI**: "Lead sheet" tab. The renderer asks main for a native save dialog (`.musicxml`, starts in Documents) and
  passes the path; "Open" uses `shell.openPath`, which main only allows for `.musicxml` files.
- Not yet: auto-detecting 6/8 (needs subdivision analysis: onset energy at ⅓ vs ½ of a beat), meter changes inside
  a song, D.S./coda detection, transcribing the user's solos (planned: the user marks bars in
  the editor and only those are transcribed from the separated stem).

## 9. Practice mode

"Learn this song" ("Tirar a música") replaces the library with a DAW-like screen (`features/practice/`) that plays the
original recording. It needs no separation and ignores the song's show key/tempo, edits and volumes.

- **Audio** (`library/practice.py`): the regular `stretched` stage of the *source* at the practice key and speed, so it
  shares the cache, render job (`target: practice`) and R3 engine with everything else. At 100 % and the original key
  it is the source file itself (AIFF is decoded to WAV: Chromium cannot play it).
- **Waiting less.** Rubber Band takes 35 s for a 4-minute stereo song at 50 % (M2 Pro). While the whole song renders,
  the loop alone (≤ 58 s) comes from `GET /preview?original=true` in a few seconds. The previous audio keeps playing
  until either is ready, and the engine swaps at the same position. Excerpt and whole song agree within 1 ms.
- **Cancelling and disk.** A newer request cancels a practice render still running. The last 4 whole-song renders per
  song are kept (~110 MB or more each); renders the show uses are never pruned.
- **Time** is source seconds everywhere (loop, cursor, waveform), so nothing moves when the speed changes.
- **Loop** (`loop.ts`, pure, unit-tested; `engine.ts`, Web Audio): the loop is copied to its own looping buffer whose
  last 10 ms blend into what precedes its start, so it repeats without gap or click. Started before the loop, playback
  leads into it. Not yet measured on 8 GB: a song at 50 % decodes to twice its length (~170 MB for 4 minutes), and
  both versions are in memory during a swap.

## 10. Song information

`GET /songs/{id}/info` (the "Information" tab, also the key under the title and next to the pitch controls).

- **Key and tuning** (`audio/key.py`, librosa, no model): part of the light `analyze` job that also finds the beats,
  cached in `peaks/key-<sha>-v<N>.json`; about 1 s on top of decoding. Songs analyzed by an older version get it when
  first asked for. Tuning-corrected CQT chroma, averaged over the song, is matched first against Temperley's profiles
  (which notes) and then, between that key and its relative, against Albrecht & Shanahan's (which tonic). On 52
  synthesized progressions: same notes 51, exact mode 43 (the rest are ambiguous loops such as Cm–Ab–Eb–Bb), tuning
  52. Not measured on real recordings yet. Noise and drums alone give no key.
- If the lead sheet's chords exist, the key comes from them (`leadsheet/sheet.py`), so both always agree.
- The user can correct the key (`songs.key_json`, key of the original; empty = detected). It wins over both and is the
  key signature of new lead sheets, transposed with the song.
- Note names, transposition, relative key and the chords of a key are worked out in the renderer (`lib/music.ts`,
  unit-tested), spelled like the lead sheets.

## 11. Data model

| Table | Key columns |
|---|---|
| `sources` | `sha256` PK, ext, original_filename, origin, origin_url, duration_s, sample_rate, channels, imported_at |
| `songs` | `id`, `source_sha256`, title, artist, separation_mode, quality, pitch_semitones, tempo_ratio, preserve_formants, edits_json, stem_volumes_json, practice_json, key_json, bpm, timestamps |
| `separations` | UNIQUE(source_sha256, model_id, model_version), status, stems_json |
| `renders` | `cache_key` PK, song_id, kind, path, params_json, lufs/tp before/after, gain_db, last_used_at |
| `setlists` | `id`, name, between_songs, gap_s, target_lufs, target_tp |
| `setlist_items` | `id`, setlist_id, song_id, position, between_override |
| `jobs` | `id`, type, status, payload_json, result_json, progress, eta_s, attempts, batch_id, depends_on, error_code, timestamps |
| `installed_models` | model_id, files, size_bytes, installed_at |
| `settings` | key, value_json |

Migrations run with foreign keys off (checked with `PRAGMA foreign_key_check` before each commit) because SQLite
can only change a CHECK constraint by rebuilding the table, and dropping `songs` with keys on would cascade.

Library layout: `sources/<sha256><ext>` (original, never modified), `stems/<key>/{instrumental,vocals}.wav` (stems
mode: one file per stem), `renders/stemmix/<key>.wav`, `renders/normalized/<key>/<stem>.wav`,
`peaks/source-<sha>.json` and `peaks/stem-<key>-<stem>.json` (min/max at 50 per second). Songs keep a reference to their
source, so importing the same file twice reuses it.

Edit list: `{version: 1, segments: [{src_start, src_end, fade_in_s, fade_out_s}]}`. Undo/redo is a command stack
in the renderer. On startup, `running` jobs go back to `queued`.

## 12. Milestones

1. **Skeleton and distribution.** Electron, sidecar lifecycle, i18n, logging, migrations, PyInstaller build that
   includes torch, bundled ffmpeg/yt-dlp, CI plus tag releases for all OSes. Done when: the .dmg runs on the M1 and
   shows "Backend OK · Device: MPS".
2. **Import, vocal removal, Model Manager, job queue.** ✅
3. **Pitch/tempo and editor.** ✅
4. **Setlists, normalization, live player, export.** ✅
5. **YouTube import, updates, polish, README with screenshots.** ✅
6. **Instrument separation (stems), per-stem volumes, show mixer, stems export.** ✅
7. **Lead sheets.** Chords, bars, key and sections to MusicXML ✅. Next: notes for the bars the user marks.
8. **Practice mode.** Loop, speed and key on the original ✅.

## Risks

- yt-dlp warns that YouTube extraction without a JavaScript runtime is deprecated. Downloads work today; if they stop,
  "Update downloader" is the first fix and bundling a runtime (Deno) the next step.

- PyInstaller size and time with torch/numba/onnxruntime (measured in M1).
- Roformer ("Best") on 8 GB: shown with a low-memory warning below 16 GB (`min_ram_gb`); not yet measured on 8 GB.
- Demucs on 8 GB (`min_ram_gb: 8`) and the show's decoded stems (~700 MB for two 4-minute, 4-stem songs) are not yet
  measured on the M1 8 GB target.
- Rubber Band on Linux is built from source in CI (static, WAV-only libsndfile); it only runs where CI runs it.
