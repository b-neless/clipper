# Technical debt

Shortcuts taken on purpose, and what paying each one back would take. Add to this whenever you take one.

| Item | Why it's there | Cost of leaving it | Fix |
|---|---|---|---|
| Installer isn't code-signed | A signing certificate costs money and needs the owner's identity check | SmartScreen warning on first install; users must trust the SHA-256 | Buy an OV/EV certificate or use Azure Trusted Signing, then add `signtool` steps for `Waver.exe` and `Waver-Setup.exe` in the workflow |
| No Windows test with a graphics card | GitHub's hosted Windows runners have no GPU | Desktop Duplication, NVENC/AMF/QSV and real game capture are unverified | A self-hosted runner on a gaming PC, or a manual checklist run each release ([TESTING](TESTING.md)) |
| Update hash comes from the same GitHub release as the installer | No separate signing key yet | Someone with push access to the repo could publish a matching bad installer and hash | Code signing (above) and checking the signature before installing; protect `main` with 2FA and branch rules |
| UI is plain JS globals with no build step | Keeps the app small and editable without a toolchain | Large files (`pages.js`, `editor.js`); no type checking | Split into ES modules (no bundler needed in WebView2) once features settle |
| Windows API calls through `ctypes` in `win32.py` and `wasapi.py` | No compiled extension to build or ship | Struct or signature mistakes only show up on Windows | Keep the runner self-test growing; add small Windows-only tests that call each function |
| GPL FFmpeg build | Includes libx264 for CPU encoding | A closed-source commercial release would break the GPL | Switch to an LGPL build and drop x264 (OpenH264 or GPU-only encoding) if Waver goes closed-source |
| Compatibility capture uses GDI (`gdigrab`) | Works everywhere FFmpeg runs, no extra code | CPU heavy, black in some exclusive full-screen games | Windows.Graphics.Capture for whole monitors (`gfxcapture` with a monitor handle) as the middle step before GDI |
| Recording Doctor waits at most 45 s for every source to settle | Simple and predictable | A PC that needs two CPU preset steps on several sources could hit the limit and report the earlier, slower numbers | Watch each runner's step changes and extend the wait while one is still in progress |
| CPU preset step-down restarts the source | FFmpeg can't change the x264 preset of a running encode | Loses the first seconds of the buffer once per step, only in a session's first minute | Measure CPU headroom at start-up and pick the preset before recording |
| GPU resizing only for NVENC | `scale_d3d11` output goes straight into NVENC; AMF and Quick Sync would need their own tests | AMD and Intel users who record below screen resolution resize on the CPU | Test `scale_d3d11` → `h264_amf` and `hwmap=derive_device=qsv` → `h264_qsv` at start-up the same way |
| Window capture runs are identified by the window handle | The handle is part of the FFmpeg source string | Reopening the app or resizing its window starts that source's buffer again | Leave the handle out of the signature and compare the picture size instead |
| Source copies on FFmpeg 9.x | FFmpeg 9 rejects `-thread_queue_size` before the audio inputs (seen in a user's log from a source copy) | Developer copies on a system FFmpeg 9 can't record; the installer ships 8.1 so users aren't affected | Move the option or drop it once the bundled FFmpeg moves to 9.x |
| Transitions export on the CPU (numpy) | Same maths as the preview's shader, testable everywhere, no GPU dependency | Heavy transitions take up to ~2 s per 1080p frame on 2 cores | Render export frames through WebGL/D3D on the GPU with the same shaders, keeping numpy as the fallback and the test reference |
| Single release channel | Only `stable` is published | No beta testing before everyone gets a build | Publish pre-releases from a `beta` branch and read `update_channel` in the updater |

## Effects export makes a lossless first pass
Effects are rendered with numpy from a lossless export of the joined picture (base.mkv), then spliced in, so an export with effects encodes the picture twice. Rendering only the needed frames straight from the parts would be faster.

The numpy renderer is also slow for the heaviest effects. Measured on 2026-12-04 on the 2-core Linux test machine at 1920x1080 (one core busy with another test): the particle effects (Snow and glitter, Confetti, Hearts and bubbles, Bokeh lights) take about 2 to 2.4 s a frame, Glitch 0.9 s, Disco lights and Grid of copies 0.5 s, Tracking boxes 0.3 s. A gaming PC with more cores will be faster (the frame is split across threads), but a long particle stretch still adds minutes to an export. Not yet measured on Windows.

## DirectShow mic path is only used when WASAPI doesn't list the mic
Mics only DirectShow lists are recorded through an FFmpeg `dshow` process into the same track pipe (48 kHz stereo). It's a second capture path to maintain; a direct WASAPI enumeration via IMMDeviceEnumerator would cover the same mics in-process.
