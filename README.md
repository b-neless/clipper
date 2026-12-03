# Waver

A local-first game clipper and clip editor for Windows. Waver keeps the last moments of your game in a replay buffer. Press **F8** after something good happens and the clip is saved, ready to trim, edit and share. There's no account, no ads and no uploads, and your clips are plain MP4 files in a normal folder.

> **Status:** version 2.0. The Windows capture code (screens, windows, per-app audio, hotkeys, tray) has been written against the documented Windows APIs, but this release was built and tested on Linux in *preview mode*, which records test pictures and tones. Please read [Known issues](docs/KNOWN_ISSUES.md) before relying on it for something you can't replay.

## What it does

**Capture**
- Replay buffer: saves the last 5 seconds to 10 minutes. There are two clip keys, one for a normal clip and one for a long clip.
- Saves an optional few seconds after the key press too, for when you press it early.
- Several screens at once. One key press saves a separate video per screen.
- Single app windows, such as just Roblox or just a browser window, even with other windows on top.
- Separate audio tracks inside the same MP4: *Game & PC*, *Discord*, *Mic*, plus any app you add.
- Full recordings, either when you press the record key or automatically for every game session. Bookmark key and screenshots add markers while recording.
- Game detection (about 90 known games plus anything in Steam, Epic, Riot or Xbox folders). Clips are filed per game, and the buffer can run only while a game is open.
- Encoders: NVIDIA NVENC, AMD AMF, Intel Quick Sync or CPU, with H.264, HEVC or AV1. Waver tests which ones actually work when it starts.

**Library**
- Grid or list view with hover previews. Group clips by day, sort them, filter by game, kind or text, or use smart searches like `longer than 30s` and `favorites`.
- Folders (drag clips onto them), favourites, notes, custom thumbnails and multi-select.
- Copy a clip as a file and paste it straight into Discord. Export several at once for Discord, or combine them into one video.
- Recently Deleted keeps clips for 30 days. Optional automatic cleanup shows exactly what it would remove and never touches favourites, folder items or edits.
- Storage page with usage by kind and game. Performance page with real FFmpeg numbers: FPS, encoder speed, dropped frames and bitrate.

**Editor**
- Split, cut and trim, set a speed per part (0.25× to 4×), undo and redo. Edits autosave and come back when you reopen the clip.
- Per-track volume, mute a whole track, or drag across a track to mute just that part.
- Text, image, GIF and sticker overlays, and sound effects. Twelve built-in sounds are included and you can import your own.
- Looks (colour presets plus brightness, contrast and saturation) and fade in or out.
- 9:16, 1:1 and 4:5 crops with a draggable frame.
- Export to MP4 (H.264 or HEVC), WebM, GIF or MP3. You can pick resolution, quality and frame rate, keep the tracks separate or mix them, and fit the file under a size such as Discord's 10 MB.
- **Quick trim** saves the start and end instantly without re-encoding. **For Discord** makes a small MP4 in one click.

**Everywhere**
- Command palette (Ctrl+K) for pages, settings, themes and clips.
- Eleven themes, plus density, corner radius, motion, font size and accent colour.
- Sound packs for clip, screenshot and other events, or your own sounds.
- An optional "Pulse" pop-up confirms a save without stealing focus.
- Tray icon, start with Windows, keep recording when the window is closed.
- Auto-update from this GitHub repo.

## Install (one time)

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/). Tick **"Add python.exe to PATH"**.
2. Install **FFmpeg 8.1 or newer** from a terminal. Window capture needs 8.1. If you skip this step, Waver offers an *Install FFmpeg* button.
   ```
   winget install Gyan.FFmpeg
   ```
3. Download this repo (**Code → Download ZIP**) and unzip it anywhere, for example `Documents\Waver`.
4. In that folder, run:
   ```
   python clipper.py
   ```
   The first start installs the Python packages it needs, which takes about a minute. A short setup asks for a quality preset, your clip key, audio tracks and a theme.

After that, double-click **Waver.bat** to open it without a console window.

## Default keys

| Key | Does |
|---|---|
| F8 | Save clip (default 30 s) |
| Shift+F8 | Save long clip (default 2 min) |
| F7 | Screenshot of every source |
| Ctrl+F8 | Bookmark (while recording) |
| Ctrl+Shift+F8 | Start / stop a full recording |

Change them in *Settings → Hotkeys*. A key another app already uses is reported right away. In the editor, press **?** for shortcuts. The main ones are Space, S (split), Delete, I/O (start/end), T (text), M (mute 2 s), J/K/L and Ctrl+Z.

## Where things are

- Clips: `Videos\Waver\<Game>\`, as ordinary MP4 and PNG files.
- Library data (names, favourites, folders, edits): `Videos\Waver\.waver\`. It can be rebuilt by rescanning, and deleting it loses no video.
- Settings and logs: `%APPDATA%\Waver\` (`waver.log`). *Settings → About & help → Save diagnostics* zips the logs for a bug report. The zip contains no clips.

## Updating and making changes

Waver updates itself from the `main` branch of `b-neless/clipper`.

- Copies downloaded as a ZIP check for updates at start-up and every 30 minutes. They install a new version on the next start, or right away with *Restart to update*.
- A git clone (a folder containing `.git`) never auto-updates, so it can't overwrite your work. Use `git pull` there.
- An update with a Python syntax error is refused, so one bad push can't break every copy.
- If the repo is made private, set a GitHub token in the `CLIPPER_GITHUB_TOKEN` environment variable on each PC.

## Docs

| | |
|---|---|
| [Product vision](docs/PRODUCT_VISION.md) | What Waver is for and the rules it follows |
| [Feature matrix](docs/FEATURE_MATRIX.md) | Every feature and how it was verified |
| [Implementation status](docs/IMPLEMENTATION_STATUS.md) | What's done, what's partial |
| [Known issues](docs/KNOWN_ISSUES.md) | Read this first |
| [Architecture](docs/ARCHITECTURE.md) | How the code fits together |
| [Design system](docs/DESIGN_SYSTEM.md) | Colours, type, components |
| [Competitor research](docs/COMPETITOR_RESEARCH.md) | Evidence behind the decisions |
| [Performance](docs/PERFORMANCE.md), [Testing](docs/TESTING.md), [Security](docs/SECURITY.md) | |
| [Roadmap](docs/ROADMAP.md), [Changelog](docs/CHANGELOG.md), [Handoff](docs/DEVELOPMENT_HANDOFF.md) | |

## Troubleshooting

- **The clip key does nothing in game.** Another app (the NVIDIA overlay, Discord) may own the key, so pick another one. If the game runs as administrator, run Waver as administrator too.
- **A window records black.** It may be minimized, or the game's anti-cheat may block window capture. Record the screen instead.
- **No Discord track.** Separate app audio needs Windows 10 version 2004 or newer.
- **"The encoder can't keep up."** Lower the resolution or FPS, or pick a GPU encoder in *Settings → Video*. Clips can come out short and audio can drift while this warning shows.
