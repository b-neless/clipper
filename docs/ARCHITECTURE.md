# Architecture

Waver is a Python program with a web UI. The program runs a small HTTP server bound to `127.0.0.1`. The UI is plain HTML, CSS and JavaScript shown in a native window (pywebview on WebView2), falling back to an Edge `--app` window and then the default browser. FFmpeg does all capture, encoding and exporting.

Users get it as `Waver.exe` (PyInstaller, one folder) inside an Inno Setup installer, with FFmpeg in `ffmpeg\bin\` next to it. Developers can still run `python clipper.py`.

```
Waver.exe (packaging/entry.py)  or  clipper.py (source supervisor: zipball updates, restart on exit code 3)
   └─ app/main.py ── --self-test / --doctor modes, pending update install, close older copies,
        │            window (pywebview / Edge app / browser) with tinted title bar, tray (pystray), Pulse pop-up
        └─ app/core.py  App ── owns everything below, and Api (every UI call)
             ├─ settings.py    settings.json with defaults, nested merge, migration from Clipper
             ├─ server.py      ThreadingHTTPServer: /<token>/api/<name>, /events (SSE), media, thumbs, cache, assets
             ├─ win32.py       hotkeys (RegisterHotKey), windows, processes, recycle bin, clipboard, autostart
             ├─ games.py       detects the game in focus: known exes plus Steam/Epic/Riot/Xbox folders
             ├─ audio.py       audio sources → TrackSink sockets → FFmpeg
             │    └─ wasapi.py  per-process loopback (Discord vs everything else)
             ├─ recorder.py    one FFmpeg per screen/window → 1-second .ts pieces; clips, recordings, screenshots
             ├─ library.py     the clips folder + .waver/library.json; folders, trash, cleanup, thumbnails, editor cache
             ├─ editor.py      builds FFmpeg filter graphs for edits, trims, montages; one-at-a-time export queue
             ├─ assets.py      sound effects and images for the editor (12 built-in sounds are synthesized)
             ├─ sounds.py      UI sound packs (synthesized WAV)
             ├─ ffmpeg_tools.py finds FFmpeg (bundled first), tests encoders, capture sources, probes files
             ├─ updater.py     installed: GitHub release installer + SHA-256; source: zipball + syntax check
             ├─ instances.py   closes running Waver/Clipper copies and orphaned recording FFmpegs
             ├─ selftest.py    checks modules, UI files, FFmpeg filters and a real encode/decode
             ├─ hardware.py    CPU, GPUs, RAM, battery → recommended settings
             └─ bootstrap.py   source runs only: installs missing Python packages
