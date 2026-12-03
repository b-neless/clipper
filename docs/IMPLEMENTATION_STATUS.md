# Implementation status (v2.0.0, 2026-12-03)

## Done and exercised in preview mode
- Recorder: buffer, clips, long clips, post-roll, multi-source, recordings with bookmarks, screenshots, crash recovery, health stats with measured bitrate.
- Library: scan and rebuild, folders, favourites, notes, thumbnails, trash with restore and expiry, cleanup plan, storage stats, import.
- Editor and exporter: every feature in the editor table of [FEATURE_MATRIX](FEATURE_MATRIX.md), with output files probed for size, duration and stream count.
- UI: every page renders with real data, with no console errors in the Playwright walk-through (`tests/ui_test.py`).
- Auto-update: install, deleted-file removal, path-escape refusal, syntax-check refusal, opt-out, dev-checkout skip, offline (`tests/updater_test.py`).

## Written, not yet run on Windows
This is the biggest risk. The code follows documented APIs, but none of it has run on a real PC yet:
- Screen capture (`ddagrab`) and window capture (`gfxcapture`, needs FFmpeg 8.1+).
- WASAPI process loopback for the Discord and Game & PC split (`app/wasapi.py`, ctypes COM).
- Mic capture via `pyaudiowpatch`.
- Global hotkeys (`RegisterHotKey`), conflict reporting.
- Tray icon, close to tray, start with Windows, Pulse pop-up window, file and folder pickers.
- Copy file to clipboard, Recycle Bin, Show in Explorer.
- GPU encoders (NVENC, AMF, QSV) and their detection.
- Game detection from real processes.

## Partial
- **Automatic game-session recording** works from the game-start and game-end events, but has only been driven by the preview's fake game.
- **Sound playback** for UI sounds uses `winsound`, so there are no UI sounds outside Windows. The editor preview plays sounds in the browser on any OS.
- **Colour looks in the editor preview** are CSS filter approximations. The export uses FFmpeg filters, so the two can differ slightly. The UI says so.

## Not built (and not claimed in the UI)
See [ROADMAP](ROADMAP.md): automatic highlight detection, cloud sharing, a mobile app, multi-clip timelines with transitions, a webcam overlay, chapters for long recordings, localisation.
