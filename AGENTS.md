# AGENTS.md

Guidance for AI coding agents (and humans) working on **Set Pronto**.

## What this is

A local desktop app (Electron + Python sidecar) that prepares songs for live shows:
import → remove vocals → pitch/tempo → edit → setlists (normalized) → live player → export, plus lead sheets
(chords → MusicXML) and a practice mode to learn a song by ear (loop, slow down, change key).
No server, no accounts, no cloud. Architecture, data model and milestones: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
The README is the **user guide, in English**, for a non-technical reader; developer docs are in
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Keep README screenshots in `docs/screenshots/` current when the UI changes
(the smoke test writes fresh ones).

**The end user is a non-technical musician on a MacBook Pro M1 with 8 GB RAM.** Every
decision favors simplicity, clear feedback and safe defaults. Technical concepts (LUFS,
semitones, sample rate, model names) are hidden behind good defaults and an "Advanced" section.

## Repository layout

- `apps/desktop/`: Electron app (`src/main`, `src/preload`, React renderer in `src/renderer`, shared types in `src/shared`)
- `apps/desktop/resources/`: bundled at build time (`backend/` from PyInstaller, `bin/` from fetch-binaries; both git-ignored)
- `backend/`: Python 3.12 FastAPI sidecar (`set_pronto/`), tests in `backend/tests/`
- `apps/desktop/scripts/`: build helpers (API types, bundled binaries, backend freeze)
- `site/`: the public website (GitHub Pages), one static page per app language, built by `site/build.mjs` without dependencies
- `.github/workflows/`: CI (tests), pages (website), create-release (manual: commit a version, tag it) and release (installers on `v*` tags)

## Commands

```bash
pnpm install                       # JS deps (root workspace)
pnpm dev                           # Electron + Vite, runs the backend from source via uv
pnpm typecheck && pnpm test        # renderer/main checks and unit tests
pnpm gen:api                       # regenerate renderer API types after changing backend routes
pnpm fetch-binaries                # download ffmpeg, yt-dlp, rubberband (macOS/Windows) into resources/bin
apps/desktop/scripts/build-rubberband-linux.sh   # Linux only: build rubberband from pinned sources
pnpm build:backend                 # PyInstaller onedir → apps/desktop/resources/backend
pnpm dist                          # installers for the current OS (needs the two above)
pnpm set-version 1.2.0             # SemVer app version, copied to the backend (release tags are v<version>)
pnpm --filter desktop build && pnpm --filter desktop smoke <audio> <work-dir>
                                   # drive the real app: import → remove vocals → play (Playwright)
pnpm build:site                    # website → site/dist (fails if an app language is not translated)

cd backend
uv sync                            # Python deps
uv run pytest                      # backend tests
uv run ruff check . && uv run ruff format --check .
uv run set-pronto-backend serve --port 8765 --token dev   # run the sidecar alone
uv run set-pronto-backend selftest # all processing modules import (also run on the frozen build)
```

## Rules

- **User-facing text**: every string goes through i18n (`apps/desktop/src/i18n/{pt-BR,en}.json`).
  pt-BR is the default. Add keys to both files. Never show stack traces; backend errors carry an
  `error_code` that maps to an i18n message, with details going to the log file.
- **Website**: a new app language also needs `site/locales/<code>.json` and its screenshots; keep the text true to what
  the app does. See "Website" in docs/DEVELOPMENT.md.
- **Licenses of native code**: anything loaded *in-process* must be GPL-3.0-compatible (GPL-2.0-only is
  not). GPL tools that are not compatible in-process (Rubber Band bindings) run as separate processes.
- **Audio pipeline invariants** (see ARCHITECTURE §2):
  - Separation always reads the original, unprocessed source file.
  - Every processing stage is content-addressed (cache key = hash of input key + params); never recompute.
  - Edit lists are stored in **source time**; the editor works in timeline time (`source / tempo`).
  - Pitch/tempo always uses Rubber Band R3 (previews too).
  - Anything that processes a whole song in memory must work on 8 GB: chunk large intermediates
    (see true-peak oversampling in `audio/loudness.py`) and keep it in a job subprocess.
- **Live player**: behaviour changes go through `features/player/machine.ts` (unit-tested), never
  ad hoc in the component. Anything that can interrupt music while it plays must ask first.
  - Loudness normalization is the **last** step; with stems, compute gain on the mix and apply it to every stem.
- **Jobs**: heavy work (separation, rendering) runs as a job in a `run-job` subprocess, never in
  the API process or the renderer. Only one heavy job at a time (8 GB RAM target).
- **New job types**: add a handler in `backend/set_pronto/jobs/handlers/`, register it in
  `jobs/runner.py` (HANDLERS) and `jobs/protocol.py` (JOB_CLASSES), and label it in the jobs i18n keys.
- **New models**: add them to `separation/registry.yaml` with pinned revision + SHA-256 + size; never point at a branch.
- **Imports**: torch, audio-separator, librosa, etc. are imported lazily inside job code so the
  API starts fast.
- **Security**: the backend binds to 127.0.0.1 only and requires the per-launch token
  (`X-Set-Pronto-Token`). The renderer stays sandboxed with `contextIsolation`; expose only
  minimal functions through the preload bridge.
- **Dependencies**: pin exact versions. pnpm (`minimumReleaseAge`) and uv (`exclude-newer`) enforce a
  14-day minimum release age; binaries in `scripts/fetch-binaries.mjs` are pinned by SHA-256. TypeScript
  stays on 6.x (openapi-typescript needs the JS compiler API that TS 7 removed). Ask before
  adding heavy dependencies (they all end up in the installer).
- **Frozen build**: code paths that compile at run time (numba via librosa/limiter) must be
  exercised in `set-pronto-backend selftest`, not just imported.
- **Tests**: audio-pipeline logic (normalization math, edit-list rendering, cache keys) needs
  unit tests with short generated fixtures; no large binary fixtures in git.
- **Network**: the only outbound calls are model downloads (after consent), YouTube downloads, yt-dlp updates and
  app update checks. Tests must never hit the network (use fakes, e.g. `tests/fake_ytdlp.py`).
- **Git**: small, readable commits with an imperative subject. Update README and ARCHITECTURE
  when a milestone changes behavior or structure. Never commit models, binaries or build output.
- **License**: GPL-3.0. Check new dependencies for compatibility.
