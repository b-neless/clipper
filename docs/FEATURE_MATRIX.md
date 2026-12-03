# Feature matrix

How each feature was checked:
- **Auto**: exercised by `tests/backend_test.py` or `tests/ui_test.py` in preview mode (Linux, FFmpeg test sources), with the output files probed.
- **Seen**: exercised in preview mode and checked by eye in screenshots.
- **Windows-only, unrun**: the code path only runs on Windows and has not been run on a Windows machine yet. It was written against documented APIs, but treat it as untested.

## Capture
| Feature | Where | Verified |
|---|---|---|
| Replay buffer, 1-second pieces, configurable length (5 s – 10 min + custom) | recorder.py | Auto |
| Clip key, long-clip key, post-roll seconds, queued presses | recorder.py, win32.py | Auto (the save path). The global key itself is Windows-only, unrun |
| Several screens, one video each | recorder.py | Auto (two test sources) |
| Single app window via `gfxcapture`, wait and re-attach when the app closes | recorder.py | Windows-only, unrun |
| Screen capture via `ddagrab` | ffmpeg_tools.py | Windows-only, unrun |
| Separate tracks: Game & PC (excludes Discord), Discord, Mic, extra apps | audio.py, wasapi.py | Track layout and sync: Auto (tones). WASAPI process loopback: Windows-only, unrun |
| Silence padding so every track exists and stays in sync | audio.py | Auto |
| Encoder test at boot (NVENC/AMF/QSV/x264 × H.264/HEVC/AV1) | ffmpeg_tools.py | x264: Auto. GPU encoders: Windows-only, unrun |
| Full recording (manual) with bookmarks | recorder.py | Auto |
| Automatic session recording per game | core.py, games.py | Logic only: Seen with the preview "Demo Game" |
| Crash recovery of unfinished recordings | recorder.py | Auto |
| Screenshot of every source (PNG/JPG), adds a marker while recording | recorder.py | Auto |
| Game detection (≈90 known games plus store folders), buffer only while playing | games.py | Windows-only, unrun (preview fakes a game) |
| Health: FPS, speed, drops, measured bitrate, warnings | recorder.py | Seen |

## Library
| Feature | Verified |
|---|---|
| Grid/list, group by day, sort, game filter, kind tabs, text + smart search | Seen |
| Hover video preview, source tags, track dots, bookmark/edit/folder marks | Seen |
| Multi-select (click, Ctrl, Shift, select all/day), selection bar, Esc to clear | Seen |
| Folders: create, rename, delete, drag clips in, remove | Auto (API) + Seen |
| Favourites, notes, rename, custom thumbnail | Auto (API) |
| Copy as file for pasting into Discord | Windows-only, unrun (PowerShell `Set-Clipboard -Path`) |
| Recently Deleted (30 days), restore, delete for good (to Recycle Bin) | Auto (API). The Recycle Bin step is Windows-only, unrun |
| Automatic cleanup with preview, protecting favourites, folders and edits | Auto |
| Import existing videos/images | Auto (API). The file dialog is Windows-only, unrun |
| Storage page (by kind, by game, disk) | Seen |

## Editor
| Feature | Verified |
|---|---|
| Split, cut/restore part, trim start/end, undo/redo, autosave and restore | Seen + Auto (project saved) |
| Speed per part (0.25×–4×), pitch kept | Auto (duration matches) |
| Per-track volume, mute track, mute ranges by dragging | Auto |
| Text (4 fonts, colour, box, position, size, timing) | Auto (frame checked) |
| Image/GIF/sticker overlays (drag to place, size, timing) | Auto (frame checked) |
| Sound effects (12 built-in, import your own) | Auto |
| Looks (8 presets + brightness/contrast/saturation), fades | Auto (frame checked) |
| 9:16 / 1:1 / 4:5 crop with draggable frame | Auto (404×720 output) |
| Export MP4 H.264/HEVC, WebM, GIF, MP3; resolution, quality, FPS | Auto (H.264, WebM, GIF, MP3). HEVC: only where an HEVC encoder exists |
| Mix tracks or keep separate | Auto |
| Fit under N MB (retry once if over) | Auto |
| Quick trim without re-encoding | Auto |
| For Discord one-click export | Seen |
| Combine clips oldest → newest; batch export for Discord | Auto |
| Export queue, progress, ETA, cancel, history | Auto + Seen |
| Bookmarks on the ruler, keyboard shortcuts sheet | Seen |

## App
| Feature | Verified |
|---|---|
| First-run setup (preset, key, audio, theme) | Seen |
| Command palette (pages, settings, themes, clips, smart filters) | Seen |
| 11 themes, accent, density, radius, motion, font size, card size | Seen (3 themes in screenshots) |
| Sound packs and custom sounds per event | Auto (files generated). Playback via `winsound` is Windows-only, unrun |
| Pulse pop-up (always on top, no focus) | Windows-only, unrun (needs pywebview) |
| Tray menu, close to tray, start with Windows | Windows-only, unrun |
| Hotkey conflict reporting | Windows-only, unrun |
| Auto-update from GitHub with syntax check, restart to update | Unit-tested earlier (`updater` against a fake zip). Not run against the live repo, which doesn't exist yet |
| Diagnostics zip (logs, settings, FFmpeg logs, system info) | Seen |
| Install FFmpeg via winget | Windows-only, unrun |
