# Set Pronto: Architecture

Status: approved v1 plan. Update this file when structure or behavior changes.

## Decisions

| Topic | Decision |
|---|---|
| Primary target | macOS arm64 (MacBook Pro M1, 8 GB RAM). Windows x64 and Linux x64 must build and run. No Intel macOS build: PyTorch has no x86_64 macOS wheels after 2.2. |
| UI language | pt-BR default, English selectable. |
| v1 scope | Vocal removal only: modes `instrumental` and `keep_backing_vocals` (karaoke models). The vocals stem is kept and can be played or exported as a guide. Stems-ready data model. |
| Live output | System default output (headphone out to PA). One output abstraction so a device picker can be added later. |
| Working format | 44.1 kHz float32 WAV internally. |
| Export | WAV 44.1 kHz 24-bit default. Options: 48 kHz, 16-bit, MP3 320. Numbered files per setlist. |
| Loudness | −14 LUFS integrated, −1 dBTP (Advanced). |
| Pitch/tempo UI | Pitch −6…+6 st, tempo 80–120 %. Warning at \|pitch\| ≥ 4 or tempo < 85 % / > 115 %. Formants preserved by default. |
| Between songs | Stop and wait (default) or auto-advance with a gap (default 3 s). Per setlist, per-song override. |
| Storage | Library + DB in the app-data folder (`~/Library/Application Support/Set Pronto/library` on macOS), reachable via "Open songs folder" and movable in Settings. Not `~/Documents`: it is privacy-protected on macOS, so first access blocks on a permission prompt, repeated after every ad-hoc signed update. Models in the OS cache dir. Logs in the OS log dir. |
| Distribution | Developer-installed, unsigned (macOS ad-hoc signed). Auto-update on Windows/Linux; "new version" notice on macOS. Signing hooks env-gated in CI. |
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
Bundled binaries: ffmpeg, yt-dlp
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
stems/<key>/{instrumental,vocals}.wav
  │ pitch/tempo (pylibrb R3)                  key = stem + pitch + tempo + formant
  ▼
stretched/<key>.wav
  │ edit list (segments, fades, 10 ms join crossfades)
  ▼
renders/<key>.wav ──LUFS/TP──► gain ──► true-peak limiter
  ▼
normalized/<render_key>__<target>.wav
```

- Separation reads the original source. Pitch/tempo reuse stems. Edits reuse the stretched file.
- Edits are stored in **source time** and displayed scaled by tempo.
- Preview: ~20 s excerpt around the playhead, rendered with the faster R2 engine. Final render uses R3.
- With stems, gain is computed on the mix and applied to every stem.

## 3. Models

`backend/set_pronto/separation/registry.yaml` lists each model: `id, version, label_key, mode (instrumental|karaoke),
tier (fast|best), engine, arch, entry_file, outputs, engine_passes, min_ram_gb, license, source_url, files`.
Adding an entry makes it appear in the Model Manager without UI changes. The registry allows one model per mode/tier.

| Mode | Fast (default) | Best |
|---|---|---|
| instrumental | UVR-MDX-NET-Inst_HQ_4 (ONNX, 59 MB) | BS-Roformer viperx ep_317 (639 MB) |
| karaoke (keep backing vocals) | UVR_MDXNET_KARA_2 (ONNX, 53 MB) | Mel-Roformer karaoke aufr33/viperx (913 MB) |

**Sources.** Weights come from the Hugging Face Hub (`nomadkaraoke/public_uvr_models`, maintained by the
audio-separator author), pinned to a commit. The Roformer YAML configs and the three UVR parameter tables
audio-separator needs are only published on GitHub, so they are pinned to immutable URLs (release assets / a commit).
Every file has a SHA-256 in the registry, verified before the file is moved into place. Downloads resume after
interruption (`.part` + HTTP Range). Files sit flat in `<cache>/models`, where audio-separator finds them and never
downloads anything itself, so separation works offline.

**Adapter.** `SeparatorAdapter.separate(audio_path, out_dir, progress) -> {stem: path}`. The audio-separator adapter
reports progress by intercepting the engine's `tqdm` loops (`engine_passes` splits it across passes).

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

## 5. Data model

| Table | Key columns |
|---|---|
| `sources` | `sha256` PK, ext, original_filename, origin, origin_url, duration_s, sample_rate, channels, imported_at |
| `songs` | `id`, `source_sha256`, title, artist, separation_mode, quality, pitch_semitones, tempo_ratio, preserve_formants, edits_json, bpm, timestamps |
| `separations` | UNIQUE(source_sha256, model_id, model_version), status, stems_json |
| `renders` | `cache_key` PK, song_id, kind, path, params_json, lufs/tp before/after, gain_db, last_used_at |
| `setlists` | `id`, name, between_songs, gap_s, target_lufs, target_tp |
| `setlist_items` | `id`, setlist_id, song_id, position, between_override |
| `jobs` | `id`, type, status, payload_json, result_json, progress, eta_s, attempts, batch_id, depends_on, error_code, timestamps |
| `installed_models` | model_id, files, size_bytes, installed_at |
| `settings` | key, value_json |

Library layout: `sources/<sha256><ext>` (original, never modified), `stems/<key>/{instrumental,vocals}.wav`,
`peaks/source-<sha>.json` and `peaks/stem-<key>-<stem>.json` (min/max at 50 per second). Songs keep a reference to their
source, so importing the same file twice reuses it.

Edit list: `{version: 1, segments: [{src_start, src_end, fade_in_s, fade_out_s}]}`. Undo/redo is a command stack
in the renderer. On startup, `running` jobs go back to `queued`.

## 6. Milestones

1. **Skeleton and distribution.** Electron, sidecar lifecycle, i18n, logging, migrations, PyInstaller build that
   includes torch, bundled ffmpeg/yt-dlp, CI plus tag releases for all OSes. Done when: the .dmg runs on the M1 and
   shows "Backend OK · Device: MPS".
2. **Import, vocal removal, Model Manager, job queue.** ✅
3. **Pitch/tempo and editor.**
4. **Setlists, normalization, live player, export.**
5. **YouTube import, updates, polish, README with screenshots.**

## Risks

- PyInstaller size and time with torch/numba/onnxruntime (measured in M1).
- Roformer ("Best") on 8 GB: shown with a low-memory warning below 16 GB (`min_ram_gb`); not yet measured on 8 GB.
- pylibrb wheel availability. Fallback: the rubberband CLI.
