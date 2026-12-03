# Roadmap

Ordered by what matters most. Nothing here is shown in the app until it works.

## Next: make it solid on Windows
1. First real Windows run through the checklist in [TESTING](TESTING.md), fixing whatever breaks: capture, WASAPI loopback, hotkeys, tray, clipboard.
2. Measure the in-game FPS cost per encoder and clip save latency ([PERFORMANCE](PERFORMANCE.md)).
3. Package as a single installer (embedded Python + FFmpeg) so users don't need to install Python.

## Then: capture
- Per-game profiles (different FPS, quality and sources per game).
- Webcam as an extra source with a picture-in-picture export option.
- Chapters for long recordings from bookmarks, and "clip from recording" straight from the bookmark list.
- Pause/resume the buffer from the tray and a hotkey.
- Controller button combos as clip keys (XInput).

## Then: editor
- Multi-clip timeline with transitions (today Combine joins whole clips).
- Auto-captions from speech (local model, opt-in download).
- Zoom/pan keyframes for vertical exports that follow the action.
- Audio ducking for music under voice.
- Saved export presets ("TikTok", "Discord 10 MB", "YouTube 1440p").

## Later / needs research
- Automatic highlight detection. It needs per-game event sources (official APIs or log files) or local audio and visual heuristics. It won't use memory reading or injection.
- Optional share links via the user's own storage (e.g. a folder synced by their cloud drive). Waver itself won't host anything.
- Localisation.
