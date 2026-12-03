# Architecture

Waver is a Python program with a web UI. The program runs a small HTTP server bound to `127.0.0.1`. The UI is plain HTML, CSS and JavaScript shown in a native window (pywebview), falling back to an Edge `--app` window and then the default browser. FFmpeg does all capture, encoding and exporting.

```
clipper.py (supervisor: auto-update, restart on exit code 3)
   └─ app/main.py ── window (pywebview / Edge app / browser), tray (pystray), Pulse pop-up, single instance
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
             ├─ ffmpeg_tools.py finds FFmpeg, tests encoders, probes files
             ├─ updater.py     GitHub zipball update with a syntax check
             └─ bootstrap.py   installs missing Python packages on first run
```

## Capture pipeline
- **Sources.** Every selected screen uses FFmpeg's `ddagrab` (Desktop Duplication). Every selected window uses FFmpeg 8.1's `gfxcapture` (Windows.Graphics.Capture). Each source runs in its own FFmpeg process (`SourceRunner`), restarts with backoff if it fails, and waits for a window to reappear if its app closes.
- **Time base.** Every process starts with `-copyts -use_wallclock_as_timestamps 1 -itsoffset -t0`, so video timestamps are seconds since the same instant `t0`.
- **Audio.** Each track (Game & PC, Discord, Mic, extra apps) is an `AudioSource`. A `TrackSink` per source per FFmpeg process serves raw 48 kHz s16 stereo over a local TCP socket. The sink fills gaps with silence based on capture time, so tracks always exist and stay in step with `t0`.
  - *Game & PC* is a process-loopback capture of the whole system, excluding Discord's process tree.
  - *Discord* is a process-loopback capture of only Discord's process tree.
  - *Mic* uses `pyaudiowpatch`.
- **Encoding.** NVENC, AMF, QSV or x264, using H.264, HEVC or AV1, chosen from encoders actually tested at boot (`encoders.json`). Each video carries its own audio tracks.
- **Buffer.** The segment muxer writes 1-second MPEG-TS pieces (`-segment_wrap` ring buffer, keyframe every second, CSV list). `-progress pipe:1` gives FPS, speed and drops. Bitrate is measured from the newest pieces on disk.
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

## Preview mode
On anything that isn't Windows, sources are FFmpeg test patterns (`testsrc2` and `smptehdbars`) and the audio tracks are generated tones (`app/demo.py`). The full app, including saving, the library, the editor and exports, runs the same code paths. This is how Waver is tested in CI-like environments.
