# Changelog

## 2.1 (2026-12-03): Waver is an app
Releases are numbered `2.1.<build>`; each push to `main` that changes the app makes a new build.

**New**
- **Transitions.** 27 of them, each its own effect rather than renamed copies: Dissolve, Dip to colour, Luminance dissolve, Dream dissolve, Light leak, Film burn, Whip pan, Slide (push, cover or reveal, with an optional bounce), Crash zoom, Camera roll, Impact shake, RGB fracture, Digital tear, Pixel collapse, Block corruption, the Waver wave, Water ripple, Shockwave, Liquid melt, Wipe, Shape reveal (circle, diamond, square, star), Clock wipe, Shutter, Grid mosaic, Cube, Card flip and Anime impact. Click the round button on a cut, pick one from the animated previews, then set its length, easing and settings (direction, colour, focus point and more); *Preview* plays it on your clip, *Use on every cut* copies it. A transition sits across its cut and uses the footage beyond the cut on both sides, so your edit keeps its length; when there isn't enough footage, Waver says so and shortens it. The sound crossfades under it in the export.
- **Effects track.** The new Effects tab lays an effect over any stretch of the edit, on its own Effects lane: Glitch, VHS, Camera shake, Zoom pulse, Blur, Strobe, Black and white flash, Film grain, Light leak, Mirror, Split screen, Colour split, Pixelate, Vignette, Negative, Neon edges, Fisheye, Heat haze and Sparkle, each with its settings. Drag the block to move it or change its length; effects can overlap. They apply over transitions and animations, under text and images. The export renders the same formulas on the finished picture, so it matches the preview frame for frame (it makes one extra lossless pass for this, so exports with effects take longer).
- **Looks and colour adjustments that export exactly as previewed.** The Look panel has 28 looks (Vivid, Punchy, Teal and orange, Warm, Golden hour, Cool, Arctic, Black and white, Noir, Sepia, Vintage, Faded, Matte, Pastel, Moody, Night, Neon city, Forest, Sunset, Ocean, Desert, Bleach bypass, Cross process, Film, Retro, Dreamy, Crisp) with a strength slider, and Temperature, Tint, Saturation, Exposure, Contrast, Highlights, Shadows, Whites, Blacks and Fade sliders (double-click one to reset it). Everything becomes one colour lookup table: the preview shows the video through it on the graphics card and the export applies the very same table, so colours no longer shift between the two. Older projects keep their look and sliders.
- **Text animations.** In the Text panel, pick how a text comes in, goes out, or keeps moving: Fade, Pop, Rise, Drop, Slide from left or right, Shrink in, Spin, Flip, Blur, Wipe, Stretch, Typewriter, Letters fade up, Letters drop, Letters pop, Letters spin and Letters blur in (In and Out), and Pulse, Wiggle, Bob, Flicker, Shake, Wave, Letters jump and Swing (Loop). The letter-by-letter ones move each letter on its own. Images, GIFs and memes get the same whole-picture animations (in the Edit panel when one is selected). The export draws every frame the way the preview does; a test compares them mid-animation.
- **Animations for parts of your video.** Select a part and pick how it comes in (In), goes out (Out) or moves the whole time (Combo), from animated previews: Fade, Zoom in, Zoom out, Slide, Drop, Rise, Spin, Pop, Swing, Blur, Flicker, Glitch, Wipe, Circle, Blinds, Pixelate, Flip and Stretch, each as In and Out, plus Pendulum, Rocking boat, Pulse, Shake and Sway as Combo. Set each one's length and settings; *Preview* plays it on the clip. The preview draws them with the same formulas the export renders, frame for frame. A transition on a cut plays instead of the In or Out animation at that cut. Splitting a part keeps its In animation on the first half and its Out on the second.
- **13 more transitions (40 in all):** Strobe cut, Doors (open or close, either way), Quarters, Sliding strips, Card (the next shot grows out of a card, or this one shrinks away), Fall back (the shot tips over backwards in 3D), Swirl, Wave, VHS, TV static, Glow flash, Dot screen and Tile flip, each with its own settings. Shape reveal also has a heart. They were chosen after going through CapCut's transition panels: between them and the first 27, Waver now covers the kinds of transition CapCut groups as Classic, Basic, Glitch, Distortion, Blur, Slide, Mask, 3D and Light, as Waver's own effects. As before, the preview and the export use the same formulas, and a test compares them for every transition.
- **Move, resize and rotate text and images right on the video.** Click one to select it: drag to move (it snaps to the middle of the frame with a guide line; hold Alt to move freely), drag a corner to resize it around its middle, drag the round handle to rotate it (snaps to 0°, 90°, 180°; hold Shift for 15° steps), or click the × to delete it. Double-click text to type straight onto the video. The Text and Edit panels have exact Position, Scale and Rotate boxes and buttons to line it up with the frame's edges or middle. The export draws text in the same place, size and angle as the preview.
- **More timeline buttons:** Delete left (Q) and Delete right (W) of the playhead, your own markers on the ruler (N; [ and ] jump between markers and bookmarks), and Mirror or Upside down for the selected part (also in the Edit panel), shown in the preview, inside transitions and in the export. B also splits, as in other editors.
- **Frame shape menu under the preview.** Original, Custom (any width × height), 16:9, 4:3, 2.35:1, 2:1, 1.85:1, 9:16, 3:4, 5.8-inch, 1:1, and under *More* 4:5, 5:4, 3:2, 2:3, 21:9, 32:9, 2.39:1 and 2.40:1, each with a little rectangle of its shape; your last three shapes come first. *Fill frame* crops the picture (drag it to choose what stays); *Fit inside* keeps all of it over a blurred copy or a colour of your choice. The export is made at that shape (for example 1080 × 1920 for 9:16 at 1080p, 1080 × 2338 for 5.8-inch), and transitions are drawn inside the frame.
- **What you see is what you export.** The editor draws transitions with a WebGL shader and the export renders the same formulas, frame by frame; a test compares the two for every transition.
- **A clip card over your game.** When you press the clip key, a card slides into the corner: *Saving clip* with a countdown while it records the rest, then *Clip saved* with the thumbnail, length and game. It's on by default (*Settings → Overlay*), never takes focus, and the setting and corner now apply straight away.
- **Sonar Sweep is the clip sound** (you can still pick any of the 100 in *Settings → Sounds*).
- **Starts with Windows, in the tray.** Waver now opens quietly at sign-in with no window, so the replay buffer is ready before you start a game (existing installs are switched on once; turn it off in *Settings → General*). Opening Waver from the Start menu while it's in the tray brings the window up instead of restarting it, so the buffer keeps going. The installer no longer has its own start-up checkbox; Waver keeps the entry pointing at the current install, and uninstalling removes it.
- **100 clip sounds** to choose from in *Settings → Sounds*: 50 instruments (mallets, bells, keys, plucks, pops, tones, swooshes, game sounds) and 50 ocean sounds (drops, bubbles, waves, underwater, sonar, ripples, sea life, tide chimes). They're made in Waver with modal and FM synthesis and a stereo room reverb, then levelled so none is louder than the rest.
- **A simpler Home**: one status line, the clip key and length, a live recording strip, Save clip / Record / Screenshot, and each source with its audio meters.
- **Select several things in the editor** with Shift or Ctrl + click (Ctrl + A for everything): move them together, or delete them in one undo step.
- **Zoom out to 25%** in the preview, and **full-screen controls** (play/pause, ±5 s, a scrub bar, mute, exit) that hide while you watch.
- **Zoom into the preview** with Ctrl + scroll (up to 800%, around the mouse). Scroll or drag with the middle button to move around; Ctrl + 0, a double-click or the zoom badge fits it again. Ctrl + scroll over the timeline zooms the timeline.
- **A real Windows app.** `Waver-Setup.exe` installs Waver for your user (no admin prompt), with the wave logo on the app, Start menu, taskbar, tray and installer. Uninstall from Settings → Apps.
- **Nothing to install by hand.** FFmpeg (the video engine) and everything else ships inside. The FFmpeg build is pinned and its SHA-256 is checked when Waver is built.
- **One Waver at a time.** Opening Waver closes any running copy of another version first, including older Waver and Clipper versions, and stops leftover recording processes. The same version is brought to the front instead.
- **Updates from releases.** Downloads in the background, checks the SHA-256, installs on restart or next launch, never during a recording. *Repair Waver* reinstalls the current version.
- **Smart Setup.** Detects the graphics card, CPU, RAM, battery and which encoders actually work, and recommends settings. First-run setup offers them as "Recommended for this PC".
- **Test my recording (Recording Doctor).** Records a few real seconds from every source and checks the picture (not black, right size), encoder speed, and each audio track (present, not silent, not starting late). Saves the last working settings so you can go back to them.
- **Health check** and an About section with version, build and the video engine's version.
- **Midnight Tide** design: new default theme, palette and logo; dark native title bar tinted to match; a high-contrast theme; an experimental custom title bar under Labs.
- **Compatibility capture.** When Windows won't give Waver the graphics card for screen capture, it switches that screen to a slower GDI capture that always works, and says so.
- **CPU recording lightens itself.** If the processor can't keep up in the first minute of a session, Waver steps the CPU encoder to a lighter preset (veryfast → superfast → ultrafast) and tells you, instead of saving clips that come out short.

