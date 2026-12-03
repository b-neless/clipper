# Working on Waver (for any coding agent)

Waver is a local-first game clipper and editor for Windows. Python backend + plain HTML/CSS/JS UI in a pywebview window, FFmpeg for all capture and encoding. Shipped as an installer (Waver-Setup.exe) built by GitHub Actions on every push to `main`.

Read `docs/DEVELOPMENT_HANDOFF.md` first, then `docs/IMPLEMENTATION_STATUS.md`.

## Rules that always apply
1. **Never fake anything.** No placeholder buttons, invented numbers, simulated progress, fake users or messages. If something isn't built, it isn't shown (or it's clearly labelled Labs/experimental).
2. **Capture reliability first.** A clip is reported saved only after the file is written and probed. Don't let UI, effects or experiments affect recording.
3. **Don't rewrite working subsystems** without a demonstrated reason. Read the existing code first.
4. **Users never install developer tools.** No instructions like "install FFmpeg/Python" for installed copies. The installer bundles everything.
5. **Separate measured from assumed** in docs. Never claim a Windows-only path was tested unless it ran on Windows (CI runner or a real PC), and say which.
6. **Keep docs current** with every change: IMPLEMENTATION_STATUS, FEATURE_MATRIX, KNOWN_ISSUES, CHANGELOG (and TECHNICAL_DEBT when you take a shortcut).

## Before you finish a batch
- `python -m py_compile app/*.py` and parse every `ui/js/*.js` (`node -e "new Function(require('fs').readFileSync(f,'utf8'))"`).
- `python tests/backend_test.py` and `python tests/ui_test.py` (preview mode, any OS). Look at the screenshots in `tests/shots/`.
- After pushing, check the Windows build: `gh api repos/b-neless/clipper/commits/<sha>/check-runs` and its annotations (the workflow posts self-test, Recording Doctor and log output as annotations).

## Layout
- `app/` Python: `core.py` (App + Api), `recorder.py`, `library.py`, `editor.py`, `audio.py`/`wasapi.py`, `win32.py`, `updater.py`, `instances.py`, `selftest.py`, `hardware.py`.
- `ui/` the interface: `index.html`, `style.css` (tokens at the top), `js/core|shell|library|pages|editor.js` (shared globals, loaded in that order).
- `packaging/` PyInstaller spec, Inno Setup script, FFmpeg fetch script and lock file. `.github/workflows/release.yml` builds and releases.
- `brand/` logo source and generated icons (`python brand/make_brand.py`).
- `docs/` everything else.

## Commits
End commit messages with the attribution lines the session asks for. Docs-only and test-only changes don't trigger a release (see `paths-ignore` in the workflow).
