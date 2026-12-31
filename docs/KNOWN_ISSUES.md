# Known issues

## Fixed: a clip could include footage from a previous session (stale buffer)
Reported symptom: clipping or recording sometimes captured old footage, as if old buffer/temp segment files weren't being deleted.

**Root cause.** The rolling buffer lived in one fixed temp folder, `%TEMP%\waver_buffer\<source>\g00001, g00002, ...` (`recorder.py`). The *only* thing that kept a new clip free of old footage was `Recorder.start()` deleting that whole folder on a fresh (not format-change) start, with `shutil.rmtree(self.buffer_dir, ignore_errors=True)`. Two weaknesses combined:
1. `ignore_errors=True` silently swallowed a failed delete. On Windows a `.ts`/`.log` still held open by a just-killed FFmpeg, by antivirus, or by a leftover Waver instance means the old run folders survive the "wipe".
2. Nothing tied a run folder to the session that made it. `SourceRunner.__init__` recovers its generation number from whatever folders are on disk (`max(self._generations())`), and `_signature()` carries no session/time marker, so any surviving folder with the same capture settings looked like the current session's own earlier run. `_forget_incompatible()` kept it (signature matched) and `snapshot()` joined it into the clip. Result: a clip that silently included footage from a previous session (or a crash's leftovers).

**Fix.** Capture now records into a per-session folder: `%TEMP%\waver_buffer\<session-id>\<source>\g*\` (`Recorder._reset_buffer`). A fresh start allocates a new session id and a new folder and only ever reads under it, so footage recorded before that instant is physically outside the tree a clip reads and can never be joined in — even when deleting the old folder fails. Old session folders are still removed on start (`_purge_old_sessions`), but only to reclaim disk; a folder that can't be removed is simply never read. Reproduced and guarded by a regression test in `tests/backend_test.py` (plants a previous session's run, simulates the locked-file delete failure, and checks the stale run is invisible to the new session and absent from the clip). Verified in preview on Linux; the Windows locked-file case that triggered it in the wild has not been reproduced on Windows.

## Real game capture isn't confirmed yet
Every release is installed and tested on a Windows machine by GitHub Actions, but that machine is a virtual server with no graphics card. It proves the app installs, starts, finds its built-in FFmpeg, encodes video and opens system audio. It can't prove that screen or game capture works on a gaming PC. The first run on a real PC may turn up bugs. Run *Test my recording* (Capture setup, or Ctrl+K) and, if it fails, *Settings → About & help → Save diagnostics* and send the zip.

## The clip card is an opaque window (no WebView2 transparency), and that rendering isn't verified on Windows
The card used to be a transparent WebView2 window: `transparent=True` plus a transparent HTML body, so only the card's rounded rectangle was painted and the game showed through the rest. On at least one real Windows PC that did not work — WebView2 rendered a **solid white rectangle** behind the transparent page — and two attempts to fix it while still relying on WebView2 per-pixel transparency did not hold.

**What it does now.** The overlay no longer depends on WebView2 transparency at all. The window is created fully **opaque** (its `background_color` is the card's dark colour, `#060F1B`, and `ui/pulse.html` fills the whole viewport edge-to-edge with that same dark background — the inset gap and the outer drop-shadow, which both needed transparency, are gone). Because the page paints *every* pixel, no white can show regardless of what WebView2 draws behind it. To stop it reading as a hard rectangle, the window's corners are rounded with a Win32 region (`win32.round_window` → `SetWindowRgn(CreateRoundRectRgn(...))`), re-applied on every show because the window is resized per monitor/DPI and a region doesn't scale. The slide-in animation now moves the whole opaque window in from the screen edge (`PulseCard._slide`, stepping `win32.place_overlay`) instead of sliding the card against a transparent background; the page just fades its content in.

