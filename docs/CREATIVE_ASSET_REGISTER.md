# Creative asset register

Every creative asset Waver ships, with how it's built and how it was checked. The machine-readable version is
[creative_assets.json](creative_assets.json). Both are generated from the code by `python docs/make_register.py`, so
the counts below are what the app actually contains.

How to read the statuses: *Implemented* means it exists and runs; *Preview verified* and *Export verified* mean a test
rendered it and checked the result; *Fully tested* also needs a run on a real Windows gaming PC, which hasn't happened
for any creative asset yet.

## Transitions
Each transition is one formula, run by a WebGL 2 shader in the editor preview and by a numpy renderer for export.
`tests/transitions_test.py` renders every transition both ways on the same two pictures, at 15%, 35%, 50%, 65% and 85%
of its progress, with default settings and with every setting changed, and compares the frames. The same test covers the clip animations and the effects. Latest full run (2026-12-04): all 313 settings that existed then matched; items added later that day were each checked on their own as they were added (WAVER_ONLY).

Export speed classes are from timing a 1080p frame on a 2-core test machine: light under 0.3 s, medium 0.3–1 s, heavy over 1 s.
A gaming PC with more cores is several times faster; the frames are rendered on all cores.

<!-- generated: transitions -->
**45 transitions**, each its own algorithm (directions, shapes and modes are settings, not separate entries). **100 clip sounds** (Waver 2, Mallets 10, Bells 6, Keys 4, Strings 4, Pops 5, Tones 5, Motion 4, Camera 3, Percussion 3, Game 4, Drops 8, Bubbles 8, Waves 8, Underwater 7, Sonar 5, Ripples 6, Sea life 4, Tide 4).

