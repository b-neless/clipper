# Development handoff

For whoever picks this up next, human or AI.

## State of play
- Version 2.1, released as `Waver-Setup.exe` from <https://github.com/b-neless/clipper/releases>. Every push to `main` that touches the app builds, tests and publishes `v2.1.<run number>` on GitHub's Windows runner.
- What's been on Windows: packaging, install/uninstall, self-test, bundled FFmpeg, encoding with x264, Game & PC audio set-up, error messages. What hasn't: anything needing a GPU or a real desktop session (Desktop Duplication, GPU encoders, real game capture, hotkeys in a game, tray). See [IMPLEMENTATION_STATUS](IMPLEMENTATION_STATUS.md). **The first job is the manual checklist in [TESTING](TESTING.md) on a real gaming PC.**

## Run it
```
python clipper.py              # source run with the zipball updater (needs Python + ffmpeg on PATH)
python clipper.py --app        # the app without the supervisor (what the tests use)
python clipper.py --app --self-test out.json   # same checks the release build runs
```
- `CLIPPER_NO_BROWSER=1` stops a browser window opening when pywebview is missing (headless tests).
- `XDG_CONFIG_HOME=/tmp/x` gives a throwaway data folder on Linux.
- On Windows, a git clone never auto-updates, so you can develop in a clone safely.

## Release
- Push to `main`. Docs-only (`docs/**`, `**/*.md`) and test-only changes are ignored by the workflow.
- The build number is the workflow run number; `app/_build.json` carries version, build and commit into the app.
- To change the FFmpeg build: update `FFMPEG_TAG`/`FFMPEG_ZIP` in the workflow and the hash in `packaging/ffmpeg.lock.json` together, or the build fails on purpose.
- Logo changes: replace `brand/wave-source.png` and run `python brand/make_brand.py`; it regenerates the `.ico`, tray, installer and UI images.
- The Actions API is blocked from the development container's proxy. Read results from check-runs and their annotations (see AGENTS.md).

## Where to change things
| To change | Look at |
|---|---|
| A setting or its default | `app/settings.py` (`DEFAULTS`), then `ui/js/pages.js` (Settings rows + `SETTINGS_INDEX` for the palette) |
| What the UI can call | `Api` class at the bottom of `app/core.py`. Every public method is an endpoint. Call it from JS with `api("name", {args})` |
| Server → UI events | `app.emit(event, data)`, handled in `connect()` in `ui/js/shell.js` and through `bus.on(...)` |
| Capture command lines | `SourceRunner._source` and `_command` in `app/recorder.py`; source builders in `app/ffmpeg_tools.py` |
| What the self-test or doctor checks | `app/selftest.py`, `App.recording_doctor` in `app/core.py` |
| Recommended settings | `recommend()` in `app/hardware.py` |
| Installer behaviour | `packaging/waver.iss` |
| Export filters | `build()` in `app/editor.py`. Keep the `n_inputs` counter in step when adding inputs |
| Look and feel | tokens at the top of `ui/style.css`, see [DESIGN_SYSTEM](DESIGN_SYSTEM.md) |
| Icons | the `I` map in `ui/js/core.js` (24×24 stroke paths) |

## Conventions
- No build step and no frameworks. The UI scripts share globals (`h`, `put`, `api`, `S`, `bus`, `PAGES`) and load in order: core, shell, library, pages, editor.
- `h(tag, props, ...children)` makes elements. Children can be arrays or null. `put(el, ...)` replaces children.
- Copy is sentence case with plain verbs, and the action verb is the same in the button and in the toast.
- Never show a number or progress bar that isn't real. Say what isn't supported instead of hiding it.
- Docs must separate what was measured from what's assumed. Update FEATURE_MATRIX, IMPLEMENTATION_STATUS, KNOWN_ISSUES and CHANGELOG with every change.

## Gotchas found the hard way
- FFmpeg `-loop 1` / `-ignore_loop 0` inputs broke input counting in the export graph. Count inputs explicitly.
- GIF exports have no audio, so don't build audio chains for them, or FFmpeg fails on unconnected outputs.
- Under encoder overload, audio can start later than video in a saved clip. Anything that reads tracks separately must pad with `aresample=async=1:first_pts=0`.
- Remuxing the `.ts` buffer sometimes fails with "sample rate not set". `-analyzeduration 60M -probesize 400M` and a re-encode-audio fallback cover it.
- Closing FFmpeg: close stdin before terminate, or it can hang on Linux.
- `psutil.cpu_percent` needs the same `Process` object between calls.
- Encoder tests must not depend on screen capture. On a PC where `ddagrab` fails, testing encoders with it left no encoder at all. Test with `testsrc2` and only use `ddagrab` for the NVENC zero-copy check.
- FFmpeg can sit "running" without producing frames. Only frames from `-progress` count as recording.
- In a frozen build `sys.executable` is `Waver.exe`, not Python. Restart and helper launches go through `_launch_command`.
- Never close Waver from the installer with `taskkill /T /IM Waver.exe`: an update installer is a child of Waver, so it kills itself. Stop processes by install path instead.
- The replay buffer lives in per-run folders. Anything that looks for pieces must look under `waver_buffer/<source>/g*/`, not directly in the source folder.
- A real user's `%APPDATA%\Waver\waver.log` plus `Videos\Waver\.waver\library.json` (clip durations) is usually enough to diagnose capture problems.
- The JS globals are shared across files: a new top-level function in `pages.js` can silently replace one in `shell.js` (this broke the recording pill once).
