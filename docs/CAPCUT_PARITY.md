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

Waver's own 48 transitions (each a separate algorithm, all preview- and export-verified) are listed in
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
| Mirror, upside down | Done per video part and per image/sticker. Reverse, freeze frame and 90° rotation: not started |
| Right-click menus and copy/paste attributes | Done: a menu for every timeline object; copy/cut/paste texts, images, effects and sounds; copy attributes (style, animation, transform, speed, effect params, transition) and paste onto others of the same kind; deactivate (turn off) an item. Not yet: compound clips, multicam, group | 
| Main track magnet, auto snapping, linkage, preview axis | Snapping done (magnet toggle, guide line, Alt to skip). Main track magnet, linkage and preview axis not started |
| Export dialog (name, export to, Video: resolution, bit rate, codec, format, frame rate; Audio: format; GIF; size estimate; Export/Cancel) | Done and wider: MP4/MOV/MKV/WebM/GIF, H.264/HEVC/AV1/VP9/ProRes as the FFmpeg build allows, custom height, custom Mbps, size limit, sound mixed/separate/none, audio file MP3/M4A/WAV/FLAC with rate and channels, range (whole, selected parts, from-to), saved presets, pre-flight checks, per-file progress, a finished screen from FFprobe. Not yet: cover editing, caption files, colour space, copyright check (CapCut-only) |
| Voiceover recording | Not started |
| Transition and animation indicators on the timeline | Done: a transition shows as a draggable band with its length at the cut; a part shows IN/OUT/LOOP tags, In and Out draggable to change length. The transition inspector also has "Use on every cut" |
| Animation In / Out / Combo / Loop | Done: video parts 31 In, 31 Out, 10 Combo; texts 31 In, 31 Out, 15 Loop; images In/Out/Loop |
| Keyframes (diamonds, step between them, eased motion) | Done for texts and images (position, size, rotation, opacity) and for every effect's parameters. Not yet: keyframes on video parts and on the colour/look sliders (audio track volume is keyframeable), and the speed-curve (graph) editor |
| Filters and the Adjust sliders | 60 looks with strength, and Temperature, Tint, Saturation, Exposure, Contrast, Highlights, Shadows, Whites, Blacks, Fade, exported exactly as previewed. Not yet: HSL, curves, colour wheels, LUT import, Sharpen, Clarity, Particles, Vignette |
| Effect masks (Basic/Mask) | Done: an effect can be masked to a linear, mirror, circle or rectangle region (position, size, aspect, feather, angle, invert), matching in preview and export. Not yet: keyframed mask motion, drawing the mask handles on the video |
| Effects (effect track over a time range) | Done: 84 effects. The common kinds (glitch, VHS/retro, shake, zoom pulse, blur, strobe/flash, B&W flash, film grain, light leak, mirror, split screen, colour split, pixelate, vignette, negative, neon edges, fisheye, heat haze, sparkle) and the split-screen families from CapCut's Split category (grids of copies with per-tile looks, tiles filling in, tile flashes, flipping tiles, reels, bands, colour columns, split looks, quarters apart, wedges, rings of copies, light grids, rays, shards, card turns, kaleidoscope) and the Comics families (halftone, colour maps, sketch, speed lines, comic borders, pop art, sunburst, colour echo) and Texture families (scanlines, LED and pixel grids, paper/chalk/frost/canvas, noise) and Screen families (viewfinder, tracking boxes, phone screens, scan line, hologram, resolution steps), particles (snow, glitter, flakes, dust, confetti, petals, hearts, bubbles, bokeh, fireflies), shape frames, photo prints, the Classic fades, bars, colour fades and blurs, irises and curtains, Party lights, and Distortion spins, warps, double vision and prism streaks, Light flares, glows and lasers, and Retro old film and rain. Not yet: body effects and anything else that finds the person (no segmentation), multi-photo montages (Wild Pics), and the image-asset stickers, doodles and themed frames |
| Text on the preview: drag, corner scale, rotate handle, × delete, double-click to type, centre snapping | Done, matching what CapCut 9.9 does (seen on the owner's PC) |
| Captions (SRT export, VTT export) | Done: a Captions tab to add/edit subtitle lines, burned into the video and saved as .srt/.vtt with times mapped through the edit. Not yet: automatic captions (speech-to-text), VTT import, multiple subtitle tracks |
| Saved effect and text presets | Done: save an effect (settings + keyframes) or a text's style as a named preset and apply it from the panel. CapCut's shared/cloud preset libraries aren't copied |
| Bubbles, tracking (letter spacing), line spacing | Done: a bubble shape behind the text (colour, opacity, roundness, padding), letter spacing and line spacing, all matching in preview and export. Not yet: curved text, text-to-speech, text templates |
| Text styles, text animation, automatic captions | Styles done: 16 presets plus outline colour and width, a second outline, shadow, glow and gradient fill, exported as previewed. Animations done. Text templates (designed multi-part titles) and automatic captions not started |
| Stickers | Waver's own pack of 22 (arrows, circle, burst, bubbles, marks, heart, sparkles, crown, crosshair, bolt, tick, cross, underline, gaming words), plus any image or GIF the user imports. CapCut's thousands of licensed and themed stickers aren't copied |
| One-screen branded installer with feature carousel | Not started (the current installer is Inno Setup's wizard) |

## Order of work
1. Transitions (done).
2. The timeline toolbar: split, delete left/right, ripple delete, duplicate (done for texts, images, effects and sounds), markers, snapping toggle (done), crop, reverse, freeze, mirror,
   flip, rotate, magnet, snapping, with visible undo/redo.
3. Animation: In / Out / Combo / Loop with animated previews (done), keyframes for texts and images (done), then video parts and the graph editor.
4. The one-screen installer.
5. Effects and filters, text styles and captions.

## How CapCut's transition kinds map to Waver (from the full panel walk-through, 2026-12-04)
The full list of CapCut 9.9's transitions, by category, is in [CAPCUT_CATALOGUE_REGISTER](CAPCUT_CATALOGUE_REGISTER.md). Most are variations of a few kinds; Waver builds the kinds, with settings, under its own names.
| CapCut kind (examples) | Waver |
|---|---|
| Mix, Dissolve, Soft Cross Fade, Superimpose | Dissolve |
| Black Fade, White Flash, Dip | Dip to colour |
| Strobe, Flash cuts | Strobe cut (new) |
| Left/Right/Up/Down, Slide, push and cover slides | Slide (push, cover, reveal) and Whip pan |
| Wipe Left/Right/Up/Down, angled wipes, light-bar wipes | Wipe (angle, feather, glowing edge) |
| Circle, Circle 2, Star, Heart, Christmas Tree, iris shapes | Shape reveal (circle, diamond, square, star, heart); tree shape not yet |
| Clock wipe, 180 Wipe, Radar Wipe | Clock wipe |
| Open Vertically/Horizontally, Open, Center Split, Curtain Split | Doors (new) |
| Split II/III/IV, Slice Shift, Strip Shrink, bars | Sliding strips, Quarters (new), Shutter |
| Center Enlarge, Pull In, Polaroid/photo cards | Card (new) |
| Backward Fall, Page Over | Fall back (new) |
| 3D Flip, Flip, Flip II, Cube Face, Spin Cube | Card flip, Cube |
| Grids Flipping, Tiles Float, Grid Tiles, Window Tiles | Tile flip (new), Grid mosaic |
| Spin Clockwise/Counterclockwise, Turn Zoom | Camera roll, Crash zoom |
| Twirl, Swirl, Vortex, Spiral distortions | Swirl (new) |
| Wave Distortion, Ripple, Liquid | Wave (new), Water ripple, Shockwave, Liquid melt |
| VHS Glitch/Tracks, Static Swap, Scanlined | VHS (new), TV static (new) |
| RGB/CMYK splits, Digital Tears, Pixel Loading, Block glitches | RGB fracture, Digital tear, Pixel collapse, Block corruption |
| Light Pulse, Glow, Bright Flash, Flash Bloom | Glow flash (new), Light leak, Film burn |
| Halftone, Dotted, Polka transitions | Dot screen (new) |
| Blur, Motion Blur, Zoom Blur | Dream dissolve, Whip pan, Crash zoom |
Not yet covered: brush/ink/smoke/paper-tear masks, particle and confetti overlays, character packs (licensed, not recreated), and 3D object transitions (shattering, multi-panel 3D scenes).