**Fixed**
- Closing Waver during an export left FFmpeg running in the background; exports are now stopped when Waver closes, and Cancel also works while transitions, animations or effects are being rendered.
- Home said "Looking for screens" and "Getting ready" while everything was working. Those messages are gone.
- Shift + click on a clip card outside the library started a selection.
- **Opening a clip was slow, and pressing Play while it opened said "Everything is cut".** The editor read the clip once per audio track, again per waveform, then decoded every frame for the filmstrip. Now one pass reads all tracks and waveforms (a 2-minute 1080p60 clip with 3 tracks: 15.8 s → 1.2 s on the 2-core test machine), and the filmstrip is built from keyframes in the background. A loading screen covers the preview while it opens; Play pressed meanwhile starts playback when it's ready, and editing keys wait.
- **Live audio meters updated once a second.** They now get levels about 30 times a second while a meter is on screen (nothing is sent otherwise), rise instantly and fall smoothly, on a dBFS scale.
- **"Download and update" closed Waver and never installed.** The installer's first step closed "Waver.exe and everything it started", and an update is started by Waver, so the installer closed itself too. It now closes only programs running from Waver's install folder. The button also shows download progress instead of doing nothing visible for 20 seconds, and a background download and a click can no longer collide ("being used by another process"). Every Windows build now updates a running installed Waver and fails if the install doesn't finish.
- **Capture restarts no longer empty the replay buffer.** A glitch, a game switching to full screen or a settings change used to throw away everything recorded. Each capture run now keeps its own pieces, and a clip joins the runs (a clean cut where the restart was). Only a change of format (resolution, frame rate, encoder, audio tracks) drops older footage.
- **Lag in games when recording a bigger screen at 1080p.** Every frame was copied from the graphics card to the processor to be resized, then sent back. With an NVIDIA card Waver now resizes on the graphics card (tested at start-up), skips resizing when the screen is already that size, recommends full resolution where the graphics card can't resize, and warns on Capture setup when resizing still happens on the processor.
- **Clips are always the length you picked.** A 2-minute clip used to contain only what had been recorded so far: press the key 45 seconds after Waver started and you got 45 seconds. Now Waver records the rest after the key press (countdown in a toast, the pill and Home, with *Save now* to stop early). *Settings → Clips → Always save the full length* turns this off.
- **Changing the clip length wiped the replay buffer**, so the next clip came out short. The buffer now grows to fit a longer clip without restarting capture.
- The recording pill showed how many seconds were buffered; it now shows the clip length the key saves, and the countdown while a clip is finishing.
- The app said "Recording" before any frames arrived. It now shows "Starting" until FFmpeg reports real frames, and restarts a source that stops producing frames.
- Encoder speed was FFmpeg's average since start, which start-up lag kept low for a long time (the build machine showed 0.81×). It's now measured over the last few seconds.
- "Unknown error occurred" from FFmpeg is now a sentence that says what happened and what to do.
- Encoder detection failed on PCs where screen capture failed, leaving no encoder. It now tests encoders with a generated picture.
- A failing GPU encoder now falls back to the next working one, with a notification.
- Microsoft Store apps (Terminal, Settings and others) were detected as games.
- Older settings files moved to the new Midnight Tide theme when they used the old default.

