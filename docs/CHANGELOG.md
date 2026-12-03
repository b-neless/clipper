# Changelog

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