```

## Capture pipeline
- **Sources.** Every selected screen uses FFmpeg's `ddagrab` (Desktop Duplication). If that fails twice with a graphics-device error, or no screen answers at start-up, the screen switches to `gdigrab` (GDI) for the rest of the session, using monitor rectangles from `EnumDisplayMonitors` (the process is per-monitor DPI aware). Every selected window uses FFmpeg 8.1's `gfxcapture` (Windows.Graphics.Capture). Each source runs in its own FFmpeg process (`SourceRunner`), restarts with backoff if it fails, and waits for a window to reappear if its app closes.
- **State.** A source shows *Starting* until FFmpeg's `-progress` reports frames, then *Recording*. No frames within 15 s, or frames stopping for 10 s, restarts it with a stall message. FFmpeg errors are turned into one plain sentence (`explain_ffmpeg_error`). An encoder that won't start is skipped for the session and the next working one is used.
- **Time base.** Every process starts with `-copyts -use_wallclock_as_timestamps 1 -itsoffset -t0`, so video timestamps are seconds since the same instant `t0`.
- **Audio.** Each track (Game & PC, Discord, Mic, extra apps) is an `AudioSource`. A `TrackSink` per source per FFmpeg process serves raw 48 kHz s16 stereo over a local TCP socket. The sink fills gaps with silence based on capture time, so tracks always exist and stay in step with `t0`.
  - *Game & PC* is a process-loopback capture of the whole system, excluding Discord's process tree.
  - *Discord* is a process-loopback capture of only Discord's process tree.
  - *Mic* uses `pyaudiowpatch`.
- **Encoding.** NVENC, AMF, QSV or x264, using H.264, HEVC or AV1, chosen from encoders actually tested at boot (`encoders.json`). Each video carries its own audio tracks.
- **Buffer.** The segment muxer writes 1-second MPEG-TS pieces with increasing numbers (keyframe every second, CSV list). There's no `-segment_wrap`: each `SourceRunner` deletes pieces older than the longest clip plus post-roll plus 20 s (`_trim_buffer`, every 5 s, across runs), so changing clip lengths never needs an FFmpeg restart.
- **Runs.** Each FFmpeg run of a source writes into its own folder (`waver_buffer/<source>/g00001`, `g00002`, ...) with a `run.json` holding a format signature (source, output options minus bitrate, audio track names). A restart starts a new folder instead of wiping; runs with another signature are deleted. `snapshot()` takes pieces from the newest runs with the current signature and, when it spans several, joins each run byte for byte and then the runs with FFmpeg's concat demuxer (which lines up each run's timestamps). `Recorder.restart()` (settings changes) keeps the buffer; a fresh `start()` or `stop()` wipes it.
- **Resizing.** With NVENC in direct mode, a screen bigger than the chosen resolution is resized with `scale_d3d11` on the GPU (tested at start-up, cached as `gpu_scale` in `encoders.json`, method 3). Otherwise frames go through `hwdownload` and `scale` on the CPU, and the source's health says `resize: "cpu"`. No resize filter at all when the screen is already the target size. `-progress pipe:1` gives FPS, speed and drops. Bitrate is measured from the newest pieces on disk.
- **Full-length clips.** When the least-buffered live source has less than the clip length, `_save` waits for the difference (plus post-roll) before taking the pieces, so the clip is exactly as long as asked. `status()["filling"]` drives the countdown; `save_now` ends the wait early; stopping the buffer finishes the clip first. `clip_fill` turns this off.
- **Saving a clip.** The newest N pieces are copied into one `.ts`, then remuxed to MP4 with `-c copy`. If remuxing fails, the audio is re-encoded instead. The result is verified with ffprobe, then added to the library. Presses queue, and a post-roll waits for extra seconds first.
- **Recording.** `Recording` appends each new piece to a `.ts` file as it appears, tracking a byte offset into the CSV. Stopping it remuxes the file. Leftover `.ts` files from a crash are recovered on start.
- **Screenshots.** One frame is grabbed per source with FFmpeg. While recording, a screenshot also adds a marker.

## Library
- Clips are files under `clips_dir/<Game>/`. Metadata lives in `clips_dir/.waver/library.json` (with a backup copy). `scan()` reconciles that file with the disk.
- Trash: `.waver/trash/`, purged after `trash_days`.
- Projects: `.waver/projects/<id>.json`, holding editor state as an undo-able snapshot.
- Cache: `.waver/cache/<id>/`, holding per-track audio, waveform peaks and the filmstrip. Late-starting audio is padded so it lines up with the picture.
- Cleanup: `cleanup_plan()` lists the oldest unprotected items past a size or age limit. Favourites, folder items and edits are protected.

## Export pipeline (`editor.py`)
`build()` turns a project (segments with speed, track volumes and muted ranges, texts, overlays, sound effects, crop, look, fades, format) into a single `-filter_complex`:
- **Video.** `split`, then `trim` + `setpts` per segment with speed, then `concat`. After that come the crop for the aspect ratio, the `eq`/`colorbalance`/`curves` look, image and GIF `overlay` (looped inputs), `drawtext` (text from files in the work dir), fades and scaling.
- **Audio.** Per track: `aresample async=1:first_pts=0` (aligns), then `volume` with `enable` for muted ranges. After that come `atrim` + `atempo` chains per segment and `concat`. Tracks are then either mixed or kept separate. Sound effects are mixed in with `adelay`.
- **Formats.** MP4 (H.264/HEVC, hardware encoder first, CPU fallback), WebM (VP9), GIF (palettegen/paletteuse), MP3.
- **Fit under N MB.** The bitrate is computed from duration. If the file is still too big, it is retried once at a lower rate.
- **Output.** Every output is verified, then added to the library as kind `edit`.

## UI (`ui/`)
- `index.html`: splash, the rail (navigation, recording pill, badges), page sections, and the editor markup.
- `js/core.js`: DOM helpers (`h`, `put`, `$`), `api()`, the icon set, formatting, the state object `S`, the event bus, toasts, menus, modals, tooltips and the theme engine.
- `js/shell.js`: routing (`go`, `back`), the SSE connection, the recording pill, notifications, the command palette, global shortcuts, onboarding and key capture.
- `js/library.js`: the library, cards, selection bar, folders, menus and Recently Deleted.
- `js/pages.js`: Home, Capture, Exports, Storage, Performance and Settings.
- `js/editor.js`: the editor (preview, timeline, inspector tabs, export).
- `pulse.html`: the small confirmation pop-up window.

Events go from server to UI over SSE: `state`, `status`, `saving`, `clip_saved`, `recording_saving`, `recording_saved`, `screenshot`, `bookmark`, `export`, `notify`, `library`, `update`, `health`.

## Packaging, updates and health
- **Build** (`.github/workflows/release.yml`, Windows runner): fetch the pinned FFmpeg (`packaging/get-ffmpeg.ps1`, hash from `ffmpeg.lock.json`), write `app/_build.json` (version, build number, commit), PyInstaller (`packaging/waver.spec`), self-test the exe, run the headless Recording Doctor, build the installer (`packaging/waver.iss`), install it silently, self-test the installed copy, uninstall, then publish a GitHub release with `Waver-Setup.exe` and its `.sha256`. Results are posted as check-run annotations.
- **Paths.** `APP_DIR` is the folder of `Waver.exe`; `RES_DIR` is PyInstaller's `_internal` (UI, brand, build info). User data stays in `%APPDATA%\Waver`, clips in `Videos\Waver`.
- **Updates.** Every 30 minutes the app reads the latest release, downloads the installer to `%APPDATA%\Waver\updates`, checks its SHA-256 against the published file and records it in `pending.json`. *Restart to update* (or the next launch) runs it with `/VERYSILENT /RELAUNCH=1`. The installer closes Waver first (`CloseApplications=force`, plus a PowerShell step that stops only processes whose path is inside the install folder, never the installer itself) and starts it again. *Update* runs in the background and reports `update_progress` events; downloads are serialised with a lock. Two failed attempts and Waver stops trying that version.
- **One copy.** At start-up `instances.replace_running()` asks every copy listed in `instance.json` (Waver's and old Clipper's) to quit through its API, waits, then ends leftover Waver/Clipper processes and orphaned FFmpeg buffer processes.
- **Health.** `selftest.checks()` (also `Waver.exe --self-test`), `App.smart_setup()` and `App.recording_doctor()` (also `Waver.exe --doctor`). The doctor saves the settings that last passed as `known_good`.

## Preview mode
On anything that isn't Windows, sources are FFmpeg test patterns (`testsrc2` and `smptehdbars`) and the audio tracks are generated tones (`app/demo.py`). The full app, including saving, the library, the editor and exports, runs the same code paths. This is how Waver is tested in CI-like environments.