**Trade-off and uncertainty.** Click-through is dropped: click-through (`WS_EX_TRANSPARENT`) only applied while the window was layered for transparency, and the window is no longer layered. The card is a no-activate tool window shown in a corner for a couple of seconds, so a click on it won't steal focus from the game, but during that window a click lands on the card instead of passing through. This whole path (opaque window, `SetWindowRgn` rounding, the window-slide animation, per-monitor sizing) is Win32/WebView2 rendering and **cannot be exercised on Linux** — `tests/pulse_test.py` only covers the pure show/hide/idempotency logic. It has not yet been run on a real Windows PC; the expectation (no white under any circumstances, because nothing is transparent) is reasoned, not measured.

## The clip overlay is a resident (but hidden) window
The overlay window is created once at startup on the GUI thread and kept for the whole run, hidden and parked off every screen until a clip shows it. It has to be created up front: an earlier attempt that created it on demand from a capture thread made the card appear on a solid white rectangle, and creating it at startup avoids that. The cost is that a hidden helper window exists for the session even when you never clip (it has no taskbar/Alt+Tab entry and is excluded from captures). Making the overlay genuinely non-resident — gone entirely until a clip — would mean drawing the card with native Win32 layered-window code (`WS_EX_LAYERED` + `UpdateLayeredWindow`) instead of a WebView2 window, which is a larger, harder-to-verify change; noted as a possible future direction, not done.

## The clip sound depends on winsound and isn't verified on a real PC
The clip sound is rendered to a 16-bit PCM wav (verified on CI) and played with `winsound.PlaySound(SND_ASYNC)`. If a clip plays no sound on a real PC, `_play` now logs the reason (missing file, play error) instead of swallowing it; check the log. Common non-bugs: *Settings → Sounds* disabled, or the per-event "clip" toggle off.

## A reversed part plays forwards in the preview
Right-clicking a video part → "Reverse" makes it export backwards (an FFmpeg `reverse` on that segment, verified by a test). The editor preview plays the real `<video>` element, which can't play backwards smoothly, so a reversed part shows **forwards** in the preview with a ⟲ badge — the exported file is correct, the live preview of that part is approximate. (Same class of trade-off as the approximate-colour note.) Audio is not reversed with the video. A frame-stepping reverse preview would be the fix.

## The installer isn't code-signed
Windows SmartScreen says *"Windows protected your PC"* the first time. Click **More info → Run anyway**. Signing needs a paid code-signing certificate, which hasn't been bought (it needs the owner's authorisation and an identity check). Until then, the release page publishes a SHA-256 hash for each installer, and Waver checks that hash before installing an update.

## Compatibility capture is slower
When Windows won't give Waver the graphics card for Desktop Duplication (laptops with two GPUs, Remote Desktop, virtual machines, some old drivers), Waver records that screen with GDI instead. GDI copies every frame through the CPU, so it costs more CPU and may not hold 60 FPS at high resolutions. GDI can also show black for some full-screen exclusive games. Capture setup says when it's in use. Updating the graphics driver is the usual fix.

## When the encoder can't keep up
If the Performance page says *"The encoder can't keep up"* (encoder speed below about 0.92×), FFmpeg is falling behind real time. While that's happening:
- saved clips can be **shorter than asked**, because the newest seconds haven't been written yet;
- a source can be **missing from a save** if it has no finished pieces;
- audio can **start late** in a clip or drift from the picture.

With CPU encoding, Waver steps down to a lighter preset by itself in the first minute of a session (it restarts the buffer once to do that, and tells you). After the first minute it only warns, so it never throws away a buffer you might want. Waver pads late audio with silence in the editor and in exports, so edits stay in sync. The fix for the recording itself is lighter settings: a GPU encoder, a lower resolution or FPS, or fewer sources. *Use recommended settings* (Ctrl+K) picks settings from a real encoder test on your PC.

