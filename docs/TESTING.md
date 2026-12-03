# Testing

All tests run in **preview mode**. On any OS other than Windows, Waver records FFmpeg test patterns and generated tones instead of the screen, and it runs everything else for real: saving, the library, the editor and exports. You need Python 3.10+ and FFmpeg on PATH.

| Script | What it covers | Time |
|---|---|---|
| `python tests/backend_test.py` | Clips from two sources, screenshots, recording with a bookmark, crash recovery, folders, cleanup plan, trash/restore, storage, assets, editor assets, project save, exports (vertical MP4 with speed, GIF, MP3, WebM, square fit-under-size with separate tracks + SFX), quick trim, 3-clip montage. Prints probed results to compare with expectations. | ~2 min |
| `python tests/ui_test.py` | Starts the real app and drives Chrome with Playwright: onboarding, home, library (hover, selection, Esc, context menu), every page, palette, editor (split, cut, speed, text, media, look, mute drag, 9:16, export + ffprobe of the result), themes, a narrow window. Saves screenshots to `tests/shots/` and prints console errors. | ~4 min |
| `python tests/updater_test.py` | Auto-update against fake zipballs: install, deleted files, path escape, syntax-check refusal, opt-out, git checkout skip, offline. | seconds |

`ui_test.py` needs `pip install playwright` and a Chrome or Chromium binary (set `WAVER_CHROME` if it isn't at `/usr/bin/google-chrome`).

## Results for v2.0.0 (2026-12-03, Linux container)
- backend_test: all exports finished. Vertical edit 404×720 at 7.17 s (expected 7.2). Square fit-under-0.3 MB came out at 268 KB with 3 tracks. Montage 12.2 s.
- ui_test: no console errors. Export duration 12.1 s matched the editor's final length exactly.
- updater_test: every case behaved as expected.

## Manual checklist for the first Windows run
1. Run `python clipper.py` and complete setup. Check that FFmpeg and the encoders are listed in *Settings → Video*.
2. Capture setup: check that both screens show live previews and that an app window can be added. Watch the meters move for Game, Discord (join a call) and Mic.
3. In a game, press F8 and confirm the toast appears. Open the clip and check that the picture is right, the three tracks are present, and Discord isn't in the Game track.
4. Press Ctrl+Shift+F8, then Ctrl+F8 twice, then stop. Check the recording has two bookmarks.
5. Copy a clip and paste it into Discord.
6. Close the window and check that the tray icon still saves clips. Then quit from the tray.
7. Performance page: encoder speed should be ≥ 1.00× at your settings.
