# Set Pronto

Prepare backing tracks for live shows: import a song, remove the vocals, change pitch or tempo, trim it,
build normalized setlists and play them on stage. Everything runs locally: no accounts, no cloud.

> **Status: milestone 4.** Add songs from your computer, remove their vocals (all vocals, or only the lead vocal),
> change key and tempo, edit them (trim, cuts, fades, clean endings), build setlists with matched volume, play the
> show in a distraction-free player, and export the files. YouTube import and automatic updates come next.
> See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

The first vocal removal downloads an AI model (59 MB for the fast quality) and asks before doing it. On an 8 GB
Apple Silicon Mac, a 4-minute song takes about 2 minutes. You can keep using the app, and it will tell you when it's done.

## Installing (developer builds)

Download the installer for your system from [Releases](https://github.com/campos20/set-pronto/releases).
Builds are **not signed** yet, so the operating system will warn you the first time.

### macOS (Apple Silicon only: `…-mac-arm64.dmg`)

Intel Macs are not supported: PyTorch, which the AI vocal removal needs, no longer ships for them.

1. Open the `.dmg` and drag **Set Pronto** to **Applications**.
2. Remove the download quarantine flag (otherwise macOS says the app "is damaged"):
   ```bash
   xattr -cr "/Applications/Set Pronto.app"
   ```
3. Open the app. If macOS still blocks it: **System Settings → Privacy & Security → Open Anyway**.

Updates on macOS: unsigned apps cannot update themselves. Download the new `.dmg` and repeat the steps.

### Windows (`…-win-x64.exe`)

SmartScreen shows "Windows protected your PC": click **More info → Run anyway**. Installs per user, no admin needed.

### Linux (`.AppImage` or `.deb`)

```bash
chmod +x Set\ Pronto-*.AppImage && ./Set\ Pronto-*.AppImage
# or
sudo apt install ./Set\ Pronto-*.deb
```

## Where things are stored

| What | macOS | Windows | Linux |
|---|---|---|---|
| Songs and database | `~/Library/Application Support/Set Pronto/library` | `%APPDATA%\Set Pronto\library` | `~/.config/Set Pronto/library` |
| AI models (re-downloadable; **Modelos de IA** screen) | `~/Library/Caches/Set Pronto/models` | `%LOCALAPPDATA%\Set Pronto\Cache` | `~/.cache/Set Pronto` |
| Logs (**Help → Open logs**) | `~/Library/Logs/Set Pronto` | `%APPDATA%\Set Pronto\logs` | `~/.config/Set Pronto/logs` |

## Development

Requirements: Node 24, pnpm 12, [uv](https://docs.astral.sh/uv/). Contributor and agent rules: [AGENTS.md](AGENTS.md).

```bash
pnpm install                 # JS deps (also downloads the Electron binary)
(cd backend && uv sync)      # Python 3.12 deps, including torch
pnpm dev                     # run the app (backend runs from source)

pnpm typecheck && pnpm test                         # desktop checks
(cd backend && uv run pytest && uv run ruff check .) # backend checks
```

Building installers locally (on the OS you are targeting; PyInstaller does not cross-compile):

```bash
pnpm fetch-binaries   # ffmpeg, ffprobe, yt-dlp (SHA-256 verified)
pnpm build:backend    # frozen backend → apps/desktop/resources/backend (~570 MB, mostly torch)
pnpm dist --mac --arm64   # or --win / --linux; output in apps/desktop/release
```

### Releasing

Push a tag (`git tag v0.1.0 && git push origin v0.1.0`). The tag sets the app version (`v0.1.0-rc1` → `0.1.0-rc1`). GitHub Actions builds macOS (Apple Silicon), Windows
and Linux installers and attaches them to a **draft** release. Review it and publish.

Signing is ready to switch on: add the `MAC_CSC_LINK`, `MAC_CSC_KEY_PASSWORD`, `APPLE_ID`,
`APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID`, `WIN_CSC_LINK`, `WIN_CSC_KEY_PASSWORD` secrets (see
`apps/desktop/electron-builder.config.cjs`).

## License

[GPL-3.0](LICENSE). Bundled third-party software: [THIRD_PARTY_NOTICES.md](apps/desktop/resources/THIRD_PARTY_NOTICES.md).
