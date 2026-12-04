# Waver

A local-first game clipper and clip editor for Windows. Waver keeps the last moments of your game in a replay buffer. Press **F8** after something good happens and the clip is saved, ready to trim, edit and share. There's no account and no ads, and your clips are plain MP4 files in a normal folder. Nothing leaves your PC unless you turn on Auto-share and give it your own Discord webhook (see below); it's off by default.

> **Status:** version 2.1. Waver is a normal Windows app now: one installer with everything inside (no Python, no FFmpeg to install). Every build is installed, started and self-tested on a Windows machine by GitHub Actions before it's released. Real screen and game capture on a gaming PC hasn't been confirmed yet, because the build machine has no graphics card. Read [Known issues](docs/KNOWN_ISSUES.md) before relying on it for something you can't replay.

## What it does

**Capture**
- Replay buffer: saves the last 5 seconds to 10 minutes (up to 30 with a custom length). There are two clip keys, one for a normal clip and one for a long clip.
- Clips are always the length you picked. If Waver has been recording for less than that (it just started, or capture restarted), it keeps recording after the key press until the clip is full length, with a countdown and a *Save now* button. Changing the clip length never throws away what's already recorded.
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
- **Auto-share (off by default).** Turn it on in *Settings → Auto-share* and give it a Discord webhook URL, and Waver sends the last few minutes from the replay buffer to that channel on a timer (every 1–10 minutes), with no key press — a rolling backup of your session that lives in Discord. Each clip is compressed to fit the channel's upload limit, posted, then deleted, so it uses no lasting space here. Set how often, how much each clip covers, the size limit, and whether it only runs while a game is open; *Test* checks the webhook and *Send a clip now* posts one immediately. It uploads whatever is on screen, so only point it at a channel you control and keep the webhook URL private — it's stored only on this PC and sent to nobody but Discord.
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
- Thirteen themes (Midnight Tide by default, plus a high-contrast one), plus density, corner radius, motion, font size and accent colour.
- Sound packs for clip, screenshot and other events, or your own sounds.
- An optional "Pulse" pop-up confirms a save without stealing focus.
- Tray icon, start with Windows, keep recording when the window is closed.
- Installs like any Windows app, updates itself from GitHub releases, and can repair itself.
- Checks your PC at first run (graphics card, encoders that actually work, CPU, RAM, battery) and recommends settings. *Test my recording* records a few real seconds from every source and checks the picture and each audio track.

## Install

1. Download **[Waver-Setup.exe](https://github.com/b-neless/clipper/releases/latest/download/Waver-Setup.exe)** (about 70 MB).
2. Open it. Windows may show *"Windows protected your PC"* because the installer isn't code-signed yet. Click **More info → Run anyway**.
3. Waver installs for your user only (no admin prompt), adds a Start menu entry and opens. A short setup checks your PC, suggests settings and can record a 3-second test to prove capture works.

That's all. FFmpeg, the video engine Waver uses to record and export, is built in, as is everything else Waver needs. Uninstall from *Settings → Apps* like any other app; your clips stay in `Videos\Waver`.

Opening Waver while it's already running (or while an older Waver or Clipper is running) closes the old copy first, so there's only ever one.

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

## Updates

Every push to `main` that changes the app is built on a Windows machine by GitHub Actions, self-tested, installed, tested again, then published as a [release](https://github.com/b-neless/clipper/releases).

- Waver checks for a new release at start-up and every 30 minutes, downloads it in the background and checks its SHA-256 against the published hash.
- It installs when you click *Restart to update*, or the next time Waver starts. It never installs during a recording.
- *Settings → Updates → Repair Waver* downloads and reinstalls the current version if files go missing. Clips and settings are kept.
- Turn checking off in *Settings → Updates*.

## Building from source

```
pip install pywebview pystray pillow psutil pyaudiowpatch pyinstaller
python clipper.py                  # run from source (uses ffmpeg on PATH)
```
The release build is `.github/workflows/release.yml`: it downloads the pinned FFmpeg build (`packaging/ffmpeg.lock.json`, hash-checked), runs PyInstaller with `packaging/waver.spec`, then Inno Setup with `packaging/waver.iss`. See [Development handoff](docs/DEVELOPMENT_HANDOFF.md).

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
| [Roadmap](docs/ROADMAP.md), [Changelog](docs/CHANGELOG.md), [Handoff](docs/DEVELOPMENT_HANDOFF.md), [Technical debt](docs/TECHNICAL_DEBT.md) | |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | FFmpeg (GPL) and the other parts shipped inside the installer |

## Troubleshooting

- **"Compatibility capture is on."** Windows wouldn't let Waver use the graphics card for screen capture (common on laptops with two GPUs, over Remote Desktop and in virtual machines), so Waver records the screen a slower way. Update your graphics driver.
- **Something's broken after an update.** *Settings → Updates → Repair Waver*.
- **The clip key does nothing in game.** Another app (the NVIDIA overlay, Discord) may own the key, so pick another one. If the game runs as administrator, run Waver as administrator too.
- **A window records black.** It may be minimized, or the game's anti-cheat may block window capture. Record the screen instead.
- **No Discord track.** Separate app audio needs Windows 10 version 2004 or newer.
- **"The encoder can't keep up."** Lower the resolution or FPS, or pick a GPU encoder in *Settings → Video*. Clips can come out short and audio can drift while this warning shows.
