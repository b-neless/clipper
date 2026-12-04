# CapCut inspection notes (seen on the owner's PC)
CapCut for Windows 9.9.0.4252, owner's PC (Windows 11, two monitors), free account (Pro items marked with a diamond, not opened).
Inspected 2026-12-04 from 01:20 UK time, in a scratch project "1204 (1)" with two free library clips (Scenery: "Sea wave on the sand of the Philippine beach on a sunny day" 7 s, "Purple flowers" 4.9 s).

## Timeline toolbar (left group, hover tooltips)
+ (add track?) | Select/split tool dropdown ("Select or split" from owner's screenshot) | Undo | Redo |
Split (Ctrl+B) | Delete left (Q) | Delete right (W) | Delete (Backspace) | Add marker (M) | Crop |
then icons without hover tooltips in this build (identified via the clip context menu instead).

## Clip context menu (right-click on a video clip)
EditPilot | Copy (Ctrl+C) | Cut (Ctrl+X) | Copy attributes (Ctrl+Shift+C) | Paste attributes | Delete (Backspace) |
Edit > Freeze, Reverse, Mirror, Rotate, Crop |
Generate video using selected media (New) | AI edit (Pro) | AI extend (Pro) | Split scenes (Free) | Transcript (Free) |
Generate audio | Separate audio (Pro) > Vocals, Instruments, Drums, Guitar, Bass | Extract audio (Ctrl+Shift+S; limited free uses) |
Sync video and audio | Create compound clip (subproject) (Alt+G) | Create multi-camera clip | Save preset | Group | Ungroup |
Export selected clips | Deactivate clip (V) | Trim clip | Replace clip | Restore LUT > | Link to media | Open file location |
Edit effects | Show variable speed animation | Range > Select by clip (Shift+X), Deselect | Render > Whole timeline, In, Out, Delete rendering cache

## Right panel for a selected video clip
Tabs: Video | Audio | Speed | Animation | Adjust | AI stylize
Video > Basic | Remove BG | Mask | Retouch
Basic: Transform (Scale with slider + %, Uniform scale toggle, Position X/Y, Rotate degrees + dial, align buttons: left, centre, right, top, middle, bottom, two more greyed),
       each with reset and a keyframe diamond; Blend (checkbox, expandable); Stabilize (Pro); Enhance quality (Pro, "3 uses left for today").
Player: Full / fit-zoom / Ratio buttons under the preview; timecode 00:00:00:00 format (frames).
Project details (empty project): Aspect ratio Original, Resolution Adapted, Frame rate 30.00 fps, Imported media "Stay in original location", Arrange layers on, Proxy off.

## Ratio menu (under the player)
Original, Custom, 16:9, 4:3, 2.35:1, 2:1, 1.85:1, 9:16, 3:4, 5.8-inch, 1:1 (each with a small rectangle icon, tick on the current one).
- Picking a ratio letterboxes the existing clip with black (fit, black background); it doesn't crop.
- "Custom" opens Project settings with Aspect ratio and Resolution "Custom" and W×H fields (1920 × 1080 by default).
- 5.8-inch: Project settings shows Resolution "Adapted" (no pixel size anywhere in the UI, and Export only offers 480P/720P/1080P/2K/4K).
  Measured in the full-screen player at 1920×1080: the canvas is 499 × 1080 px, a 0.462 width:height frame (±0.002).
  That matches 1125:2436 (the 5.8-inch iPhone X screen, 0.4618) and 9:19.5 (0.4615); the measurement can't tell them apart.
- Project settings dialog: Details / Performance tabs; Name; Save to; Imported media (Copy media to project / Stay in original location);
  Color space (Rec. 709 SDR); Arrange layers (cannot be turned off after on); Timeline settings: Apply to, Aspect ratio, Resolution (Adapted / Custom), Frame rate.
- Export dialog: Edit cover, Name, Export to, Video (Remove watermark Pro, Resolution 480P/720P/1080P/2K/4K, Bit rate Recommended, Codec H.264,
  Format mp4, Frame rate 30fps, Optical flow Pro, Color space); footer shows duration and estimated size.

## Text: adding and direct manipulation in the player
- Text panel left list: Add text, AI packaging, Yours, Text effects, Text template, Auto captions, Local captions, Generate AI font.
  "Default text" tile with a + on hover adds a 3-second text clip at the playhead on a new text track above the video.
- Selected text in the player: a thin white box with round handles at three corners; the top-left corner is an × (delete);
  a circular-arrows rotate handle sits below the box's centre.
- Drag the body: moves it; a cyan guide line appears and the position snaps when its centre lines up with the frame's centre (seen for the horizontal centre).
- Drag a corner: uniform scale about the centre (Transform Scale went 100% → 128%; font size stayed 15).
- Drag the rotate handle: free rotation with a live angle badge above the box ("-70.22°"); the value lands in Plane rotation.
- Double-click the text in the player: inline editing with all the text selected; typing replaces it; the timeline clip label follows the text.
- Click on the video in the player: selects the video clip, with the same corner box (video can be moved/scaled/rotated in the player too).
- Inspector for text: tabs Text | Animation | Tracking | Text to speech | AI avatars (Pro). Text > Basic | Bubble | Effects.
  Basic: text field with AI writer; Font (System); Font size slider + number (15); Pattern Bold/Underline/Italic; Case TT/tt/Tt;
  Color (+ keyframe); Character and Line spacing; Alignment (left/centre/right + 3 vertical options); Preset style row of "Aa" swatches;
  Transform: Scale (+ Uniform scale), Position X/Y (pixels from the centre: X 147, Y 0 after a short drag right), Plane rotation (+ dial), align-to-frame buttons; Save as preset.

## Transitions panel
Left list: Favorites; Transitions > Trending, Classic, NEW, Hits, B.Duck, Overlay, Light, Movement, 3D, Blur, Basic, Mask, Slide, Glitch, Distortion (15 categories).
One continuous scrolling grid; the same transition often appears in several categories. Purple diamond = Pro; download arrow = not downloaded yet.
Thumbnails are a looping sample (windmill, car, flowers, people).
Names seen (Trending): Shoot …rtions, Ghost Imprint, Spark Sweep, Black Fade, Pull Down, Tetris Build, Chroma Ripple, Lines Dissolve, Pop Art Spiral,
Circle To Frame, Glitch Bar Cut, Jagged Spin, Tiles Float, Swirl Shift, Whirl Swipe.
Names seen (Basic and following): Switch Spin, Color Balls, Curtain Split, Fade Scan, Card Swap, Photo Stack, Panel Slides, Crook…lones, Plank Wave,
Cylinder Bars, Strip…e Swap, Cookie Expand, Widen Rift, Hexa Pull, Vertical Fold, Photo Snap, Frame …ration, Radar Wipe, Accordion Fold, Vignette Pump,
Wave …Sweep, Paint …ape Up, Shutter Wave, Square Flip, Bungee Snap, 3x3 Block, Slash Mismatch, 3x Panel Wipe, Wave Panel, Grid Reveal, Sleigh Slide,
Vertical Wipe, Photo Push 2, Color Bar Wipe, Drag Down, Blinds Reveal, Center Split, Red Negative, Gold F…Expand, Vertical Sweep, Rip Up, Origami Crease,
Shadow Slide, Jittery Push, Angled Wipe, Frame Flip, 3D Slide, Strip Shrink, Blue Step Wipe, Cyber Shift, Neon … Wipe, Tile Roll, Spin Cube, Diagonal Slice,
Spikes UP, Halogen Flash, Y2K Mode, Band Wipe, Glow Sticks, Hexagon Split, Flow Rotate, Textured Strip, Smooth Cut, Snowb… Wipe, Divided Frames,
Erosive Shrink, Panel Lines, Clock Wipe, Sandwich Cut, Flaming Block, Vertical Flip 1, Print Spin, Wispy Fade, Electric Sweep, Switch Over, Drag Swipe,
Matrix Shuffle, Laser Split, Light O…nsition, Shrinking Box, Mosaic…ssolve, Battle VS, Step Warp, Sliding Bamboo, Bitrate Slide, Cross…Sweep, Multi Strips,
Raster Sweep, Neon Volume, Venetian Depth, Slash Wipe, Turn Zoom, Cutout Cover, Pinwheel Burst, Color … Sweep, Circle Collapse, Pop Grid Wipe,
Sectio… Sweep, Fade Shift, Side Peel, Tunnel Shut, Triangle Wipe, Random Wipe, Slice Shake, Polaroid Drop, Slide Apart, Band Shift, Blue Bar Wipe,
Year …tdown, Cube Roll, Arrow Chase, Film Bar Slide, Vintag… Flash, 3x Spin, Polygon Glide, Green Fill, Line Shift, Cloud Fade, Comic Sweep,
Matrix Bounce, Nine Grid Shift, Light Ripple, Swirl Rush, Zoom-out Bar, Panel Cascade, Displaced Slide, Stretch Cut, Square Panic, Scanli…Double,
Folding…r Flash, Compress Slide, Quarter Clone, Grating Strip, Lava Rise, Neon Panels, Rapid Strips, Quaky…omout, Galaxy Space.
Classic category (mostly free): Split III, Slight Jitter, Split IV, Black Fade, Mix, Split II, Open, Center Enlarge, Strobe, Overlap Fade, Heart, 180 Wipe,
Left, Star, Screen Swap, Backward Fall, Cube Face, Right, White Flash, 3D Flip, Christmas Tree, Up, Superimpose, Spin Clockwise, Left (second), Spin C…ckwise,
Down, Right (second), Blur, Split, Up (second), Flip, Wipe Left, Circle, Down (second), Flip II, Slide, Tilt Switch, Wipe Right, Open Vertically, Wipe Down,
Open H…ntally, Circle 2, Clock wipe, Squeeze, Wipe Up.

### Applying a transition (tested with Mix)
- Hover a tile: star (favourite) and download/+ buttons. Clicking + puts it on the cut next to the selected clip.
- With stock clips that have no extra footage past the cut, CapCut asks "Create duplicate frames for transition — Clips are too short for a transition.
  Create duplicate frames to add transition and maintain the original length of clips." with "Don't remind me again before exiting editing" and OK.
  So CapCut holds the edge frame instead of shortening the transition.
- On the timeline the transition is a translucent box over the cut with a bow-tie icon.
- Inspector: Transition > Transition parameters (reset): Name, Duration slider + stepper (default 0.5 s; 0.1 s minimum; 2.4 s maximum on these clips), Apply to all.

## Animation (video clip inspector tab)
In | Out | Combo, a search box, category chips. In/Out chips: Trending, Basic, Light, Glitch, Mask, 3D, … Combo chips: Trending, Basic, 3D, Cam Motion.
Clicking a tile applies it, jumps the playhead to the clip start and plays it; Duration slider + number at the bottom (0.5 s default for Fade In).
The timeline clip shows a shaded band for the animation's length.
In (Trending): Skew Shake, Halftone Emo, Graffiti Party, Fade In, Retro…e-in 2, Assemble, Torch Reveal, Vertic…hutter, Zoom 1, Neon Love, Fan Blades,
Perspe…e Tilt, Shove & Slam, Slide Left, Parti…eaves, Rotar…ander, Tesseract, Dark Tremors, Mini Zoom.
In (Basic): Blur Whip, Openi… Door, Vinta…ade-I, Fade In, Blur In, 3-Panel In, Warped Slide, Frequ… Jump, Zoom Out, Zoom 1, Violet Swirl, Echo Slide-I,
Circle Opener, Spiral Stack, Split Reveal, Mist Fade-In, Grid Unfolds, Uncutting In, Appearing, Squa…loom, Light…pe Up, Circl… Slow, BW Sheen, Pink…Grow,
Swing…Photo, Hexa Array, Smear Slide, Unfold Fade-I, Tile Build In, Grid…orner, Slide In, 3D Su…Slam, Flicker In, Print Drop, Pinw…pand, Foreg…Swap,
Zoom…ap-In, Black Out, Scale Up-In, Icicle Slide, Zoom Clarity, Skele…ortex, Pixel Grit-I, Mutant Warp, Up Do…Bars, Tri Panels, Phant…Pump, Pale Flash-I,
Zoom Back, Photo Drop, Comp…cus, Beam Tap-In, Vertical Blur, Roun…pand, Panel…en 4x, Drift In Left 2, BW Clone 4x, Clear Slide, Noise Outro, Drawing Up,
Fade Sweep, Warm…hage, Hour…Warp, Quick Open.
Out (Trending): Bright…sition, Blur Out, Dazzling Out, Fade Out, Happ…ding, Triple…ar-out, Graph Paper, Disco…e-out, Blurr…de-in, Reel …arded, Paddling,
Heart…z Out, Shutd…ption, Glitc…bling, Space Warp, 3D Page Turn, Criss…Shake, Snowf…Vell, Love Letter.
Combo (Trending): Roll In&Out 2, Wave…ption, Dynam…ke II, Zoom 1, Pendulum 2, Zoom Spin, Pirate ship 3, Bouncy Rush, Distort Right, Pendulum 1,
Roller…ster 2, 3D card 3, Distort Left, Stretc…stort, 3D card 2, Wave …ation, Pan Right, Train 4, Slide…wave.

## Effects panel
Video effects categories: Trending, New Year, Classic, Magic cutout, NEW, Hits, B.Duck, Intro & Outro, Wild Pics, Party, Motion, 3D, … Edits, Retro, Glitch,
Distortion, Decor, Pet, Screen, Sparkle, Texture, Comics, Split, Graffiti, Celebrate; then Body effects.
Trending: Inversi…ectacle, Halo Swirl, Oval Burn, Magenta Bleed, Pink Dots, Paper Weave, Old Film Rush, Midnight Clock, Floating Hearts, Bubble Sparkle,
Neon …Sweep, Rave Strobe, Night Fire Moth, Analog Grain, Light Scan, Carbon Signal, Grimy Noise, Santa Doodles, CMYK Rings, Wave Overlay, Heart Bloom,
Bubbly Love, Interior Move, Prism … Panel.
Distortion: Inverted Teeth, Wave F… Blend, Gravity Reverse, White Noise, Oval Blur Split, Liquid…ectrum, Angle Party, Chroma Rings, Triangle Burst,
Chrom…Bulge, Urban Ghost, Shine Spin, Heart…ckwave, Light Distort, Neon Pulse, Rainbo…Tunnel, Delusion, Lens U…arping, Gradu…omout, Lava L…p Glow,
Radial Twist, Dark Ray Fade, Petal Vortex, Cross Pinch.
Applying (tested with White Noise): + on the tile adds a 3-second purple effect clip on its own effect track at the playhead, above text.
Inspector: Special effects > Basic | Mask. Details: Name, then the effect's own sliders, each 0–100 with a keyframe diamond (White Noise: Speed 33, Atmosphere 50).

## Filters panel
Categories: Favorites, Filters > Featured, Christmas, NEW, Hits, Life, Landscape, Portrait, Mono, Movies, Retro, Tools, Alternative, Night, …
Featured: Tokyo Sunset, Tropical Skies, Neon Purple, Sun Warmth, Monet Brown, Autumn…enery, Vintage Snap, Vivid Flash, Golden Sunset, Scratched Rose,
Soft Vintage, Glory Days, Olive Vintage, Dark Window, Blue Portrait, Blue Sky, Muted Sunset, Clean Glow, Yello… Code, Warm Sun Leak, Bronze Film,
Red Chamber, Honey Milk, Aqua Film. There's a filter-sort button by the search box.

## Adjustment panel
Add adjustment (Custom adjustment tile, adds an adjustment layer), Yours, LUT.
Clip inspector > Adjust: Basic | HSL | Curves | Color wheel | Mask. Basic: Auto adjust (Pro), Color match (Pro), Color correction (Pro), LUT (Name, Intensity 0–100,
Protect skin tone), Adjust: Color (Temp, Tint, Saturation with coloured slider tracks), Lightness (Exposure, Contrast, Highlight, Shadow, Whites, Blacks,
Brilliance), Effects (Sharpen, Clarity, Particles, Fade, Vignette). Every slider has a number stepper and a keyframe diamond. Save as preset, Apply to all.

## Speed, Remove BG, Mask
Speed: Standard | Curve (limited free uses) | Velocity effects. Standard: Speed slider with ticks (1.00x), Duration old → new (7.1 s → 7.1 s),
Change audio pitch toggle, Smooth slow-mo (Pro; only slowed videos).
Video > Remove BG: Auto removal (Pro), Custom removal, Chroma key (reset + keyframe).
Video > Mask: Add mask button and nine shapes (split line, mirror band, circle, rectangle, heart/star-like shapes, text, brush, pen).

## Keyframes
A diamond beside each property (and one on the Transform header for all of them). Adding one shows a tip:
"Right-click the keyframe to create variable speed animations". Keyframes show as diamonds on the clip in the timeline; arrows step between them.

## Risk noted
Typing numbers into an inspector field that hasn't taken focus sends the keys to the timeline as shortcuts (a clip was cut at the playhead and
"Couldn't delete right at this position" appeared). Undo restored it.

## Right-hand timeline buttons (no hover tooltips in this build)
Microphone (voiceover), three cyan toggles (the owner's brief calls these main track magnet, auto snapping and linkage; the third has a dropdown),
a preview-axis button with a dropdown, a fit-timeline button, zoom out, zoom slider, zoom in.