## Logo and licences
- **Logo rights.** The wave logo was supplied by the owner. Confirm you hold the rights to it (or that it's original) before selling or widely distributing Waver.
- **FFmpeg is GPL.** The installer ships a GPL build of FFmpeg (BtbN, pinned in `packaging/ffmpeg.lock.json`). Distributing it means following the GPL: the licence and a source link are in `ffmpeg\LICENSE.txt` and `ffmpeg\SOURCE.json` inside the install folder, and in [THIRD_PARTY_NOTICES](../THIRD_PARTY_NOTICES.md). A closed-source commercial Waver would need an LGPL FFmpeg build instead, which drops libx264 (CPU encoding would then need another encoder).

## Changing the recording format restarts capture
Capture restarts keep what's already recorded, but footage in a different format can't be joined into one clip without re-encoding. So changing resolution, frame rate, encoder, codec or which audio tracks are recorded starts fresh (clips right after still come out full length, recorded partly after the key press). Changing bitrate, quality, microphone or clip length keeps everything. A window that's resized or reopened also counts as a new format. A format change keeps the same per-session buffer folder, so same-format runs still join across the restart; only a brand-new session (relaunch, or capture stopped and started) opens a new folder.

## Resizing on the graphics card is NVIDIA-only for now
With NVIDIA, a screen recorded smaller than it is gets resized on the graphics card. With AMD, Intel and the CPU encoder, resizing still happens on the processor, which costs performance. Capture setup says when that's happening and offers full resolution instead.

## Transitions take a while to export
Transitions are rendered on the processor, frame by frame, before the rest of the export. On the 2-core test machine a
1080p frame takes 0.04 s (Dissolve, Wipe) to 2 s (Dream dissolve, Whip pan, RGB fracture); a gaming PC with more cores is
several times faster, and only the frames inside transitions pay this. The export's progress bar includes it.
In the preview the sound switches at the middle of a transition; the export crossfades it.

## Measured on Linux only: start-at-press, sleep and restart handling
Recording start times, the sleep simulation (pausing the app and FFmpeg) and capture restarts were measured on Linux with a test capture source. Real Desktop Duplication / window capture, GPU encoders and how Windows clocks behave across sleep weren't measured. A capture started just for a recording (an app that wasn't being captured) can only start at its first frame, about 0.2 s after the press here and likely 0.5-3 s on Windows.

## After a capture restart there's a gap in the middle of a recording
The parts are joined, but the second or two while FFmpeg comes back isn't recorded.

## Gizmo test: gradient-and-glow text colour check fails in the Linux test environment
`tests/gizmo_test.py` "a gradient and glow style exports with the preview's colours" fails on this Linux box both before and after the Dec 18 changes (same numbers), so it isn't caused by them; not yet investigated (likely the headless browser's rendering of the glow).

## Memory: capture is most of it
Waver captures every monitor all the time so a clip is instant; each screen is an FFmpeg process (with NVENC it also holds a GPU context). Turning off "Clip every monitor" (Settings) captures one screen and roughly halves that part. The window's WebView2 is set to low memory in the tray but keeps running so the app opens instantly.

