# Performance

## What was measured
Measured on 2026-12-03 in the development container. This is a 2-core Linux VM with no GPU, using x264 on FFmpeg test sources. **These are not numbers for a gaming PC** and shouldn't be compared with other clippers.

| Setup | Result |
|---|---|
| 3 sources, 720p30, x264, without the UI open | Kept up well enough for 10 s clips to come out complete (10.0 s) with every audio track starting at 0 |
| 3 sources at once, 720p30, x264, with Chrome running the UI | Encoder speed 0.65–0.85×, so the "can't keep up" warning shows. Clips come out shorter than asked (see Known issues) |
| Export: 10 s clip to 9:16 with text, sound effect, muted range, 0.5× part | Finished correctly. Output duration matched the editor's final length (12.1 s). Export time wasn't timed |
| Waver's own process (Python, HTTP server, UI events) | Not separately profiled. Most CPU goes to FFmpeg encoding |

## Install and build (measured on GitHub Actions)
| | |
|---|---|
| Installer size | 71.4 MB (`Waver-Setup.exe`, LZMA2) |
| Biggest part | FFmpeg 8.1 shared build (DLLs plus `ffmpeg.exe` and `ffprobe.exe`; `ffplay` is left out) |
| Full release workflow | 3 to 3.5 minutes per build (builds 2.1.2 and 2.1.3), including two self-tests, the doctor, and an install/uninstall round trip |
| Update download | 2.3 s for v2.1.1 from the development container (fast connection; home speeds will differ) |

## Opening a clip in the editor (measured)
A real 2-minute 1080p60 Waver clip with 3 audio tracks, on the 2-core Linux test machine, first open (nothing cached):

| | Before | Now |
|---|---|---|
| Audio tracks + waveforms | 5.0 s (6 reads of the file) | 1.2 s (1 read) |
| Filmstrip | 10.8 s, before the editor showed | 3.7 s, in the background (keyframes only) |
| Editor usable after | 15.8 s | 1.2 s |

## Where the numbers come from
The Performance page only shows measured values:
- **Recording FPS, encoder speed, dropped and repeated frames** come from FFmpeg's `-progress` output for each source.
- **Bitrate** is the size of the newest finished 1-second pieces on disk, divided by their duration.
- **CPU and memory** come from `psutil` for Waver and its FFmpeg children (CPU is averaged between refreshes), plus whole-system CPU and RAM.
- **Free disk** is for the clips folder's drive.

## Design choices for low impact
- Capture is done by FFmpeg, with no injection into games. With NVENC and no downscaling, `ddagrab` frames go straight from the GPU to the encoder. Waver tests this at start-up and falls back to copying frames if it fails. AMF, QSV and x264 always copy frames to system memory first.
- The buffer is plain 1-second files. Saving a clip copies bytes and remuxes, with no re-encode.
- Exports run one at a time. Quick trim is a stream copy.
- The UI polls nothing heavy: status comes over SSE, and only the Performance page asks for numbers every second, and only while it's open.

## Still to do on real hardware
- Measure the in-game FPS cost with each encoder at 1080p60 and 1440p60.
- Measure clip save latency (key press to "Saved" toast) and memory over a 4-hour session.
- Compare with NVIDIA Instant Replay and Medal on the same PC and game.