**Removed**
- Explanation notes about recent changes on Capture setup and Home, long toast texts, and release notes in update pop-ups and Settings.
- The *Install FFmpeg* button and any instructions to install Python or FFmpeg.

## 2.0.0 (2026-12-03): Clipper becomes Waver
A rebuild of the whole app around the PROJECT WAVER brief.

**New**
- New Obsidian design: Insights-style library, icon rail, recording pill, 11 themes, and appearance settings (accent, density, radius, motion, font size, card size).
- Home page with live buffer status, quick actions, recent clips, "Continue editing", stats, live sources and notifications.
- Library: folders with drag and drop, favourites, notes, custom thumbnails, group by day, smart search, multi-select bar, Combine, batch Export for Discord, Copy as file, Recently Deleted (30 days) and Import.
- Capture: long-clip key, post-roll, screenshot key, bookmark key, full recordings (manual or per game session) with bookmarks, crash recovery, game detection, buffer only while playing, extra app tracks, encoder choice with H.264/HEVC/AV1.
- Editor: speed per part, image/GIF overlays, sound effects (12 built in plus import), looks and colour sliders, fades, 1:1 and 4:5 crops, WebM/GIF/MP3 export, fit under N MB, Quick trim, For Discord, export queue with ETA and cancel, autosaved projects, bookmarks on the ruler and a shortcuts sheet.
- Storage page with safe automatic cleanup. Performance page with live FFmpeg and system numbers.
- Command palette (Ctrl+K), first-run setup with presets, sound packs, Pulse pop-up, diagnostics zip.

**Changed**
- New installs use F8 as the clip key (was F9). Existing Clipper settings carry over, including your key, encoders and clips folder.
- Data folder `%APPDATA%\Waver`. New installs keep clips in `Videos\Waver`. Library data moved from `.clipper` to `.waver` automatically.
- `Clipper.bat` is now `Waver.bat`.

**Fixed**
- Exports with image or GIF overlays failed with "Invalid file index".
- Audio that started later than the picture (when the encoder fell behind) shifted to the start in the editor preview and in exports. It's now padded so it lines up.
- The Performance page showed 0% CPU for Waver and no bitrate.

## 1.x: Clipper
Replay buffer, multi-screen and window capture, separate audio tracks, basic editor (split, cut, trim, mute ranges, text, vertical), library and auto-update.
