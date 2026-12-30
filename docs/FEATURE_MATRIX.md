# Feature matrix

How each feature was checked:
- **Auto**: exercised by `tests/backend_test.py` or `tests/ui_test.py` in preview mode (Linux, FFmpeg test sources), with the output files probed.
- **Seen**: exercised in preview mode and checked by eye in screenshots.
- **Windows runner**: ran on GitHub's Windows Server 2025 runner during the release build (a VM with no graphics card, no microphone and no interactive user).
- **Windows-only, unrun**: the code path only runs on Windows and hasn't run on Windows yet (not even the runner). It was written against documented APIs, but treat it as untested.

## Capture
| Feature | Where | Verified |
|---|---|---|
| Always-on capture buffer, 1-second pieces, configurable length (5 s – 10 min + custom up to 30 min); no user-facing on/off | recorder.py, settings.py | Auto |
| Per-session buffer folder: a clip can never include footage from an earlier session or an un-pruned old segment, even when deleting the old folder fails | recorder.py | Auto: stale-buffer regression in backend_test (plants a previous session's run + a simulated locked-file delete failure; stale run stays invisible and out of the clip) |
| Clips always the chosen length (records the rest after the key when the buffer is short), Save now, setting to turn it off | recorder.py, shell.js | Auto: a 20 s clip pressed 6 s after start saved 20.2 s; Save now and the off setting checked |
| Changing clip length keeps the buffer (no capture restart) | recorder.py, settings.py | Auto (same FFmpeg run before and after) |
| Buffer survives capture restarts; clips join runs of the same format (same session folder) | recorder.py | Auto (forced FFmpeg kill and settings restarts) |
| Editor opens in one audio pass; filmstrip from keyframes in the background; loading screen; Play while loading waits | library.py, editor.js | Auto (timed on a real 2-minute clip; browser test with a slowed load: no "Everything is cut", playback starts when ready) |
| Ctrl + scroll zoom on the preview (25%–800%, pan, fit) and on the timeline | editor.js | Auto (browser test: 191% after 3 notches, pan, Ctrl + 0, zoom out to 25%; page zoom unchanged) |
| Timeline measured in px/sec: zoom 0.3×–16×, canvas extends past the clip end (shaded trail + end marker) so you can scroll into empty room | editor.js | Auto: tests/ui_test.py (snap still lands on the playhead with the new px/sec extent) |
| Unified overlay tracks (CapCut-style): text, images, GIFs and stickers share ONE stack of **Overlay** tracks with an always-present empty "new track" lane on top; different types can live on the same track; drag any item vertically into any track; higher track draws on top (within a track, images under text). The preview z-order (per-item z-index from `computeOvZ()`, the two layers no longer isolating) and the export composite order (`editor.py` composites images+texts in one pass by `(track, image-before-text, array-order)`) are identical, so preview == export | editor.js, gizmo.js, editor.py | Auto: tests/ui_test.py (an image and a text share track 0 in one `data-lane="ov"` lane; drag the image up onto the new-track lane → track 1, lane stack grows 2→3, block lands in the new lane; preview z of the track-1 image > the track-0 text; a block resize updates the preview with no stale). All-on-track-0 overlay/text exports are byte-for-byte unchanged (backend_test). Known limit: on a single track items may overlap in time and the topmost intercepts clicks (CapCut keeps one track time-exclusive) |
| Full-screen preview controls (play/pause, ±5 s, scrub, mute, exit; hide when idle) | editor.js | Auto (browser test: play/pause, scrub to 75%, exit) |
| Editor multi-select (Shift/Ctrl + click, Ctrl + A), group move and delete in one undo step | editor.js | Auto (browser test: 2 texts moved together, deleted, undone) |
| Home: status line, clip key, live strip, actions, sources with meters; no "Getting ready" | pages.js | Seen (ui_test screenshots) |
| Live audio meters ~30 updates/s while visible, dBFS scale | core.py, audio.py, shell.js | Auto (43 bar changes in 1 s on Home) |
| Resize on the graphics card for NVENC; no resize when the screen is already that size; warning when the CPU resizes | ffmpeg_tools.py, recorder.py, pages.js | Command building: Auto. On a real NVIDIA PC: unrun |
| Clip key, long-clip key, post-roll seconds, queued presses | recorder.py, win32.py | Auto (the save path). The global key itself is Windows-only, unrun |
| Several monitors, one video each; Monitors picker (resolution + Primary badge, Record all); enumeration via Win32 | recorder.py, core.py, win32.py, pages.js | Auto (two test monitors; clips use the chosen monitors). Win32 monitor geometry + which is primary: **needs a real multi-monitor PC, unrun** |
| Single app window via `gfxcapture`, wait and re-attach when the app closes | recorder.py | Filter present in the bundled FFmpeg: Windows runner. Capturing a real window: Windows-only, unrun |
| Screen capture via `ddagrab` | ffmpeg_tools.py | Windows runner: fails with a clear message because there's no GPU (expected). Real capture: unrun |
| Compatibility screen capture via `gdigrab` when `ddagrab` can't get the GPU | recorder.py, core.py, win32.py | Windows runner (2.1.4): recorded 960×720 at 27 FPS with three audio tracks |
| Encoder speed measured over the last few seconds; lighter CPU preset when it can't keep up | recorder.py | Speed: Windows runner (1.00× at 2.1.5). Step-down: Auto (forced overload) |
| "Starting" until real frames arrive, stall watchdog, plain-language errors | recorder.py | Auto + Windows runner (error message) |
| Separate tracks: Game & PC (excludes Discord), Discord, Mic, extra apps | audio.py, wasapi.py | Track layout and sync: Auto (tones). Game & PC process loopback opens: Windows runner. Discord and Mic with real devices: unrun |
| Mic picker + "Let's check" test (level bar, play back, save as the recorded mic); renumbered mics matched, missing mic flagged | mictest.js, audio.py MicTest | Auto (preview tone): ui_test, backend_test. Real mics: unrun |
| Silence padding so every track exists and stays in sync | audio.py | Auto |
| Encoder test at boot (NVENC/AMF/QSV/x264 × H.264/HEVC/AV1), fallback when one fails | ffmpeg_tools.py, recorder.py | x264: Auto + Windows runner. GPU encoders: unrun (no GPU) |
| Full recording (manual) with bookmarks | recorder.py | Auto |
| Automatic session recording per game | core.py, games.py | Logic only: Seen with the preview "Demo Game" |
| Crash recovery of unfinished recordings | recorder.py | Auto |
| Screenshot of every source (PNG/JPG), adds a marker while recording | recorder.py | Auto |
| Game detection (≈90 known games plus store folders), names clips after the game, optional session recording | games.py | Windows-only, unrun (preview fakes a game) |
| Health: FPS, speed, drops, measured bitrate, warnings | recorder.py | Seen |
| Auto-share: timer sends a buffer clip to a Discord webhook, compressed under the size limit, then deleted | share.py, core.py, pages.js | Clip build + size-fit + ffprobe verify: Auto (preview). Webhook URL validation: Auto. The actual POST to Discord: unrun (no outbound network in CI) |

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
| Text and images on the preview: select, move with centre snapping, corner scale, rotate handle with snapping, × delete, double-click to type, align buttons, numeric X/Y/scale/rotate | Auto (tests/gizmo_test.py drives it with the mouse; export matches preview: centre within 0.5% of the frame, angle within 0.1°, size within 1%) |
| Delete left / right of the playhead (Q / W), markers (N, [ ]) | Auto (tests/gizmo_test.py) |
| Effects track: 84 effects (split-screen, comic, texture, screen, particle, classic, party and distortion families included) over any stretch, overlapping allowed; preview (WebGL) and export (numpy on a lossless first pass) use the same formulas | Auto: tests/effects_test.py (add from the panel, preview drawn, export frame matches the paused preview, length kept), tests/transitions_test.py (every effect, WebGL vs numpy), backend_test (vignette darkens the corner only inside its stretch) |
| Text animations: 31 In, 31 Out, 15 Loop (whole text or letter by letter), and the whole-picture ones for images/GIFs; same formulas in the editor (JS) and export (Python/Pillow, frame by frame) | Auto: tests/anim_test.py (whole-text Pop and per-letter Drop compared mid-animation: centre within 0.3%, size within 3%); tests/textanim_mirror_test.py (JS and Python formulas agree for every animation); backend_test exports an animated PNG and a looping animated GIF |
| Part animations: 31 In, 31 Out, 10 Combo, with settings and length; preview draws the export's formulas | Auto: tests/transitions_test.py (WebGL vs numpy for every animation and setting), tests/anim_test.py (pick from the panel, preview drawn, export frame matches the paused preview, length kept), tests/backend_test.py (fade-in starts black, durations exact) |
| Effect masks: limit an effect to a Linear / Mirror / Circle / Rectangle region (position, size, aspect, feather, angle, invert); preview (CSS mask on the effect canvas) and export (numpy coverage blended per frame, shared formula) match | effects.js (fxMaskUrl + UI), transitions.py (build_mask/_blend_mask), editor.py | Auto: tests/backend_test.py (a linear-masked invert changes one half and leaves the other, which a full invert changes); tests/ui_test.py (the effect canvas is masked in the preview) |
| Saved presets for effects (settings + keyframes, per effect) and text styles (colour, outline/shadow/glow/gradient, size, font, bubble, spacing, animation); applied from the panel, kept in settings | effects.js, textstyle.js, settings.py | Auto: tests/ui_test.py (a saved text preset applies its colour, tracking and style; panels render without errors) |
| Keyframes on effect parameters (per-effect, eased linearly; "Animate" + change a setting; diamonds on the Effects lane); preview (WebGL, interpolated at the playhead) and export (numpy, interpolated per output frame by the effect's progress) match | effects.js, editor.js, transitions.py (_interp_params), editor.py (effect_intervals pkeys) | Auto: tests/backend_test.py (a vignette keyframed 0.02→1.0 darkens the corner from 47 to 8 across its stretch). UI probe: midpoint interpolates to 0.55, diamonds and controls render |
| Keyframes for texts and images (position, size, rotation, opacity; eased; held outside; diamonds on the block; step arrows; moving the block moves them); export draws each frame with the same rule | keyframes.js, keyframes.py, gizmo.js, editor.py | Auto: tests/gizmo_test.py (adds one with the button, drags at another time to add a second, checks the eased middle, exports and compares the frame halfway with the preview: centre within 2%) |
| Audio track volume automation (keyframe a track's volume in source time; dots on the lane; preview gain follows, export builds an FFmpeg volume envelope) | editor.js, editor.py (volume_expr) | Auto: tests/backend_test.py (a ducked track is ~19 dB quieter mid than at the ends), tests/ui_test.py (keyframes interpolate and show) |
| Sound-effect fade in / out (per sfx; export afade, preview volume ramp) | editor.js, editor.py | Auto: tests/backend_test.py (a faded sound is >1.5 dB quieter overall than the same sound un-faded) |
| Grab frame (save the frame under the playhead to Screenshots) and before/after compare (hold to hide the look, effects, text and images) | core.py (grab_frame), editor.js, style.css | Auto: tests/ui_test.py (grabbing adds a screenshot; the compare class toggles) |
| Captions (subtitle lines with start/end and one shared style; shown at the bottom, burned into the export via the matched text renderer, and saved as .srt/.vtt with times mapped through cuts and speed) | editor.js (captions panel), gizmo.js, exportdlg.js, editor.py (sidecars) | Auto: tests/backend_test.py (.srt and .vtt written next to the video; cue times mapped through a half-speed segment: clip 5-6 s → output 4-6 s). UI probe: panel, bottom caption on the preview, SRT written on export |
| Text bubble (one rounded shape behind the whole text: colour, opacity, roundness, padding), letter spacing (tracking) and line spacing; preview (CSS) and export (Pillow, per-glyph for tracking, one rounded rect for the bubble) match | textstyle.js, gizmo.js, textrender.py | Auto: tests/gizmo_test.py (letter spacing applied in the preview; the bubble exports at the same place and about the same size as the preview) |
| Text styles: 16 presets; outline colour and width, second outline, drop shadow, glow, gradient fill; preview (CSS) and export (Pillow) drawn with the same sizes | textstyle.js, textrender.py | Auto: tests/gizmo_test.py (picks Pop and Fire from the Style panel; the outer outline's area and centre and the gradient/glow colours match the exported frame) |
| Sticker pack: 30 of Waver's own stickers drawn with Pillow on first use (Media tab), placed like any image | stickers.py, assets.py, editor.js | Auto: tests/backend_test.py (every sticker listed, each a real PNG, can't be deleted) |
| Launch on Windows startup into the tray (HKCU Run + `--minimized` opens hidden in tray); on by default, migrates on for upgrades; Settings toggle; tray icon kept visible | settings.py, core.py, main.py, win32.py, pages.js | Auto: tests/backend_test.py (default on, migration, `--minimized` command); selftest.py (Run key written/removed on the Windows runner) |
| Timeline snapping: dragging/trimming blocks and mute ranges snaps to playhead, markers, part cuts, other items' edges, 0 and end, with a guide line; toolbar magnet toggle (persisted), Alt bypasses | editor.js, index.html, style.css | Auto: tests/ui_test.py (drag snaps text start to playhead within a frame; Alt leaves it unsnapped) |
| Transition indicators on the timeline (band + length label, drag an edge to resize, right-click for the menu); animation indicators per part (IN/OUT/LOOP tags, drag the inner edge of In/Out to change length) | transitions.js, anims.js, editor.js | Auto: tests/ui_test.py (indicator renders with its length, dragging the grip grows the transition; In/Out tags render and dragging changes the animation length) |
| Right-click menus for every timeline object (part, cut, text, image, effect, sound, mute range, track, empty space); copy/cut/paste items (Ctrl+C/X/V, paste at playhead with spacing and keyframes); copy/paste attributes (Ctrl+Shift+C/V) per kind; turn an item off/on (V) | tlmenu.js, editor.js, core.js | Auto: tests/ui_test.py (text menu, paste attributes carry style/anim/size/colour, copy-paste offsets, turn-off removes from preview, part menu + speed submenu, cut and empty menus) |
| Multi-select clips on Home and Clips (checkbox square on hover, Shift-range, Ctrl/Cmd-toggle, Esc clears, Ctrl+A all); selection bar for favorite/folder/combine/export/copy/delete | library.js, pages.js, shell.js | Auto: tests/ui_test.py (Home: checkbox + Shift-click selects two, selection bar shows, Esc clears) |
| Duplicate (Ctrl+D, toolbar): texts, images, effects, sounds; the copy goes straight after the original | editor.js | Auto: tests/gizmo_test.py |
| Reorder video parts: right-click a part → Move earlier/later (output-order model; the preview and export both follow it, parts show a play-position badge). Export no longer re-sorts parts by source time | editor.js (keptSegs/outTime/playback, movePart), tlmenu.js, editor.py (_segments) | Auto: tests/backend_test.py (reordered project exports [4,0] not [0,4]; un-reordered unchanged), tests/ui_test.py (Move later swaps keptSegs order). Preview playback smoothness of a reordered sequence: not verifiable on Linux (playhead jumps between source regions) |
| Duplicate a video part (right-click → Duplicate this part): a copy plays right after it | editor.js (duplicatePart), tlmenu.js | Auto: tests/ui_test.py (keptSegs grows 2→3) |
| Reverse a video part (right-click → Reverse): exports backwards (FFmpeg reverse, both export paths); preview shows it forwards with a ⟲ badge (approximate; audio not reversed) | editor.js, tlmenu.js, editor.py | Auto: tests/backend_test.py (only the reversed part carries the reverse filter). Known Issues notes the preview limitation |
| Right-click clips in the preview (text, image, or the video itself → the part under the playhead), reusing the timeline menus | gizmo.js, tlmenu.js | Auto: tests/ui_test.py (preview right-click opens a 13-item menu) |
| Thumbnails on timeline image/GIF/sticker blocks (asset image as the block background); ♪ on sound blocks | editor.js, style.css | Auto: parsed; visual in tests/shots |
| Media panel search: filter sounds/images/stickers as you type, hide empty sections | editor.js (filterAssets), style.css | Auto: tests/ui_test.py (42 assets; a no-match query hides all, clearing restores all) |
| CapCut keyboard shortcuts: Ctrl+B split, Ctrl+Shift+D delete-and-close, Ctrl+↑/↓ move an overlay between tracks, Alt+←/→ nudge the selected item (×10 with Shift) | editor.js keydown | Auto: tests/ui_test.py (Ctrl+ArrowUp moves an overlay to track 1) |
| Opacity for texts and images (slider; keyframed when the item has keyframes); export: alpha in Pillow frames, colorchannelmixer for still images | gizmo.js, keyframes.js/.py, textrender.py, editor.py | Auto: tests/gizmo_test.py (keyed fade compared halfway), tests/backend_test.py (still image at 60%) |
| Mirror / upside down per part (preview, transitions, export) | Auto (export frame matches the mirrored source; transition preview checked by eye) |
| Image/GIF/sticker overlays (drag to place, size, timing) | Auto (frame checked) |
| Sound effects (12 built-in, import your own) | Auto |
| Looks (60) with strength, 10 colour sliders; one 3D LUT for preview (WebGL) and export (lut3d); fades | Auto: tests/colour_test.py (export vs preview with a look is as close as plain video is), backend_test (legacy preset projects export) |
| Frame shape menu: Original, Custom W×H, 19 ratios incl. 5.8-inch; fill (draggable crop) or fit over blur/colour; recent shapes | Auto (2.35:1 1280×544, fit 9:16 1080×1920, 1:1 colour 1280×1280, custom 1080×1350, fit + transition 720×1280) + Seen (browser test: crop box, fit box, blurred background, undo) |
| Export dialog: opens on Export/Ctrl+E/For Discord, renders only on confirm; name, folder (library or any), presets (built-in + saved), Video (MP4/MOV/MKV/WebM/GIF; H.264/HEVC/AV1/VP9/ProRes as the FFmpeg build allows; resolution incl. custom height, no upscaling; 24-120 fps up to the source; quality presets or custom Mbps; size limit; sound mixed/separate/none; GPU on/off), Audio file (MP3/M4A/WAV/FLAC; bitrate, 44.1/48 kHz, stereo/mono), GIF; range whole/selected parts/from-to; pre-flight (folder writable, free space, missing media, name taken → numbered); progress per file with stage; finished screen from FFprobe | exportdlg.js, editor.py, ffmpeg_tools.py | Auto: tests/ui_test.py (opening and changing settings start no job; confirm exports video + MP3), tests/backend_test.py (each container/codec, each audio format/rate/channels, no sound, custom bitrate at 480p24, other folder respected and kept out of the library, never overwrites, missing folder refused before rendering, cancel removes the half-written file; all checked with FFprobe on the files). AV1/ProRes/HEVC on Windows: only where the bundled FFmpeg has the encoder (the dialog lists only those) |
| Mix tracks or keep separate | Auto |
| Fit under N MB (retry once if over) | Auto |
| Quick trim without re-encoding | Auto |
| For Discord one-click export | Seen |
| Combine clips oldest → newest; batch export for Discord | Auto |
| Export queue, progress, ETA, cancel, history | Auto + Seen |
| Bookmarks on the ruler, keyboard shortcuts sheet | Seen |
| 48 transitions with settings, easing, presets per cut, apply to every cut, animated previews | transitions.py, transitions.js | Auto: `tests/transitions_test.py` (WebGL vs numpy, 88 setting combinations including every last option × 5 progress points, all match) |
| Transition preview while paused and while playing (second video + WebGL) | transitions.js | Auto (browser test: blended frame drawn, playback enters and leaves the transition cleanly) |
| Transitions in exports, length unchanged, audio crossfade, shortened when footage runs out | editor.py, transitions.py | Auto (`backend_test`: 4.5 s expected, 4.5 s exported; `ui_test` with vertical crop). On Windows: runner self-test renders a transition frame |

## App
| Feature | Verified |
|---|---|
| First-run setup (recommended-for-this-PC preset, key, audio, optional recording test) | Auto (ui_test) |
| Smart Setup: GPU, CPU, RAM, battery, tested encoders → recommended settings | Auto (preview) + Windows runner (CPU, RAM, x264) |
| Recording Doctor: real seconds per source, picture and per-track audio checks, last good settings | Auto (ui_test) + Windows runner (headless) |
| Health check (self-test from the app) and `Waver.exe --self-test` | Windows runner (packaged and installed) |
| Command palette (pages, settings, themes, clips, smart filters) | Seen |
| 13 themes (Midnight Tide default, high contrast), accent, density, radius, motion, font size, card size | Seen (several themes in screenshots) |
| Dark native title bar tinted with DWM | Windows-only, unrun on a real desktop |
| Custom frameless title bar (Labs, off by default) | Seen in preview; Windows behaviour unrun |
| Sound packs and custom sounds per event | Auto (files generated). Playback via `winsound` is Windows-only, unrun |
| 100 synthesised clip sounds (50 instruments, 50 ocean), picker with families, prev/next and preview | clip_sounds.py, ocean_sounds.py, pages.js | Auto (all 100 render; peak, stereo correlation, spectral centroid measured; spectrograms checked for clicks). Heard by the owner on the audition page. In-app playback on Windows: unrun |
| Clip notification over games: one reused window; tool window + no-activate + topmost + click-through + excluded from capture; 2.5 s default; style card/minimal/sound-only, duration, position, screen, size, animation, saving card, length, thumbnail, low-space warning, streamer mode, hide over full-screen apps; quick clips combined; skipped over exclusive full screen; clip history in the bell | main.py (PulseCard), win32.py, pulse.html, pages.js | Auto: tests/backend_test.py (combining, timeout hides once, sound-only/off show nothing). Windows CI runner self-test: makes test windows into cards and reads back the styles, focus and capture affinity. On a real PC with a game: not tested |
| Tray menu, close to tray | Windows-only, unrun |
| Start with Windows in the tray (on by default; entry rewritten at each launch; hidden pywebview window) | main.py, win32.py, settings.py | Settings default and one-time migration: Auto. Registry write/read/remove: Windows runner self-test (from 2.1.9). Starting hidden at a real sign-in: unrun |
| A second launch of the same version brings up the running copy (quietly with `--minimized`) | instances.py, core.py | Auto (two real launches in preview: second exits in 0.2 s, first keeps running) |
| Hotkey conflict reporting | Windows-only, unrun |
| Installer (per-user, Start menu, desktop icon option, uninstall removes the start-up entry) | Windows runner (silent install, installed self-test, uninstall) |
| FFmpeg and all libraries bundled; nothing to install by hand | Windows runner |
| Close running copies of other versions (Waver or Clipper) on launch | Auto (preview). Windows process scan: unrun on a real desktop |
| Update from GitHub releases with SHA-256 check; install on restart or next launch; Repair | Download + hash: Auto against the real v2.1.1 release. Silent install and relaunch: unrun on a real PC |
| Source-copy updates (zipball with syntax check) | Auto (`tests/updater_test.py`) |
| Diagnostics zip (logs, settings, FFmpeg logs, system info) | Seen |
| ~~Install FFmpeg via winget~~ | Removed in 2.1: FFmpeg ships inside the installer |