## Other limits
- **The clip card can't show over exclusive full-screen games.** It's a window that never takes focus, so it appears over borderless and windowed games (most games' default) but not over exclusive full screen; there Waver doesn't try (drawing a window over exclusive full screen can minimise the game) and only the clip sound plays. ShadowPlay and similar tools draw inside the game with an injected overlay; Waver doesn't inject into games (anti-cheat). Leaving the card out of captures needs Windows 10 2004 or later; on older Windows it can show up in a full-screen recording.
- **The clip card hasn't been run over a real game yet.** The window styles, focus and capture exclusion were checked on the Windows CI runner with test windows; the pywebview card itself, multiple monitors, DPI scaling and Alt+Tab were not tried on a real PC.
- **"Suppress during competitive games" from the spec isn't there.** Waver can't tell which games are competitive; *Hide over full-screen apps* and *Sound only* cover it for now.
- **Captions** are managed in the Captions tab and burned/exported as files, but they aren't shown as blocks on the timeline yet, and automatic (speech-to-text) captioning isn't built — you type the lines. VTT import isn't supported.
- **Export: , colour-space choice or image sequences yet** (there are no captions in the editor yet). The size estimate is the target bitrate times the length; software H.264 often comes in under it on simple footage.
- **Waver starts with Windows by default (in the tray).** It uses a little memory and keeps capture running from sign-in, so the clip key always has the last few minutes ready. Turn it off in *Settings → General → Open Waver when Windows starts*, or in Windows' *Startup apps*.
- **The custom title bar (Settings → Labs) is experimental.** It hasn't been tested on Windows. The default uses the native title bar tinted to match.
- **Some anti-cheat games block window capture.** Record the screen instead. Waver doesn't try to get around anti-cheat.
- **Per-app audio needs Windows 10 version 2004+.** On older builds Discord can't be split out.
- **HEVC and AV1** depend on the PC having those encoders. Waver only offers what it has tested.
- **The editor's colour preview is approximate.** Exports use FFmpeg filters; the preview uses CSS.
- **Most players only play the first audio track** of a "Keep tracks" export. Use "Mix into one" for anything you post.
- **The library database is per clips folder.** Moving the clips folder starts a new library there.
- **Running from source** (`python clipper.py`) still needs Python and FFmpeg on PATH. That's for development only; the installer has neither requirement.

## A paused transition can show a slightly different moment than the export (under investigation)
Pausing the editor inside a Slide transition and comparing with the exported frame at the same time showed the slide further along in the export (roughly 0.1 of the transition) in one test on 2026-12-04. Playback and the transition formulas themselves are checked by tests/transitions_test.py. Since then every part between transitions or animations is cut to an exact number of frames, which removed a one-frame drift that tests/anim_test.py caught; the Slide comparison hasn't been repeated, so this stays open until a test covers it.

## Keyframe limits
- Keyframes cover position, size, rotation and opacity of texts and images. Keyframes on video parts and on colour or effect settings aren't built.
- Every keyframe eases in and out the same way (smoothstep); there's no per-keyframe curve yet.
- Timing follows the clip, so inside a part with a speed change the export's pace follows the output while the preview follows the clip, as with text animations.

## Text style limits
- A gradient fill replaces the background box behind a text in the preview (the export draws both).
- In letter-by-letter animations the preview draws the glow and shadow round all the letters together, the export round each letter; where letters overlap the shading can differ slightly.
- The glow measured slightly stronger in the preview than in the export in the test (both within the test's limits).

## Text animation limits
- Letter-by-letter animations draw each letter on its own, so a text's background box isn't shown during them, and kerning between letter pairs is lost while they run (the preview does the same).
- A text animation's progress runs evenly in output time; if a text spans a part with a speed change, the export's pace inside that stretch follows the output, the preview's follows the clip.


## Effects that need to find the person
CapCut's Body effects (outlines, glows, clones and replaced backgrounds round a person), its pet effects, and the person-outline effects in Comics and Graffiti find the person in every frame. Waver has no person or face segmentation, so it has none of these. Doing them would mean bundling a segmentation model and running it per frame in both the preview and the export.

## FFmpeg left running if Waver is killed
If Waver is ended without closing normally (killed from Task Manager, a crash, or a test harness sending SIGTERM in preview mode), its recording FFmpeg keeps running until the next launch, which ends leftover FFmpeg processes (instances.py). Seen on 2026-12-04 in preview mode on Linux after a test stopped the app with SIGTERM. Tying FFmpeg to Waver with a Windows job object (kill on close) would end them straight away; not built yet.

## Auto-share to Discord
- **The webhook is a secret and the upload is to Discord.** Anyone with the webhook URL can post to that channel, and whatever is on screen during the clip is uploaded there, so don't run it while banking or showing private messages. Waver keeps the URL only in `settings.json` on the PC and sends it to no one but Discord; the URL is checked to be a real Discord webhook before anything is posted.
- **The actual upload hasn't been exercised in CI.** The build machine has no outbound network, so the multipart POST to Discord has only been run as code; building and compressing the clip to fit the size limit is tested in preview. The first real run may surface webhook quirks (rate limits, boosted-server size tiers).
- **Discord's free limit is small.** 10 MB per file on a free server means a 2–3 minute clip is compressed hard and will look soft; raise the limit if the server is boosted or you have Nitro, or shorten the clip. Waver re-encodes once at a lower bitrate if the first pass comes out over the limit.
- **Re-encoding costs some CPU/GPU.** Each shared clip is re-encoded (on the GPU encoder when one is available) off the buffer, so it doesn't touch recording, but on a CPU-only PC a short clip every minute adds load. Use a longer interval or a GPU encoder if it competes with a game.
- **One video per round.** Auto-share posts the first recording source only; it doesn't send a separate file per screen/window, and it mixes the audio tracks into one so Discord plays them all.

## Timeline snapping limits
Snapping covers dragging and trimming a single text, image, effect or sound, moving several selected items at once (whichever group edge lands closest snaps), the in/out trims, and mute ranges. Snapping is on by default; the magnet button and Alt (bypass) control it. The video parts themselves are magnetic by nature — they always sit flush in play order and dragging one drops it into a slot (it can't be left in a gap), so there's no separate snap toggle for reordering them.

## How far the editor is from CapCut (unified overlay timeline)
What now matches CapCut: text, images, GIFs and stickers share **one** stack of overlay tracks (not separate type groups); you can drag any overlay item vertically into any track and mix types on a track; a higher track draws on top, and that z-order is honoured identically in the preview and the FFmpeg export (verified in `tests/ui_test.py` and `tests/backend_test.py`). What still differs, deliberately or not:
- **The main video track is a magnetic row of parts you reorder, like CapCut — but the parts come from one source clip, not many imports.** The timeline runs in play order: split the clip with S, select a part and drag its edge handles to trim it (or back out to recover footage), and drag a part sideways to drop it into another slot (the rest make room). Trimming the left edge doesn't snap (the right edge snaps to the playhead). What CapCut's main track also does and this doesn't: import several *separate* clips onto it. Here the parts are windows of the one captured source (reordered, sped, reversed, cut), not independent media files — so there's no "append another video to the main track." (The timeline is non-destructive: a part is a source window placed in the output order, and reordering rewrites that order, not the source.)
- **No picture-in-picture video overlays.** CapCut overlay tracks can also hold a second *video*; here overlays are images/GIFs/stickers and text only (there is a single video source). Audio tracks and the effects lane also stay separate rows (CapCut keeps audio separate too; its "effects" are adjustment clips).
- **A duplicated part shares its footage with the original**, so a text or image placed on that footage shows during both copies in the preview and export, but its block appears once on the timeline (over the first copy).
- **After the end of the video is black only.** You can place text, images and sounds after the video and the edit runs on in black until they end, but effects stop at the end of the video (there's no picture for them), and the main video can't start late (it always starts at 0:00, like CapCut's main track with its magnet on).
- **A track's height only orders text and images.** An effect affects the whole picture under the text and images wherever its block sits, and a sound plays wherever it sits; moving them up or down is just for keeping the timeline tidy (CapCut's effects can be limited to the tracks below them; Waver's can't yet).
- **One track is not time-exclusive.** CapCut won't let two clips overlap in time on the same track; here two items *can* overlap on one track, and when they do the topmost one intercepts clicks/drag. Z-order between them is still deterministic (images under text, then array order) and matches the export.
- **Captions** render above all overlays in the preview but are composited as track-0 text in the export (that is how `startExport` appends them). They only differ visually if an overlay on a higher track spatially overlaps a caption — rare, since captions are bottom-anchored subtitles.
- **Not seen on a real GPU.** All of the above is verified in preview mode (Linux, FFmpeg test sources) and in the exported files; preview on a real GPU and export speed on a gaming PC are unrun.