| Family | Transition | What it does | Settings | Default length | Export speed class |
|---|---|---|---|---|---|
| Basic | Dissolve | A clean crossfade from one shot to the next. | Duration, easing | 0.6 s | light |
| Basic | Dip to colour | Fades out to a colour, holds, then fades in. | Colour, Hold | 0.8 s | light |
| Basic | Strobe cut | Flickers between the two shots a few times, then lands on the next one. | Flickers, White flash | 0.5 s | light |
| Basic | Blur through | The shot goes out of focus, and the next one comes back into focus. | Blur | 0.7 s | heavy |
| Cinematic | Luminance dissolve | The next shot appears through the bright parts first (or the dark parts). | Order, Softness | 1.0 s | light |
| Cinematic | Dream dissolve | A soft-focus crossfade with a gentle bloom on the highlights. | Softness, Glow, Glow colour | 1.0 s | heavy |
| Cinematic | Light leak | A warm streak of light sweeps across and hides the cut. | Colour, Direction, Strength, Width | 0.9 s | light |
| Cinematic | Film burn | The frame burns through from one side with glowing, ragged edges. | Colour, Direction, Exposure, Texture size, Edge softness | 1.0 s | heavy |
| Motion | Whip pan | A fast camera whip with motion blur between the shots. | Direction, Blur, Travel | 0.35 s | heavy |
| Motion | Slide | Push the shot out, slide the next one over it, or pull it away to reveal. | Style, Direction, Bounce, Shadow | 0.5 s | medium |
| Motion | Crash zoom | Slams into a point of the shot and back out on the next one. | Zoom, Focus (left to right), Focus (top to bottom), Twist, Blur | 0.4 s | heavy |
| Motion | Camera roll | The camera rolls through the cut and lands level on the next shot. | Angle, Direction, Blur | 0.5 s | medium |
| Motion | Impact shake | A hard cut hit with a camera shake that settles. | Strength, Speed, Settle, Flash, Variation | 0.5 s | light |
| Motion | Card | The next shot grows out of a card in the middle, or this shot shrinks away into one. | Way, Rounded corners, Shadow | 0.6 s | light |
| Motion | Zoom through | Rushes into the shot with a zoom blur and out of the next one. | Zoom, Blur, Centre (left to right), Centre (top to bottom) | 0.5 s | heavy |
| Glitch | RGB fracture | The colour channels split apart at the cut while bands of the picture jump. | Split, Angle, Jitter, Variation | 0.4 s | heavy |
| Glitch | Digital tear | The picture tears into bands that slip sideways and flip to the next shot. | Bands, Slip, Flicker, Variation | 0.45 s | medium |
| Glitch | Pixel collapse | The shot breaks into big pixels and rebuilds as the next one. | Pixel size, Shape | 0.6 s | light |
| Glitch | Block corruption | Blocks of the picture corrupt and get replaced by the next shot. | Block size, Scatter, Variation | 0.6 s | heavy |
| Glitch | VHS | Tracking lines, colour bleed and tape noise roll through the cut. | Tracking, Colour bleed, Noise, Variation | 0.6 s | heavy |
| Glitch | TV static | Cuts through a burst of television snow. | Snow, Grain size, Colour, Variation | 0.5 s | light |
| Glitch | Shatter | The shot breaks into shards that fly apart, uncovering the next one. | Shards across, Spread, Impact point (left to right), Impact point (top to bottom), Variation | 0.8 s | heavy |
| Liquid | Waver wave | A rolling wave washes the next shot in, with a cool glow on its crest. | Wave height, Waves, Direction, Edge glow, Ripple, Flow, Glow colour | 0.9 s | medium |
| Liquid | Water ripple | Rings spread from a point and the next shot flows out with them. | Centre (left to right), Centre (top to bottom), Ripple, Rings, Softness | 1.0 s | medium |
| Liquid | Shockwave | A ring of force bursts out from a point and pushes the next shot in. | Centre (left to right), Centre (top to bottom), Ring width, Push, Glow, Glow colour | 0.6 s | medium |
| Liquid | Liquid melt | The shot melts away in drips, revealing the next one underneath. | Drips, Irregularity, Direction, Variation | 1.0 s | medium |
| Liquid | Swirl | The picture twists into a whirlpool and untwists into the next shot. | Twist, Direction, Centre (left to right), Centre (top to bottom), Size | 0.8 s | medium |
| Liquid | Wave | The picture ripples sideways in waves and settles on the next shot. | Height, Waves, Waves move | 0.8 s | medium |
| Shapes | Wipe | A straight edge sweeps across at any angle. | Direction, Feather, Edge line, Edge colour | 0.6 s | light |
| Shapes | Shape reveal | The next shot opens out of a circle, diamond, square, star or heart. | Shape, Way, Centre (left to right), Centre (top to bottom), Feather, Rotation | 0.7 s | light |
| Shapes | Clock wipe | A hand sweeps round like a clock and uncovers the next shot. | Direction, Start angle, Centre (left to right), Centre (top to bottom), Feather | 0.8 s | light |
| Shapes | Shutter | Slats open across the frame, one after another. | Slats, Slats run, Stagger | 0.7 s | light |
| Shapes | Grid mosaic | Tiles flip from one shot to the next in a sweep, from the centre or at random. | Tiles across, Order, Variation | 0.8 s | light |
| Shapes | Doors | The shot parts down the middle like a pair of doors, or the next shot closes in over it. | Seam, Way, Shadow | 0.7 s | medium |
| Shapes | Quarters | The shot breaks into four quarters that fly out to the corners. | Quarters move, Shadow | 0.7 s | medium |
| Shapes | Sliding strips | The shot is cut into strips that slide away in alternate directions. | Strips, Strips run, Stagger | 0.7 s | medium |
| Shapes | Dot screen | The next shot appears through a grid of dots that grow until they join. | Dots across, Order | 0.7 s | light |
| 3D | Cube | The shots sit on two sides of a cube that turns. | Direction, Perspective, Shading, Background | 0.8 s | medium |
| 3D | Card flip | The frame flips over like a card, with the next shot on the back. | Flip, Perspective, Pull back, Background | 0.7 s | medium |
| 3D | Fall back | The shot tips over backwards like a board falling flat, uncovering the next one. | Hinge, Perspective, Shading | 0.7 s | medium |
| 3D | Tile flip | Tiles turn over one after another, each showing the next shot on its back. | Tiles across, Order, Behind the tiles, Variation | 0.9 s | medium |
| 3D | Page turn | The shot peels away from a corner like a page, showing the next one underneath. | Peels from, Shading | 0.8 s | medium |
| Gaming | Anime impact | Speed lines burst from the action with a punch-in and a flash. | Centre (left to right), Centre (top to bottom), Speed lines, Punch-in, Flash, Line colour | 0.45 s | medium |
| Light | Glow flash | The shot blooms into a bright glow and the next one comes out of it. | Brightness, Bloom, Glow colour | 0.6 s | medium |
| Distortion | Kaleidoscope | The shot folds into a turning kaleidoscope and unfolds as the next one. | Slices, Turn | 0.9 s | medium |
<!-- /generated -->

## Editor sound effects
12 built-in sound effects (`app/assets.py`), plus the user's own imports.

## Not built yet
Effects, filters/colour grades beyond the 8 looks, animations (in/out/combo/loop), text styles and text animation,
caption templates, stickers, particles, templates and speed curves. See [CAPCUT_PARITY](CAPCUT_PARITY.md) for the order
they're being built in.
