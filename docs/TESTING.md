# Testing

All tests run in **preview mode**. On any OS other than Windows, Waver records FFmpeg test patterns and generated tones instead of the screen, and it runs everything else for real: saving, the library, the editor and exports. You need Python 3.10+ and FFmpeg on PATH.

| Script | What it covers | Time |
|---|---|---|
| `python tests/backend_test.py` | Clips from two sources, screenshots, recording with a bookmark, crash recovery, folders, cleanup plan, trash/restore, storage, assets, editor assets, project save, exports (vertical MP4 with speed, GIF, MP3, WebM, square fit-under-size with separate tracks + SFX), quick trim, 3-clip montage. Prints probed results to compare with expectations. | ~2 min |
| `python tests/transitions_test.py` | Renders every transition with the editor's WebGL shader (headless Chrome) and the export's numpy renderer on the same two pictures, at 15/35/50/65/85% progress, with default and changed settings, and compares the frames (PSNR ≥ 30 dB and ≤ 1% of pixels more than 10% off). Saves `tests/shots/transitions_compare.png`. | ~2 min |
| `python tests/ui_test.py` | Starts the real app and drives Chrome with Playwright: onboarding, home, library (hover, selection, Esc, context menu), every page, palette, editor (split, cut, speed, text, media, look, mute drag, 9:16, export + ffprobe of the result), themes, a narrow window. Saves screenshots to `tests/shots/` and prints console errors. | ~4 min |
| `python tests/updater_test.py` | Auto-update against fake zipballs: install, deleted files, path escape, syntax-check refusal, opt-out, git checkout skip, offline. | seconds |

