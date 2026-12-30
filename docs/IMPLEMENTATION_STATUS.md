# Implementation status (v2.1, 2026-12-03)

Every item has one status:

| Status | Means |
|---|---|
| Not started | No code |
| Planned | Designed or specified, no code |
| In development | Code exists but isn't finished or wired up |
| Functional | Works end to end in preview mode (Linux, FFmpeg test sources) |
| Tested | Functional, plus run on Windows: the GitHub Actions Windows runner or a real PC (says which) |
| Production-ready | Tested on real gaming PCs across vendors with no open blocking issues |
| Blocked | Can't progress without something outside the code |

**Nothing is Production-ready yet.** The Windows runner is a Windows Server 2025 virtual machine with no graphics card, so it proves packaging, start-up, FFmpeg, encoding and audio set-up, but not real screen or game capture.

## Install, update, start-up
| Item | Status | Evidence |
|---|---|---|
| Windows installer (Inno Setup, per-user, Start menu, optional desktop icon) | Tested (runner) | Each build installs silently on the runner, self-tests the installed copy, then uninstalls cleanly |
| Start with Windows in the tray, on by default | Functional | Default, migration and the off switch surviving a restart checked in preview; the runner self-test writes, reads back and removes a test entry. Starting hidden at a real sign-in hasn't been seen on a PC |
| Second launch of the same version shows the running window | Functional | Two real launches in preview; on Windows the window-show path is pywebview's `show()` and hasn't run on a real desktop |
| FFmpeg and every Python dependency bundled (no manual installs) | Tested (runner) | Self-test of the packaged and installed app: all modules load, bundled FFmpeg n8.1 found, ddagrab/gfxcapture filters present, libx264 encodes, decode check passes |
| FFmpeg download pinned and SHA-256 checked at build time | Tested (runner) | `packaging/get-ffmpeg.ps1` fails the build on a hash mismatch |
| Waver logo as app, taskbar, tray, installer and window icon | Functional | Built into the exe and installer; window/taskbar icon on a real desktop not yet seen |
| Closing running copies of other versions (Waver or Clipper) on launch | Functional | Second launch closed the first in preview; the process scan and kill paths are Windows code that hasn't run on a real desktop |
| Update from a running Waver (installer closes only the install folder's programs; progress; serialised downloads) | Tested (runner) | Bug found from a real user's log (the installer closed itself). Build 2.1.7: the installed Waver started the new installer while running and the install finished |
| Updates from GitHub releases with SHA-256 check | Functional | Downloaded and verified v2.1.1 from the real release; the silent install-and-relaunch step hasn't run on a real PC |
| Repair Waver | Functional | Same path as updates with `force` |
| Self-test (`Waver.exe --self-test`) | Tested (runner) | Runs on every build |
| Moved/rotated text drawn for exports (Pillow) | Tested (runner) | Self-test draws a rotated text with the installed Arial Bold on every build (first seen passing on build b14011c) |
| Smart Setup (hardware detection, recommended settings) | Tested (runner) | Detects CPU, RAM and working encoders on the runner (x264 only, no GPU); GPU vendors not yet seen on real hardware |
| Recording Doctor (records real seconds, checks picture and each audio track) | Tested (runner) | Runs headless on every build; on the runner it correctly reports that Desktop Duplication can't get a graphics card |
| Midnight Tide title bar (dark native caption tinted with DWM) | Functional | DWM calls are documented Windows 11 APIs; not seen on a real desktop |
| Custom frameless title bar (Labs) | In development | Off by default; drag, snap and resize paths not tested on Windows |

## Capture
| Item | Status | Evidence |
|---|---|---|
| Always-on capture buffer (per-session folder), clips, long clips, post-roll, recordings, bookmarks, screenshots, crash recovery | Functional | `tests/backend_test.py`, including a regression that plants a previous session's run, simulates the old folder failing to delete, and checks it stays invisible to the new session and absent from the clip |
| No user-facing "replay buffer": capture runs from launch whenever a screen/window target is available; the clip key always pulls the trailing duration (the only gap is the first second or two while capture attaches) | Functional | `core.boot` starts capture unconditionally; `settings.py` no longer has `buffer_mode`/`record_on_start`; preview test saves a full-length clip |
| Multiple monitors: enumerate, pick which to capture/clip (each its own video), switch the active ones, Primary badge | Functional (preview) | Preview picks between two test monitors; clips use the chosen monitors. **Win32 monitor geometry and which monitor is primary (`win32.monitor_rects`) have not been run on a real multi-monitor PC** |
| Buffer kept across capture restarts (joined runs) | Functional | Preview: FFmpeg killed mid-buffer, settings change with the same format, format change, fresh start; joined clip decodes with 0 errors, 3 audio tracks, no timestamp gaps |
| Resizing on the graphics card (NVENC + scale_d3d11), tested at start-up | Functional | Filter present in the bundled FFmpeg; real result only on a PC with an NVIDIA GPU (the runner has none) |
| Clips always the chosen length; clip length changes keep the buffer | Functional | Preview test: 20 s clip pressed after 6 s saved 20.2 s; length change kept the same FFmpeg run |
| Frame-confirmed recording state, stall watchdog, plain-language FFmpeg errors | Tested (runner) | The runner's doctor shows the plain-language GPU message instead of "Unknown error occurred" |
| Screen capture with Desktop Duplication (`ddagrab`) | Blocked | Needs a PC with a graphics card; fails on the GPU-less runner as expected |
| Compatibility screen capture (GDI) when Desktop Duplication fails | Tested (runner) | Builds 2.1.4–2.1.5: Desktop Duplication failed (no GPU), Waver switched to GDI and the doctor recorded 960×720 at 27–29 FPS with all three audio tracks; 2.1.5 reports "Recording ready" |
| Encoder speed over the last few seconds; automatic lighter CPU preset early in a session | Tested (runner) for the speed measurement | Runner 2.1.5: 1.00× at 960×720/30 with x264 veryfast, no step-down needed. The step-down itself: forced overload in preview stepped down once, notified once, then kept up at 0.97–1.00× |
| Window capture (`gfxcapture`) | Functional | Filter present in the bundled FFmpeg; not run against a real game window |
| Game & PC audio (WASAPI process loopback) | Tested (runner) | Starts and reports "ok" in the runner's doctor |
| Discord audio split | Functional | Correctly reports "Discord isn't running" on the runner; not run with Discord open |
| Microphone | Functional | Correctly reports "No device found" on the runner (no mic). Pick + test it in Capture setup (Test mic); a chosen mic that isn't connected is flagged on the Mic row instead of silently swapped |
| Encoder detection and automatic fallback when an encoder fails | Tested (runner) for x264 | NVENC, AMF and Quick Sync need real hardware |
| Global hotkeys, tray, clipboard, Recycle Bin | Functional | Windows-only code, not run on a real desktop |
| Clip notification card (non-activating tool window, excluded from capture, settings) | Functional | Styles, focus and capture affinity checked on the Windows CI runner with test windows; not run over a real game |
| Export dialog (formats, codecs, audio file, GIF, range, folder, presets, pre-flight, FFprobe readback) | Functional | Every container/codec/audio option exported and probed in backend_test (Linux FFmpeg); dialog driven in ui_test |
| Game detection | Functional | Preview fakes a game; Microsoft Store apps are no longer treated as games |
| Auto-share to a Discord webhook (timer, snapshot from the buffer, compress under the size limit, upload, delete) | Functional for building the clip; upload In development | Preview: a buffer snapshot is compressed to an H.264 MP4 under the limit and verified with ffprobe, then deleted. The webhook POST (multipart) and the URL check are code only — not sent to real Discord in CI (no outbound network), so treat the upload as unrun |

## Library, editor, export
| Item | Status | Evidence |
|---|---|---|
| Library (folders, favourites, notes, trash, cleanup, smart search, storage) | Functional | `tests/backend_test.py`, `tests/ui_test.py` |
| Editor and exports (all formats in [FEATURE_MATRIX](FEATURE_MATRIX.md)) | Functional | Output files probed for size, duration and streams |
| Unified CapCut-style overlay timeline (text + images/GIFs/stickers share one stack of tracks; drag any item into any track; higher track on top; preview z-order == export composite order) | Functional | `tests/ui_test.py` drives the unified `data-lane="ov"` stack: an image and a text share track 0, the image is dragged up to a new track, the preview z of the track-1 image is above the track-0 text, and a block resize updates data+timeline+preview with no stale. `app/editor.py` composites images+texts in one `(track, image-before-text, array-order)` pass; all-on-track-0 projects export unchanged (`tests/backend_test.py`). Not yet seen on a real GPU. The main video track is a magnetic row of parts in play order: drag a part sideways to reorder it, select it and drag its edge handles to trim or extend it (cuts close up, overlays stay aligned in the same play-time space; the clip-wide in/out handles are gone), verified with real mouse drags in `tests/ui_test.py` |
| Transitions (45; preview and export from the same formulas) | Functional | `tests/transitions_test.py`, `backend_test`, `ui_test`. The packaged app's self-test renders a transition frame on the Windows runner; preview on a real GPU and export speed on a gaming PC not yet seen |
| Part animations (In/Out/Combo), effects track, looks and colour sliders | Functional | `tests/anim_test.py`, `tests/effects_test.py`, `tests/colour_test.py`, `tests/transitions_test.py` (WebGL against numpy). Not yet seen on a real GPU |
| Text and image animations; text drawn by Pillow for exports | Functional; drawing Tested (runner) | `tests/anim_test.py`, `backend_test`; the runner self-test draws a rotated text and an animated frame with Arial Bold |
| Text on the video: drag, resize, rotate, snapping, typing in place | Functional | `tests/gizmo_test.py` (mouse drags in Chromium, then export compared) |
| Keyframes for texts and images | Functional | `tests/gizmo_test.py` (two keyframes, eased middle, export compared halfway) |
| Text styles (presets, outlines, shadow, glow, gradient) | Functional; drawing Tested (runner) | `tests/gizmo_test.py` (preview and export compared for two presets); the packaged app's self-test drew a styled text with Arial Bold on the Windows runner (build b88d264) |
| Sticker pack (22, drawn on first use) | Functional; drawing Tested (runner) | `tests/backend_test.py`; the packaged app's self-test drew all 22 with Arial Bold on the Windows runner (build aea6241) |

## Not started (needs a backend, accounts and your authorisation)
Everything in the PROJECT WAVER ecosystem sections that needs servers: accounts, profiles, cloud clips and share links, messaging, voice, communities, streaming, mobile apps, AI features that need a hosted model, and moderation. None of it is shown in the app. See [ROADMAP](ROADMAP.md).
