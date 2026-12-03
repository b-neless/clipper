# Changelog

## 2.1 (2026-12-03): Waver is an app
Releases are numbered `2.1.<build>`; each push to `main` that changes the app makes a new build.

**New**
- **A real Windows app.** `Waver-Setup.exe` installs Waver for your user (no admin prompt), with the wave logo on the app, Start menu, taskbar, tray and installer. Uninstall from Settings → Apps.
- **Nothing to install by hand.** FFmpeg (the video engine) and everything else ships inside. The FFmpeg build is pinned and its SHA-256 is checked when Waver is built.
- **One Waver at a time.** Opening Waver closes any running copy first, including older Waver and Clipper versions, and stops leftover recording processes.
- **Updates from releases.** Downloads in the background, checks the SHA-256, installs on restart or next launch, never during a recording. *Repair Waver* reinstalls the current version.
- **Smart Setup.** Detects the graphics card, CPU, RAM, battery and which encoders actually work, and recommends settings. First-run setup offers them as "Recommended for this PC".
- **Test my recording (Recording Doctor).** Records a few real seconds from every source and checks the picture (not black, right size), encoder speed, and each audio track (present, not silent, not starting late). Saves the last working settings so you can go back to them.
- **Health check** and an About section with version, build and the video engine's version.
- **Midnight Tide** design: new default theme, palette and logo; dark native title bar tinted to match; a high-contrast theme; an experimental custom title bar under Labs.
- **Compatibility capture.** When Windows won't give Waver the graphics card for screen capture, it switches that screen to a slower GDI capture that always works, and says so.
- **CPU recording lightens itself.** If the processor can't keep up in the first minute of a session, Waver steps the CPU encoder to a lighter preset (veryfast → superfast → ultrafast) and tells you, instead of saving clips that come out short.

**Fixed**
- **Clips are always the length you picked.** A 2-minute clip used to contain only what had been recorded so far: press the key 45 seconds after Waver started and you got 45 seconds. Now Waver records the rest after the key press (countdown in a toast, the pill and Home, with *Save now* to stop early). *Settings → Clips → Always save the full length* turns this off.
- **Changing the clip length wiped the replay buffer**, so the next clip came out short. The buffer now grows to fit a longer clip without restarting capture.
- The recording pill showed how many seconds were buffered; it now shows the clip length the key saves, and the countdown while a clip is finishing.
- The app said "Recording" before any frames arrived. It now shows "Starting" until FFmpeg reports real frames, and restarts a source that stops producing frames.
- Encoder speed was FFmpeg's average since start, which start-up lag kept low for a long time (the build machine showed 0.81×). It's now measured over the last few seconds.
- "Unknown error occurred" from FFmpeg is now a sentence that says what happened and what to do.
- Encoder detection failed on PCs where screen capture failed, leaving no encoder. It now tests encoders with a generated picture.
- A failing GPU encoder now falls back to the next working one, with a notification.
- Microsoft Store apps (Terminal, Settings and others) were detected as games.
- Older settings files moved to the new Midnight Tide theme when they used the old default.

**Removed**
- The *Install FFmpeg* button and any instructions to install Python or FFmpeg.

## 2.0.0 (2026-12-03): Clipper becomes Waver
A rebuild of the whole app around the PROJECT WAVER brief.

**New**
- New Obsidian design: Insights-style library, icon rail, recording pill, 11 themes, and appearance settings (accent, density, radius, motion, font size, card size).
- Home page with live buffer status, quick actions, recent clips, "Continue editing", stats, live sources and notifications.
- Library: folders with drag and drop, favourites, notes, custom thumbnails, group by day, smart search, multi-select bar, Combine, batch Export for Discord, Copy as file, Recently Deleted (30 days) and Import.
- Capture: long-clip key, post-roll, screenshot key, bookmark key, full recordings (manual or per game session) with bookmarks, crash recovery, game detection, buffer only while playing, extra app tracks, encoder choice with H.264/HEVC/AV1.
- Editor: speed per part, image/GIF overlays, sound effects (12 built in plus import), looks and colour sliders, fades, 1:1 and 4:5 crops, WebM/GIF/MP3 export, fit under N MB, Quick trim, For Discord, export queue with ETA and cancel, autosaved projects, bookmarks on the ruler and a shortcuts sheet.
- Storage page with safe automatic cleanup. Performance page with live FFmpeg and system numbers.
- Command palette (Ctrl+K), first-run setup with presets, sound packs, Pulse pop-up, diagnostics zip.

**Changed**
- New installs use F8 as the clip key (was F9). Existing Clipper settings carry over, including your key, encoders and clips folder.
- Data folder `%APPDATA%\Waver`. New installs keep clips in `Videos\Waver`. Library data moved from `.clipper` to `.waver` automatically.
- `Clipper.bat` is now `Waver.bat`.

**Fixed**
- Exports with image or GIF overlays failed with "Invalid file index".
- Audio that started later than the picture (when the encoder fell behind) shifted to the start in the editor preview and in exports. It's now padded so it lines up.
- The Performance page showed 0% CPU for Waver and no bitrate.

## 1.x: Clipper
Replay buffer, multi-screen and window capture, separate audio tracks, basic editor (split, cut, trim, mute ranges, text, vertical), library and auto-update.
