# Known issues

## Untested on Windows
Version 2.0 was built and tested on Linux in preview mode. Everything that talks to Windows (capture, per-app audio, hotkeys, tray, clipboard) is written but has not run on a Windows PC. The first real run may turn up bugs. If something fails, use *Settings → About & help → Save diagnostics* and send the zip.

## When the encoder can't keep up
If the Performance page says *"The encoder can't keep up"* (encoder speed below about 0.92×), FFmpeg is falling behind real time. While that's happening:
- saved clips can be **shorter than asked**, because the newest seconds haven't been written yet;
- a source can be **missing from a save** if it has no finished pieces;
- audio can **start late** in a clip or drift from the picture.

This was reproduced on a 2-core test machine running three CPU (x264) encodes at once. Waver pads late audio with silence in the editor and in exports, so edits stay in sync. The fix for the recording itself is lighter settings: a GPU encoder, a lower resolution or FPS, or fewer sources.

## Other limits
- **Window capture needs FFmpeg 8.1 or newer.** With older builds, app windows are greyed out in Capture setup.
- **Some anti-cheat games block window capture.** Record the screen instead. Waver doesn't try to get around anti-cheat.
- **Per-app audio needs Windows 10 version 2004+.** On older builds Discord can't be split out.
- **HEVC and AV1 exports** depend on the PC having those encoders. Waver only offers what it has tested.
- **The editor's colour preview is approximate.** See IMPLEMENTATION_STATUS.
- **Most players only play the first audio track** of a "Keep tracks" export. Use "Mix into one" for anything you post.
- **The library database is per clips folder.** Moving the clips folder in Settings starts a new library there. The old one stays with the old folder.
- **Auto-update needs the `b-neless/clipper` repo to exist** and be public, or `CLIPPER_GITHUB_TOKEN` to be set.