`ui_test.py` needs `pip install playwright` and a Chrome or Chromium binary (set `WAVER_CHROME` if it isn't at `/usr/bin/google-chrome`).

## Windows build checks (every release)
`.github/workflows/release.yml` runs on GitHub's `windows-latest` runner (Windows Server 2025, a virtual machine with no graphics card):
1. `Waver.exe --self-test` on the packaged folder: Python modules, UI files, data folder, bundled FFmpeg and FFprobe versions, the `ddagrab` and `gfxcapture` filters, libx264, then a 2-second encode that is probed and fully decoded. It also makes two throwaway windows (a plain one and a see-through one like the clip card) into clip cards and reads back from Windows that they are tool windows, no-activate, on top, not app windows, click-through (see-through one), didn't take focus when shown, hid again, and what capture affinity Windows gave them. Any failure stops the release.
2. `Waver.exe --doctor`: boots the whole app headless, runs Smart Setup and the Recording Doctor against real Windows capture and audio, and posts the result. This step is informational, because the runner has no GPU and no microphone.
3. Builds the installer, installs it silently, runs the self-test again from the installed copy and checks the Start menu shortcut.
4. **Updates a running Waver** the way the Update button does: the installed `Waver.exe --update-test` starts the new installer and stays alive for 5 seconds; a marker file deleted beforehand must come back, proving the installer finished. Then uninstalls.
5. Publishes the release only if all of that passed.

Read the results without the Actions UI: `gh api repos/b-neless/clipper/commits/<sha>/check-runs`, then `gh api repos/b-neless/clipper/check-runs/<id>/annotations`.

### What the runner has shown (builds 2.1.1 to 2.1.7)
- Packaged and installed self-tests pass: every module, FFmpeg n8.1, both capture filters present, libx264, test encode, probe and decode.
- The installer installs to `%LOCALAPPDATA%\Programs\Waver`, creates the Start menu entry and uninstalls cleanly.
- Recording Doctor: *Game & PC* audio opens with WASAPI process loopback; Discord reports "isn't running"; Mic reports "No device found"; encoders found: x264. Screen 1 fails with the plain-language "Windows wouldn't let Waver use the graphics card" message, which is the expected result on a machine without a GPU. Build 2.1.4 adds compatibility capture for exactly this case.
- Build 2.1.4 (compatibility capture): Desktop Duplication failed, Waver switched Screen 1 to GDI, and the doctor recorded **960×720 at 27 FPS with all three audio tracks** (Game & PC with real signal, Discord and Mic as silent tracks). This was the first real screen recording on Windows. Encoder speed showed 0.81×, which turned out to be FFmpeg's since-start average dragged down by start-up lag; later builds measure speed over the last few seconds.
- Build 2.1.7: **update test passed** (a running installed Waver started the installer, which closed Waver and finished). Doctor: "Recording ready", 1.00× encoder speed, with the new per-run buffer folders.
- Build 2.1.5: Recording Doctor says **"Recording ready"**. Screen 1 via GDI at 960×720, 29 FPS, encoder speed 1.00× (measured over the last few seconds), 0 dropped frames, x264 veryfast (no step-down needed), all three audio tracks present.

## Preview results (2026-12-03, Linux container)
- transitions_test: 54 of 54 setting combinations match (worst 47.6 dB).
- backend_test: all exports finished; the transitions edit exported at 4.5 s (expected 4.5). Vertical edit 404×720 at 7.17 s (expected 7.2). Montage 12.1 s.
- ui_test: no console errors. Onboarding with the doctor, smart search, shortcuts sheet and editor export all ran. Export duration 12.04 s against the editor's 12.1 s.
- updater_test: every case behaved as expected. A real download of release v2.1.1 was verified against its published SHA-256 in 2.3 s.

## Export dialog (preview, Linux FFmpeg)
`tests/backend_test.py` exports through the same options the dialog sends and reads every file back with FFprobe: MP4 at 480p 24 fps with a custom 3 Mbps; MOV H.264 and ProRes; MKV VP9 and AV1; WebM VP9; MP4 HEVC; MP4 without sound; WAV 44.1 kHz mono, M4A 128 kbps, FLAC and MP3 320 kbps (each 2.0 s from a 2 s range). It also checks a folder outside the library is used and the file isn't added to the library, a second export with the same name becomes "Dialog 2" and the first is untouched, a missing folder is refused before rendering, and a cancelled export's half-written file is removed. `tests/ui_test.py` opens the dialog, checks opening it and changing a setting start no export, then exports a video and an MP3 together.

## Manual checklist for the clip notification (real PC, not yet done)
1. Borderless game focused, press the clip key: the card shows for about 2.5 s in the chosen corner and screen, the game keeps focus (keep moving the mouse/keys), no taskbar button appears, Alt+Tab doesn't list it.
2. Press the clip key three times quickly: one card counting the clips.
3. Record the screen with Waver while the card shows: the card isn't in the recording (Windows 10 2004+).
4. Exclusive full-screen game: no card, the sound plays, the game doesn't minimise.
5. Second monitor with a different scale: *Where the game is* follows the game; the card is sharp and the right size.

## Manual checklist for the first real PC
1. Download and run `Waver-Setup.exe`. Check the Start menu entry, taskbar icon and tray icon show the wave logo.
2. First-run setup: the "Recommended for this PC" card should name your graphics card. Tick *Test my recording*. Every step should pass (Mic and Discord may say they're not available).
3. Capture setup: both screens show live previews; add an app window; watch the meters move for Game, Discord (join a call) and Mic. There should be no "Compatibility capture" note on a desktop with a working driver.
4. In a game, press F8 and confirm the toast appears. Open the clip: the picture is right, the three tracks are present, and Discord isn't in the Game track.
5. Press Ctrl+Shift+F8, then Ctrl+F8 twice, then stop. The recording has two bookmarks.
6. Copy a clip and paste it into Discord.
7. Close the window; the tray icon still saves clips. Open Waver again from the Start menu: the old copy closes and a new one opens.
8. Performance page: encoder speed ≥ 1.00× at your settings.
9. After the next push, check *Settings → Updates* finds and installs the new build and Waver comes back on its own.

## On-preview editing
`python tests/gizmo_test.py` drives the editor with the mouse: drag, snap, corner scale, rotate (with snapping), double-click typing, × delete, undo, Q/W delete left/right, markers and mirror. It then exports a white, scaled, rotated text and checks its centre, angle and size match the preview, and that a mirrored part exports mirrored.

## Text animation formulas
`python tests/textanim_mirror_test.py` runs the editor's text animation formulas (ui/js/textanim.js) in Node for every animation, letter and moment, and checks they give the same values as the export's (app/textanim.py). Needs Node.

## Checking only some formulas
`WAVER_ONLY=fx_ python tests/transitions_test.py` compares only the items whose id starts with the given text (fx_ for effects, in_/out_/combo_ for part animations); several can be given separated by commas (`WAVER_ONLY=fx_spin,fx_warp`).

## Keyframes
`python tests/gizmo_test.py` also adds a keyframe with the Edit panel's button, drags the text at a later time (which adds a second one), checks the position halfway is eased between them, exports, and compares the exported frame halfway with the paused preview.

## Part animations
`python tests/anim_test.py` picks an In animation from the Edit panel, checks the preview draws it, exports, and compares the exported frame with the paused preview at the same frame. `tests/transitions_test.py` also compares every animation's WebGL shader with the numpy renderer.

## Colour
`python tests/colour_test.py` picks a look and moves sliders in the Look panel, exports with and without it, and checks the export matches the preview with the look as closely as it does without one.

## Effects
`python tests/effects_test.py` adds two overlapping effects from the Effects panel, checks the preview draws them and stops after their stretch, and compares the exported frame with the paused preview.

