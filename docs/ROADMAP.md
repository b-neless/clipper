# Roadmap

Ordered by what matters most. Nothing here is shown in the app until it works.

## Next: make it solid on real PCs
1. Run the checklist in [TESTING](TESTING.md) on real gaming PCs (NVIDIA, AMD, Intel, a laptop with two GPUs) and fix whatever breaks.
2. Measure the in-game FPS cost per encoder and clip save latency ([PERFORMANCE](PERFORMANCE.md)).
3. Code-sign the installer (needs the owner's authorisation for a certificate).
4. Monitor capture through Windows.Graphics.Capture as a faster compatibility path than GDI.
5. A beta release channel.

Done in 2.1: one installer with everything bundled, release-based updates with hash checks, repair, single instance, Smart Setup and the Recording Doctor.

## Then: capture
- Per-game profiles (different FPS, quality and sources per game).
- Webcam as an extra source with a picture-in-picture export option.
- Chapters for long recordings from bookmarks, and "clip from recording" straight from the bookmark list.
- Pause/resume the buffer from the tray and a hotkey.
- Controller button combos as clip keys (XInput).

## Then: editor
- Multi-clip timeline with transitions (today Combine joins whole clips).
- Auto-captions from speech (local model, opt-in download).
- Zoom/pan keyframes for vertical exports that follow the action.
- Audio ducking for music under voice.
- Saved export presets ("TikTok", "Discord 10 MB", "YouTube 1440p").

## Ecosystem (not started: needs servers, accounts and the owner's go-ahead)
The PROJECT WAVER brief describes a platform around the clipper: accounts and profiles, cloud clips and share links, comments and reactions, messaging, voice, communities, live streaming, mobile apps, and moderation. All of it needs hosted infrastructure (and ongoing cost, privacy and moderation work) that hasn't been authorised. None of it appears in the app. Suggested order once it is: accounts → private share links → profiles → comments → communities; voice and streaming last.

## Later / needs research
- Automatic highlight detection. It needs per-game event sources (official APIs or log files) or local audio and visual heuristics. It won't use memory reading or injection.
- Optional share links via the user's own storage (e.g. a folder synced by their cloud drive). Waver itself won't host anything.
- Localisation.
