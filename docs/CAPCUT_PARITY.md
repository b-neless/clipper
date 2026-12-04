# CapCut parity

Where Waver stands against CapCut's desktop editor, feature by feature. Waver's equivalents are written from scratch:
no CapCut code, assets, effect files or branding.

## How this was researched, and its limits
- **Not inspected live.** CapCut hasn't been installed or run for this work, so no CapCut asset has been rendered or
  analysed frame by frame. Driving CapCut on the owner's PC with computer control is possible, but needs the owner's
  go-ahead; until then, nothing here claims a frame-level match.
- **Sources so far:** the owner's screenshots of CapCut for Windows (installer, timeline toolbar, Effects, Transitions
  and Animation panels, captured December 2026, version not shown) and the owner's written brief.
- What was seen in CapCut 9.9 on the owner's PC on 2026-12-04 is in [CAPCUT_INSPECTION_NOTES](CAPCUT_INSPECTION_NOTES.md).
- Reference names below are **names seen in a screenshot only**. Their behaviour, durations and settings are *not
  inspected*; a "possible Waver match" is a guess from the name and thumbnail, to be confirmed or replaced after
  inspection.

## Transitions
CapCut's transition categories seen: Trending, Pro, Overlay, Light Effects, Movement, Blur, Basic, Mask, Slide, Glitch,
Distortion (the list scrolls further).

| Reference name (screenshot) | Category seen | Status | Possible Waver match (unconfirmed) |
|---|---|---|---|
| Mix | Trending | Not inspected | Dissolve |
| Black Fade | Trending | Not inspected | Dip to colour (black) |
| Slide Left | Trending | Not inspected | Slide (push, left) |
| Lens Blur | Trending, Pro | Not inspected | Dream dissolve (closest; a dedicated defocus is planned) |
| Bubble Blur | Trending, Pro | Not inspected | None yet |
| Sparkle Blur | Trending, Pro | Not inspected | None yet |
| Page Turning II | Trending, Pro | Not inspected | None yet (page turn planned) |
| Petal Wind | Trending, Pro | Not inspected | None yet (particle engine needed) |
| Paper Ball | Trending, Pro | Not inspected | None yet |

Waver's own 27 transitions (each a separate algorithm, all preview- and export-verified) are listed in
[CREATIVE_ASSET_REGISTER](CREATIVE_ASSET_REGISTER.md).

## Animations (In / Out / Combo)
Seen in the owner's screenshot of the Animation tab (In): Skew Shake, Halftone Emo, Graffiti Party, Fade In,
Retro …e-in 2, Assemble, Torch Reveal, Vertic…hutter, Zoom 1, Neon Love, Fan Blades, Perspe…e Tilt, Shove & Slam,
Slide Left, Parti…eaves, Rotar…ander, Tesseract, Dark Tremors, Mini Zoom, Jet Engine, Click Open, Strang…rtal 2,
Black Hole, Glowi…lybox, Pop n Swipe, Pink Plastic, 2026 …endar; older screenshot: Unfold, Tesseract, Puzzle, Fade In,
Zoom 1, Obli…ines, Swoosh, Old TV. Categories seen: Trending, Basic, Light, Glitch, Mask, 3D, Vibration.
**Status: not inspected, and Waver has no animation system yet.** It's next after the timeline toolbar.

## Effects
Categories seen: Favourites, Video effects, Body effects (Trending, Pro, Hits, Clone, Glowing lines, Stroke,
Hallucination, Superpowers, Role, Mood). Names seen: Sparkly Angel, Flame Outline, Lonely Static, Aurora, Neon …hones,
Rotation Twist, Shy, Musica…otes 2, Hurricane, Looping Arrows, Isolated B&W, Flame Trails, Neon Doodle, Scan 2,
Mosaic Clone, Diffuse Light. **Status: not inspected; Waver has no effects system yet.** Body effects need a real
subject mask (segmentation model) and won't be labelled as body effects until one exists.

## Editing features from the owner's brief
| Feature | Waver status |
|---|---|
| Transitions at cuts: click the cut, pick from animated previews, duration, easing, settings, apply to every cut, preview on the clip | Done (this release) |
| Preview matches export for transitions | Done: same formulas, compared by test |
| Audio crossfade under transitions | Done in export; the preview hard-cuts the sound at the middle |
| Undo / redo buttons and Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z | Done (buttons sit above the timeline); history panel not built |
| Split at playhead, delete selected | Done |
| Delete left / right (Q / W) | Done. Ripple delete is how Waver always works (cut parts close up). Duplicate: not started |
| Markers (add, name, colour, jump) | Added with N in rotating colours, jump with [ and ]; renaming and recolouring not built |
| Ratio menu under the player (Original, Custom, 16:9, 4:3, 2.35:1, 2:1, 1.85:1, 9:16, 3:4, 5.8-inch, 1:1) | Done, plus 4:5, 5:4, 3:2, 2:3, 21:9, 32:9, 2.39:1, 2.40:1, recent shapes, and fill or fit (blur/colour). CapCut letterboxes with black by default |
| 5.8-inch size | CapCut 9.9 shows no pixel size for it (Resolution "Adapted"). Measured in its full-screen player at 1920×1080: a 499 × 1080 px canvas, 0.462 wide per 1 tall (±0.002). Waver uses 1125:2436, the 5.8-inch iPhone X screen (0.4618), which matches within that measurement; 9:19.5 (0.4615) would too |
| Crop tool (freeform, ratios, handles, rotate) | Not started; only the frame-shape crop exists |
| Mirror, upside down | Done per part. Reverse, freeze frame and 90° rotation: not started |
| Main track magnet, auto snapping, linkage, preview axis | Not started |
| Voiceover recording | Not started |
| Animation In / Out / Combo / Loop, keyframes and graphs | Not started |
| Effects, filters beyond 8 looks, adjustments workspace | Not started |
| Text on the preview: drag, corner scale, rotate handle, × delete, double-click to type, centre snapping | Done, matching what CapCut 9.9 does (seen on the owner's PC) |
| Text styles, text animation, automatic captions | Fonts, colour and box only; animation and captions not started |
| One-screen branded installer with feature carousel | Not started (the current installer is Inno Setup's wizard) |

## Order of work
1. Transitions (done).
2. The timeline toolbar: split, delete left/right, ripple delete, duplicate, markers, crop, reverse, freeze, mirror,
   flip, rotate, magnet, snapping, with visible undo/redo.
3. Animation: In / Out / Combo / Loop with animated previews, then keyframes and the graph editor.
4. The one-screen installer.
5. Effects and filters, text styles and captions.
