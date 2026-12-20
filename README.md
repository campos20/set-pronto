# Set Pronto

Get your songs ready for the show: remove the vocals (or separate the instruments), change the key and tempo, cut
what you don't need, build a setlist with matched volume and play it all in a mode made for the stage. It also
helps you learn a song by ear and writes a lead sheet with its chords. Everything runs on your computer, with no account and no internet (only
the first time, to download the AI models).

Website: [campos20.github.io/set-pronto](https://campos20.github.io/set-pronto/) (Portuguese) ·
[English](https://campos20.github.io/set-pronto/en/)

![Show mode](docs/screenshots/5-modo-show.png)

## Installing

Download the installer for the latest version:

- **Mac (Apple Silicon):** [Set-Pronto-mac.dmg](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-mac.dmg)
- **Windows:** [Set-Pronto-windows.exe](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-windows.exe)
- **Linux:** [Set-Pronto-linux.AppImage](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-linux.AppImage) or [Set-Pronto-linux.deb](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-linux.deb)

Test versions are on [Releases](https://github.com/campos20/set-pronto/releases), marked as *Pre-release*.

**Mac (Apple Silicon: M1, M2, M3…).** Open the `.dmg` file and drag **Set Pronto** into **Applications**.
Because the app is not signed by Apple yet, the first time you open it the Mac may say it "is damaged" or "can't be
opened". If that happens, open **Terminal** and paste:

```bash
xattr -cr "/Applications/Set Pronto.app"
```

If it still doesn't open: **System Settings → Privacy & Security → Open Anyway**.
It needs **macOS 14 (Sonoma) or newer**: on older versions, vocal removal doesn't work. To update: **System
Settings → General → Software Update**. Macs with Intel processors are not supported.

**Windows.** Open the `.exe`. If you see "Windows protected your PC", click **More info → Run anyway**.

**Linux.** Use the `.AppImage` or the `.deb`.

**Check your download (optional).** Every installer is built by GitHub from the public source code, and GitHub keeps
a signed record of it. To confirm that the file you downloaded is the original one, install the
[GitHub command line tool](https://cli.github.com/) and run:

```bash
gh attestation verify Set-Pronto-mac.dmg --repo campos20/set-pronto
```

(Use the name of the file you downloaded.) If it says the verification succeeded, the file came from this project and
was not changed.

## Using it

### 1. Add songs

In **Songs**, drag files (MP3, WAV, FLAC, M4A…) onto the dashed area, click **Choose songs…** or paste a YouTube
link and click **Download**. The first time you use YouTube, the app reminds you that you are responsible for
having the right to use the content.

Just want the song file? Open the song and click **Save original…** to save a copy anywhere you like. It's the same
file you added or downloaded, with nothing changed, and you don't need to remove the vocals first.

### 2. Remove the vocals

In the **Vocals** tab, choose **Remove all vocals** (only the instrumental is left) or **Remove the lead vocal
only** (keeps the backing vocals) and click **Remove vocals**. The first time, the app asks to download the AI model
(59 MB). Then listen to the result: **Original**, **No vocals** or **Vocals only**.

![Remove the vocals](docs/screenshots/1-tirar-a-voz.png)

On a Mac with 8 GB of memory, each 4-minute song should take about 2 to 3 minutes. You can keep using the app in the
meantime; it lets you know when it's done.

#### Or separate the instruments

Want to turn down just the drums, take out the bass so you can play over it, or keep the vocals quiet as a guide?
Choose **Separate the instruments** and click **Separate instruments**. The song is split into four parts:
**Vocals**, **Drums**, **Bass** and **Other instruments** (the first time, the app downloads an 84 MB model).

Then, in **Volume of each part**, play the song and raise or lower each part's slider, like on a mixing desk. The
mark in the middle of the slider is the original volume (100%) and the colored bar next to it shows the part's
sound. **M** (mute) takes the part out of the mix and **S** (solo) lets you hear one part on its own (just for
listening; it doesn't change the show). Double-click a slider to go back to 100%. The volumes are saved with the
song and are used in the show and when exporting.

![Separate the instruments](docs/screenshots/6-instrumentos.png)

### 3. Change the key and tempo

In the **Key and tempo** tab, use **−** and **+** to change the key (in semitones) and the slider to change the
tempo. Click **Listen to preview** to hear 20 seconds before applying, and **Listen to the original** to compare.
When it sounds right, click **Apply**. Very large changes make the sound artificial; the app warns you.

![Key and tempo](docs/screenshots/2-tom-e-andamento.png)

### 4. Edit

In the **Edit** tab:

- Click the timeline to place the cursor and use **Start here** and **End here** to cut the beginning and the end.
- **Split** (key **S**) splits the song; drag to select a part and **Delete** (key **Delete**) removes that part.
- For songs that end in a fade, place the cursor and use **Fade-out ending** or **Hard stop**.
- Drag the small blue squares at the top to adjust fades.
- The top bar works like in a recording program: **⏮** goes back to the start, **▶** plays, **⟳** loops the
  selection, **Snap** makes cuts land on the song's beat, and **−**, **+** and **Fit** change the zoom.
- Made a mistake? **Cmd+Z** (Mac) or **Ctrl+Z** (Windows) undoes it.

Nothing is really deleted: removed parts turn gray and can be brought back at any time. Click **Render and listen**
to hear the final version.

![Edit](docs/screenshots/3-editar.png)

### 5. Build the setlist

In **Setlists**, create a setlist, add songs and drag them to change the order. Choose what happens between songs:
**Stop and wait** (the next one only starts when you press ▶) or **Continue automatically** (after a few seconds).
Click **Prepare for the show**: the app does everything that's left and gives every song the same volume.

![Setlist](docs/screenshots/4-setlist.png)

### 6. Play the show

When the setlist is ready, click **Play the show**. The screen shows the current song, how much time is left and
what's next.

- **Space** plays and pauses; **→** goes to the next song and **←** goes back.
- So the music doesn't stop by accident, the app asks before changing songs or leaving.
- **Lock** leaves only play/pause and next.
- The screen doesn't turn off while show mode is open.
- In songs with separated instruments, **Volume of each part** appears on the right, below the song list: you can
  change the volumes during the show with the same controls. Double-click a slider to go back to 100%. This only
  applies to that show; next time the volume saved with the song is back.

![Volume of each part during the show](docs/screenshots/7-volume-no-show.png)

### 7. Export (optional)

On a ready setlist, **Export files…** creates a folder with the numbered songs (`01 - Song.wav`, …) in WAV or MP3,
to use on another device.

All the songs are included. To leave some out, uncheck them in the list; the others keep their number in the show.

If the setlist has songs with separated instruments, check **Also export each instrument separately**: each of those
songs gets a folder with one file per part (`01 - Song/01 - Song - Drums.wav`, …), at the show's volume. Muted
parts are left out.

### 8. Create a lead sheet with chords (optional)

In the **Lead sheet** tab, click **Create lead sheet** and choose where to save it. The app listens to the song and
writes the chords bar by bar, with the key and tempo, and marks the parts that repeat with repeat signs and letters
(A, B…). The first time, it downloads a small AI model (29 MB); after that, a 4-minute song usually takes less than
half a minute.

The lead sheet follows the key and tempo you chose, and the parts cut in the editor are left out. Changed the key?
Click **Create again**: it's almost instant.

The file (`.musicxml`) opens in [MuseScore](https://musescore.org), which is free. There you can fix whatever you
need, write the notes of your solos, replace the part letters with names like "Chorus" and export a PDF
(**File → Export → PDF**). It's a draft: check the chords by listening to the song.

The app tells 4/4 from 3/4 (waltz) on its own. If the bars come out wrong, or the song counts in groups of three
("one-two-three, four-five-six"), open **Advanced** before creating it and choose the time signature: 4/4, 3/4 or 6/8.

![Lead sheet](docs/screenshots/8-partitura.png)

### 9. Learn a song by ear (optional)

Still learning the song? Select it and click **Learn this song**, at the top. You don't need to remove the vocals or
prepare anything first: it plays the original recording in a screen that works like a recording program.

- **Repeat a hard part:** drag over it on the waveform. It plays over and over, without a gap, so you can play along
  until it's right. Drag the yellow edges to adjust it. You can also mark it while listening: press **A** where it
  starts and **B** where it ends. **Repeat** (key **L**) turns the repetition on and off.
- **Slow down:** use the **Speed** slider (50% to 120%). The key stays the same.
- **Change the key:** use **−** and **+** in **Key** if you won't play it in the original one.
- **Snap** makes the part start and end on the beat, so the repetition keeps the rhythm.
- **Space** plays and pauses, **←** and **→** jump 5 seconds, and **−**, **+** and **Fit** change the zoom.

When you change the speed or key, the music keeps playing as it was and switches by itself when the new version is
ready: a few seconds for the repeated part, up to about a minute for the whole song. The app remembers the part, speed
and key of each song. Nothing here changes how the song plays in the show.

![Learn a song](docs/screenshots/9-tirar-a-musica.png)

### 10. See the song's key, tempo and other information

The **Information** tab shows the **key**, the chords that belong to it, the **tempo** and the length, both in the
original recording and as the song will play in the show. It also shows the **tuning** (useful when your instrument
sounds slightly off against an old recording), which setlists the song is in, and where it came from.

The key and tempo also appear under the song's title, and the **Key and tempo** tab shows the resulting key as you
change it ("A" instead of just "+2"). They are estimates: if the key sounds wrong, click **Correct** and choose the
right one (it is often the **relative key**, which uses the same notes). New lead sheets use it too. When you create a lead sheet, its chords make the key more precise.

![Song information](docs/screenshots/10-informacoes.png)

## Common problems

| Problem | What to do |
|---|---|
| YouTube downloads stopped working | **System → Update the downloader**. |
| The disk is getting full | **System → Free up space** deletes only old versions that aren't in use. |
| Removing vocals is very slow | Use **Fast** quality (the default). "Best quality" is much slower. |
| I changed a part's volume and the setlist is no longer ready | That's normal: click **Prepare for the show** again. It's quick, because only the mix is redone. |
| **Open lead sheet** does nothing | Install [MuseScore](https://musescore.org) (free), which opens `.musicxml` files. |
| Something went wrong | **System → Copy diagnostic info** and **Open logs**, and send both to whoever maintains the app. |
| Which version do I have? | It's shown in **System → About Set Pronto**, where you can also **Check now** for a new version. |
| I want the app in another language | **System → Language**. |
| A new version is out | On Windows and Linux, the app downloads it by itself and shows **Restart and update**. On Mac, it shows **Download new version**; install it like the first time. |

## Where files are kept

| What | Mac | Windows | Linux |
|---|---|---|---|
| Songs and setlists | `~/Library/Application Support/Set Pronto/library` | `%APPDATA%\Set Pronto\library` | `~/.config/Set Pronto/library` |
| AI models and updated downloader | `~/Library/Caches/Set Pronto` | `%LOCALAPPDATA%\Set Pronto\Cache` | `~/.cache/Set Pronto` |
| Logs | `~/Library/Logs/Set Pronto` | `%APPDATA%\Set Pronto\logs` | `~/.config/Set Pronto/logs` |

**System → Open songs folder** opens the first one.

## For developers

Contributions are welcome. Set Pronto is an Electron app (React + TypeScript) with a Python 3.12 backend that runs
on your machine; there is no server.

You need [Node 24](https://nodejs.org), [pnpm 12](https://pnpm.io/installation) and
[uv](https://docs.astral.sh/uv/getting-started/installation/) (it installs Python for you). Then:

```bash
git clone https://github.com/campos20/set-pronto.git
cd set-pronto
pnpm install                 # JavaScript dependencies (also downloads Electron)
(cd backend && uv sync)      # Python dependencies, including torch (large download)
pnpm fetch-binaries          # ffmpeg, yt-dlp and Rubber Band (macOS/Windows)
apps/desktop/scripts/build-rubberband-linux.sh   # Linux only, instead of the Rubber Band download
pnpm dev                     # start the app; the backend runs from source
```

Before opening a pull request, run the checks:

```bash
pnpm typecheck && pnpm test                                                       # desktop app
(cd backend && uv run pytest && uv run ruff check . && uv run ruff format --check .)  # backend
```

More in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) (end-to-end smoke test, installers, releases),
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (how it works) and [AGENTS.md](AGENTS.md) (project rules: translations,
licenses, audio pipeline, dependencies).

## Why is it free?

I created this app because my wife needed something similar, and so did my father, who is also a musician, and some of
my musician friends. I built it for personal use and made it available so they could use it too. The full story is on
the [website](https://campos20.github.io/set-pronto/en/#why-free).

If it helps you, you can [sponsor the project on GitHub](https://github.com/sponsors/campos20). It is optional.

## License

[GPL-3.0](LICENSE). Bundled third-party programs: [THIRD_PARTY_NOTICES.md](apps/desktop/resources/THIRD_PARTY_NOTICES.md).
