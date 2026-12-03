# Development handoff

For whoever picks this up next, human or AI.

## State of play
- Version 2.0.0, built 2026-12-03 in a Linux container. Everything that can run in preview mode has been run and tested (see [TESTING](TESTING.md)). **No code has run on Windows yet.** That's the first job: see [IMPLEMENTATION_STATUS](IMPLEMENTATION_STATUS.md) and the checklist in TESTING.
- The GitHub repo `b-neless/clipper` didn't exist when this was written, so auto-update has never run against it. The owner needs to create it (public, named `clipper`) and push `main`.

## Run it
```
python clipper.py          # supervisor: updates, then runs the app, restarts on exit code 3
python clipper.py --app    # the app without the supervisor (what the tests use)
```
- `CLIPPER_NO_BROWSER=1` stops a browser window opening when pywebview is missing (headless tests).
- `XDG_CONFIG_HOME=/tmp/x` gives a throwaway data folder on Linux.
- On Windows, a git clone never auto-updates, so you can develop in a clone safely.

## Where to change things
| To change | Look at |
|---|---|
| A setting or its default | `app/settings.py` (`DEFAULTS`), then `ui/js/pages.js` (Settings rows + `SETTINGS_INDEX` for the palette) |
| What the UI can call | `Api` class at the bottom of `app/core.py`. Every public method is an endpoint. Call it from JS with `api("name", {args})` |
| Server → UI events | `app.emit(event, data)`, handled in `connect()` in `ui/js/shell.js` and through `bus.on(...)` |
| Capture command lines | `SourceRunner._command` in `app/recorder.py` |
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
