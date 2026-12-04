"""Video effects: looks and motion laid over a stretch of the edit (CapCut's effect track).

Written in the transition formula language with one picture (A). r runs 0..1 across the effect's stretch and the
hidden "len" parameter is that stretch's length in seconds, so effects can beat at a steady rate. The editor draws
them with WebGL and the export renders the same formulas with numpy on the edit's frames.
"""

from . import transitions as T
from .transitions import (A, PI, R, EN, Cond, CAvg, CMix, CScale, Channels, Light, Screen, Solid, Luma, WHITE, aspect, atan2,
                          bell, cell, clamp, cos, deg, exp, fabs, floor, fmax, fmin, fract, gt, hash2, hypot, lt, mirror, mod,
                          noise1, noise2, p, pw, r, sin, smooth, sq, sqrt, u, v)

EFFECTS = []
LEN = R("len", "Length (set by the editor)", 0.1, 600, 3, simple=False)


def effect(id_, name, family, desc, tags, params=(), flashing=False):
    def deco(fn):
        flat = []
        for x in list(params) + [LEN]:
            flat.extend(x if isinstance(x, list) else [x])
        item = {"id": "fx_" + id_, "name": name, "kind": "effect", "family": family, "description": desc, "purpose": desc,
                "tags": tags, "duration": {"default": 3.0, "min": 0.2, "max": 600.0}, "params": flat, "eased": False,
                "perf": "medium", "flashing": flashing, "builtin": None, "version": 1, "licence": "Original (Waver)",
                "media": ["video"], "algorithm": (fn.__doc__ or "").strip(), "build": fn}
        EFFECTS.append(item)
        T.BY_ID[item["id"]] = item
        return fn
    return deco


def secs():
    return r * p("len")


@effect("glitch", "Glitch", "Glitch", "Torn rows and colour splits that flicker on and off.", ["glitch", "rgb", "digital"],
        [R("amount", "Strength", 0, 1, 0.6), R("rate", "Bursts per second", 0.5, 12, 3, step=0.5), T.SEED], flashing=True)
def _glitch(_t):
    """Random bursts (a new pattern 24 times a second): row offsets and a red/blue split."""
    fr = floor(secs() * 24.0)
    on = gt(hash2(floor(secs() * p("rate")) + p("seed"), 3.0), 0.45)
    k = p("amount") * on
    row = cell(v * 22.0)
    jit = (hash2(row + p("seed"), fr) - 0.5) * 0.12 * k * gt(hash2(row + 9.0, fr), 0.55)
    off = 0.02 * k * (0.5 + hash2(fr, 1.0))
    return Channels(A(u + jit + off, v), A(u + jit, v), A(u + jit - off, v))


@effect("vhs", "VHS", "Retro", "Old tape: tracking wobble, colour bleed, scanlines and noise.", ["vhs", "tape", "retro", "90s"],
        [R("amount", "Strength", 0, 1, 0.6), T.SEED])
def _vhs(_t):
    """Row wobble from 1D noise, a red/blue bleed, every other line darker, a slow bright tracking band and grain."""
    k = p("amount")
    fr = floor(secs() * 30.0)
    wob = (noise1(v * 30.0 + secs() * 4.0 + p("seed")) - 0.5) * 0.012 * k
    band_y = mod(secs() * 0.23 + p("seed") * 0.1, 1.2) - 0.1
    band = exp(-sq((v - band_y) / 0.02))
    ox = 0.006 * k + band * 0.02 * k
    c = Channels(A(u + wob + ox, v), A(u + wob, v), A(u + wob - ox, v))
    lines = 1.0 - 0.15 * k * gt(mod(v * 270.0, 2.0), 1.0)
    grain = (hash2(floor(u * 471.3) + fr * 7.0, floor(v * 263.7)) - 0.5) * 0.18 * k
    return Light(CScale(c, lines), WHITE, grain + band * 0.15 * k)


@effect("shake", "Camera shake", "Motion", "A constant handheld shake.", ["shake", "handheld", "earthquake"],
        [R("amount", "Strength", 0.002, 0.05, 0.012, step=0.001), R("speed", "Speed", 1, 30, 9, step=0.5), T.SEED])
def _shake(_t):
    """Smooth noise offsets, zoomed in to hide the edges."""
    k, t_ = p("amount"), secs() * p("speed") + p("seed") * 11.0
    z = 1.0 + k * 3.0
    return A((u - 0.5) / z + 0.5 + (noise1(t_) - 0.5) * 2.0 * k, (v - 0.5) / z + 0.5 + (noise1(t_ + 41.0) - 0.5) * 2.0 * k)


@effect("pulse", "Zoom pulse", "Motion", "Punches in on a steady beat.", ["zoom", "beat", "pulse", "bounce"],
        [R("amount", "Zoom", 0.02, 0.4, 0.1, step=0.01), R("bpm", "Beats per minute", 30, 240, 120, step=1)])
def _pulse(_t):
    """Scale 1 + amount on each beat, falling off quickly."""
    ph = fract(secs() * p("bpm") / 60.0)
    z = 1.0 + p("amount") * exp(-ph * 6.0)
    return A((u - 0.5) / z + 0.5, (v - 0.5) / z + 0.5)


@effect("blur", "Blur", "Soft", "Soft focus over the whole frame.", ["blur", "soft", "dream", "focus"],
        [R("amount", "Blur", 0.002, 0.04, 0.012, step=0.001)])
def _blur(_t):
    """A 9-tap box of offsets."""
    k = p("amount")
    return CAvg([A(u + i * k, v + j * k * aspect) for i in (-1.0, 0.0, 1.0) for j in (-1.0, 0.0, 1.0)])


@effect("strobe", "Strobe", "Flash", "White flashes on a beat.", ["strobe", "flash", "beat", "club"],
        [R("bpm", "Flashes per minute", 30, 480, 240, step=1), R("amount", "Brightness", 0.1, 1, 0.7)], flashing=True)
def _strobe(_t):
    """A white flash at each beat that fades in a fraction of the beat."""
    ph = fract(secs() * p("bpm") / 60.0)
    return Light(A(), WHITE, p("amount") * exp(-ph * 10.0))


@effect("bwflash", "Black and white flash", "Flash", "Snaps between black-and-white and colour on a beat.", ["black and white", "flash", "beat"],
        [R("bpm", "Switches per minute", 30, 480, 120, step=1)], flashing=True)
def _bwflash(_t):
    """Every other beat the picture is shown as grey (its luma)."""
    on = lt(mod(floor(secs() * p("bpm") / 60.0), 2.0), 0.5)
    g = Luma(A())
    return Cond(on, CScale(Solid(WHITE), g), A())


@effect("grain", "Film grain", "Retro", "Film grain, a gentle flicker and dark corners.", ["film", "grain", "vintage", "flicker"],
        [R("amount", "Grain", 0, 1, 0.5), R("vignette", "Dark corners", 0, 1, 0.5)])
def _grain(_t):
    """Per-frame random grain, a small brightness flicker and a radial darkening."""
    fr = floor(secs() * 24.0)
    g = (hash2(floor(u * 613.7) + fr * 13.0, floor(v * 347.3) + fr * 7.0) - 0.5) * 0.22 * p("amount")  # off the pixel grid
    flick = 1.0 + (hash2(fr, 5.0) - 0.5) * 0.06 * p("amount")
    d = hypot((u - 0.5) * aspect, v - 0.5) / hypot(0.5 * aspect, 0.5)
    vig = 1.0 - p("vignette") * 0.75 * smooth(0.35, 1.0, d)
    return Light(CScale(A(), flick * vig), WHITE, g)


@effect("leak", "Light leak", "Light", "A warm glow drifts across the frame.", ["light leak", "glow", "warm", "film"],
        [R("amount", "Strength", 0, 1, 0.6), T.COL("color", "Colour", "#ff8a3d", simple=True)])
def _leak(_t):
    """A soft blob moving on a slow loop, screen-blended."""
    x0 = 0.5 + 0.55 * sin(secs() * 0.45)
    y0 = 0.4 + 0.3 * cos(secs() * 0.31)
    d = hypot((u - x0) * aspect, v - y0)
    return Screen(A(), T.pcol("color"), p("amount") * exp(-sq(d / 0.55)))


@effect("mirror", "Mirror", "Split", "Mirrors one half of the frame onto the other, or all four quarters.", ["mirror", "kaleidoscope", "symmetry"],
        [EN("mode", "Mirror", [("lr", "Left onto right"), ("tb", "Top onto bottom"), ("quad", "Four ways")])])
def _mirror(_t):
    """Coordinates folded about the middle."""
    fu, fv = 0.5 - fabs(u - 0.5), 0.5 - fabs(v - 0.5)
    return T.Switch("mode", [A(fu, v), A(u, fv), A(fu, fv)])


@effect("clones", "Split screen", "Split", "The picture repeated in a grid.", ["split screen", "clones", "grid", "multi"],
        [R("count", "Copies across", 2, 4, 2, step=1)])
def _clones(_t):
    """Each grid cell shows the whole picture."""
    n = p("count")
    return A(fract(u * n), fract(v * n))


@effect("rgb", "Colour split", "Glitch", "Red and blue slide apart from the middle, like a cheap lens.", ["chromatic aberration", "rgb", "split"],
        [R("amount", "Split", 0.001, 0.03, 0.008, step=0.001)])
def _rgb(_t):
    """Red scaled out and blue scaled in about the centre."""
    k = p("amount")
    return Channels(A((u - 0.5) * (1.0 - k) + 0.5, (v - 0.5) * (1.0 - k) + 0.5), A(), A((u - 0.5) * (1.0 + k) + 0.5, (v - 0.5) * (1.0 + k) + 0.5))


@effect("pixel", "Pixelate", "Glitch", "Big square pixels.", ["pixel", "mosaic", "8-bit", "censor"], [R("size", "Block size", 0.005, 0.1, 0.025, step=0.001)])
def _pixel(_t):
    """Sampling snapped to a grid."""
    s = p("size")
    return A(clamp((floor(u * aspect / s) + 0.5) * s / aspect, 0.0, 1.0), clamp((floor(v / s) + 0.5) * s, 0.0, 1.0))


@effect("vignette", "Vignette", "Light", "Darkens the corners to pull the eye in.", ["vignette", "dark corners", "focus"],
        [R("amount", "Strength", 0, 1, 0.6), R("size", "Size", 0.2, 1, 0.55)])
def _vignette(_t):
    """A smooth radial darkening."""
    d = hypot((u - 0.5) * aspect, v - 0.5) / hypot(0.5 * aspect, 0.5)
    return CScale(A(), 1.0 - p("amount") * smooth(p("size") * 0.6, 1.05, d))


@effect("invert", "Negative", "Flash", "Inverts the colours, steadily or flickering.", ["invert", "negative", "x-ray"],
        [EN("mode", "How", [("steady", "Steady"), ("flicker", "Flicker")])], flashing=True)
def _invert(_t):
    """1 - colour, either all the time or on random frames."""
    on = T.Switch("mode", [1.0, gt(hash2(floor(secs() * 12.0), 9.0), 0.5)])
    c = A()
    neg = Light(CScale(c, -1.0), WHITE, 1.0)
    return Cond(on, neg, c)


@effect("edges", "Neon edges", "Light", "Glowing outlines over a darkened picture.", ["neon", "edges", "outline", "glow"],
        [T.COL("color", "Colour", "#38e1ff", simple=True), R("dim", "Darken", 0, 1, 0.7)])
def _edges(_t):
    """Luma differences to neighbouring pixels (a cheap Sobel) light up in the colour."""
    e = 0.0015
    lx = Luma(A(u + e, v)) - Luma(A(u - e, v))
    ly = Luma(A(u, v + e * aspect)) - Luma(A(u, v - e * aspect))
    g = clamp(hypot(lx, ly) * 6.0, 0.0, 1.0)
    return Light(CScale(A(), 1.0 - p("dim") * 0.85), T.pcol("color"), g)


@effect("fisheye", "Fisheye", "Lens", "A round, bulging lens.", ["fisheye", "bulge", "lens", "skate"], [R("amount", "Bulge", 0.05, 1, 0.45)])
def _fisheye(_t):
    """Radius remapped by 1 / (1 + k r^2), zoomed so the corners stay filled."""
    x, y = (u - 0.5) * aspect, v - 0.5
    rr = x * x + y * y
    k = p("amount")
    f = 1.0 / (1.0 + k * rr * 1.6) * (1.0 + k * 0.4)
    return A(mirror(x * f / aspect + 0.5), mirror(y * f + 0.5))


@effect("heat", "Heat haze", "Lens", "Shimmering air, like heat off a road.", ["heat", "haze", "shimmer", "warp"],
        [R("amount", "Strength", 0.001, 0.02, 0.006, step=0.001)])
def _heat(_t):
    """Small displacements from moving 2D noise."""
    k = p("amount")
    n1 = noise2(u * 14.0, v * 10.0 - secs() * 1.5) - 0.5
    n2 = noise2(u * 14.0 + 7.0, v * 10.0 - secs() * 1.7) - 0.5
    return A(u + n1 * k, v + n2 * k)


@effect("sparkle", "Sparkle", "Light", "Little stars twinkle over the picture.", ["sparkle", "glitter", "stars", "twinkle"],
        [R("amount", "Sparkles", 0, 1, 0.5), T.COL("color", "Colour", "#fff6c8", simple=False)])
def _sparkle(_t):
    """A grid of possible stars; each twinkles at its own phase with a cross-shaped glow."""
    n = 24.0
    i, j = cell(u * n), cell(v * n / aspect)
    fu, fv = fract(u * n) - 0.5, fract(v * n / aspect) - 0.5
    keep = gt(hash2(i, j), 1.0 - p("amount") * 0.35)
    tw = pw(fmax(sin(secs() * 3.0 + hash2(j, i) * 6.283), 0.0), 3.0)
    star = exp(-fabs(fu) * 40.0) * exp(-fabs(fv) * 8.0) + exp(-fabs(fv) * 40.0) * exp(-fabs(fu) * 8.0)
    return Light(A(), T.pcol("color"), keep * tw * star)


# ---------------------------------------------------------------------------------------------- split-screen family
# CapCut's Split category (about 200 items) is built from a handful of ideas: copies in a grid, the picture cut into
# tiles or strips that move, bands or halves shown differently, wedges, rings of copies, glowing grid lines, shards and
# turning cards. Each effect below is one of those ideas with settings, so one effect covers many of CapCut's items.
BG = T.COL("background", "Background", "#000000")
CYCLE = R("cycle", "Seconds per loop", 0.3, 6, 1.5, step=0.1)
LOOKS = [("same", "All the same"), ("one", "One in colour, the rest black-and-white"), ("alt", "Alternate black-and-white"),
         ("hues", "A colour per tile"), ("neg", "Alternate negative"), ("oneneg", "One in negative")]
BRIGHT = ["#ff3d9a", "#ffd23f", "#3ddc84", "#c13dff", "#ff8a1f", "#26c6ff"]
CMY = ["#00e5ff", "#ffe600", "#ff00c8", "#ffffff"]
PASTEL = ["#ffb3c7", "#b8f2c8", "#b9c8ff", "#fff1a8", "#e3b8ff", "#a8ecf5"]


def mono(c):
    return CScale(Solid(WHITE), Luma(c))


def neg(c):
    return Light(CScale(c, -1.0), WHITE, 1.0)


def hue(h):
    """A bright colour around the colour wheel (h in turns)."""
    return Solid([0.55 + 0.45 * cos(2.0 * PI * h), 0.55 + 0.45 * cos(2.0 * PI * (h - 1.0 / 3.0)), 0.55 + 0.45 * cos(2.0 * PI * (h - 2.0 / 3.0))])


def tint(c, col):
    """The picture's light and shade in one colour."""
    return CScale(col, 0.2 + 0.95 * Luma(c))


def palette(k, cols):
    """Colour number k (wrapping) from a list of hex colours."""
    k = mod(k, float(len(cols)))
    out = Solid(T.hex_rgb(cols[-1]))
    for i in range(len(cols) - 2, -1, -1):
        out = Cond(lt(k, i + 0.5), Solid(T.hex_rgb(cols[i])), out)
    return out


def rbox(qx, qy, hw, hh, rr):
    """Signed distance to a rounded box (negative inside) from |offsets| qx, qy and half sizes."""
    ax, ay = qx - hw + rr, qy - hh + rr
    return hypot(fmax(ax, 0.0), fmax(ay, 0.0)) + fmin(fmax(ax, ay), 0.0) - rr


def edge(d):
    """Antialiased coverage of a shape from its signed distance in frame heights."""
    return clamp(0.5 - d / 0.0016, 0.0, 1.0)


def treat(c, which):
    return T.Switch(which, [mono(c), neg(c), Light(CScale(c, 1.15), WHITE, 0.18), CScale(c, 0.35),
                            tint(c, Solid(T.hex_rgb("#ffb347"))), tint(c, Solid(T.hex_rgb("#5fb8ff")))])


TREATS = [("mono", "Black and white"), ("neg", "Negative"), ("bright", "Brighter"), ("dark", "Darker"), ("warm", "Warm tint"), ("cool", "Cool tint")]


@effect("grid", "Grid of copies", "Split", "The picture repeated in a grid, with gaps, rounded tiles and a look per tile.",
        ["grid", "split screen", "copies", "four screens", "nine", "collage", "multi"],
        [R("cols", "Across", 1, 6, 3, step=1), R("rows", "Down", 1, 6, 3, step=1), R("gap", "Gap", 0, 0.06, 0.012, step=0.002),
         R("round", "Rounded corners", 0, 1, 0.15), EN("look", "Tiles", LOOKS, default=1),
         EN("move", "Movement", [("still", "Still"), ("rows", "Rows slide"), ("cols", "Columns slide")], simple=False),
         R("rate", "Speed", 0, 4, 1.5, step=0.1), BG])
def _grid(_t):
    """Tile (i, j) shows the whole picture inside a rounded box; a look picks how each tile is shown and which tile is singled out."""
    nc, nr = p("cols"), p("rows")
    mv = p("move")
    sl = secs() * p("rate") * 0.25
    uu = u + gt(mv, 0.5) * lt(mv, 1.5) * (mod(cell(v * nr), 2.0) * 2.0 - 1.0) * sl / nc
    vv = v + gt(mv, 1.5) * (mod(cell(u * nc), 2.0) * 2.0 - 1.0) * sl / nr
    i, j = cell(fract(uu) * nc), cell(fract(vv) * nr)
    lu, lv = fract(uu * nc), fract(vv * nr)
    tw, th = aspect / nc, 1.0 / nr
    g = p("gap")
    hw, hh = fmax(tw * 0.5 - g * 0.5, 0.001), fmax(th * 0.5 - g * 0.5, 0.001)
    rr = p("round") * fmin(hw, hh)
    d = rbox(fabs(lu - 0.5) * tw, fabs(lv - 0.5) * th, hw, hh, rr)
    c = A((lu - 0.5) * tw / (hw * 2.0) + 0.5, (lv - 0.5) * th / (hh * 2.0) + 0.5)
    n = nc * nr
    idx = i + j * nc
    pick = lt(fabs(idx - mod(floor(secs() * p("rate")), n)), 0.5)
    odd = mod(i + j, 2.0)
    look = T.Switch("look", [c, Cond(pick, c, mono(c)), Cond(gt(odd, 0.5), mono(c), c), CMix(c, tint(c, hue(idx / n)), 0.7),
                             Cond(gt(odd, 0.5), neg(c), c), Cond(pick, neg(c), c)])
    return CMix(Solid(T.pcol("background")), look, edge(d))


@effect("tilepop", "Tiles fill in", "Split", "The picture is cut into separate tiles that arrive one by one, hold, and start again.",
        ["tiles", "panels", "assemble", "pinned", "grid", "reveal", "build"],
        [R("cols", "Across", 1, 8, 3, step=1), R("rows", "Down", 1, 6, 3, step=1), R("gap", "Gap", 0, 0.05, 0.012, step=0.002),
         R("round", "Rounded corners", 0, 1, 0.2), EN("entrance", "Arrives by", [("pop", "Popping up"), ("slide", "Sliding in"), ("fade", "Fading in"), ("flip", "Flipping over")]),
         EN("order", "Order", [("reading", "Left to right"), ("random", "Random"), ("centre", "From the centre")]), CYCLE, BG, T.SEED])
def _tilepop(_t):
    """Each tile starts at a time set by its order; its own 0..1 progress drives a scale, slide, fade or flip about the tile centre."""
    nc, nr = p("cols"), p("rows")
    i, j = cell(u * nc), cell(v * nr)
    n = nc * nr
    key = T.Switch("order", [(i + j * nc) / fmax(n - 1.0, 1.0), hash2(i + p("seed") * 3.0, j),
                             hypot(i + 0.5 - nc / 2.0, j + 0.5 - nr / 2.0) / hypot(nc / 2.0, nr / 2.0)])
    ph = fract(secs() / p("cycle"))
    q = clamp((ph - key * 0.55) / 0.2, 0.0, 1.0)
    e = 1.0 - sq(1.0 - q)
    cu, cv = (i + 0.5) / nc, (j + 0.5) / nr
    ent = p("entrance")
    sc = T.Switch("entrance", [e * (1.0 + 0.25 * sin(q * PI)), 1.0, 1.0, fmax(fabs(cos((1.0 - q) * PI * 0.5)), 0.0)])
    sy = T.Switch("entrance", [0.0, (1.0 - e) * (mod(i, 2.0) * 2.0 - 1.0) * 1.2 / nr, 0.0, 0.0])
    sx_ = fmax(sc, 0.001)
    sy_ = Cond(gt(ent, 2.5), 1.0, sx_)
    su = cu + (u - cu) / sx_
    sv = cv + (v - cv - sy) / sy_
    tw, th = aspect / nc, 1.0 / nr
    g = p("gap")
    hw, hh = fmax(tw * 0.5 - g * 0.5, 0.001), fmax(th * 0.5 - g * 0.5, 0.001)
    d = rbox(fabs(su - cu) * aspect, fabs(sv - cv), hw, hh, p("round") * fmin(hw, hh))
    alpha = Cond(gt(ent, 1.5), Cond(gt(ent, 2.5), gt(q, 0.0), e), gt(q, 0.0))
    return CMix(Solid(T.pcol("background")), A(su, sv), edge(d) * alpha)


@effect("tileflash", "Tile flashes", "Split", "Squares of a grid flash white, dark, in colour or black-and-white in a random order.",
        ["grid", "flash", "strobe", "dancefloor", "random", "blocks", "beat"],
        [R("cols", "Squares across", 2, 12, 5, step=1), EN("mode", "Flash", [("white", "White"), ("dark", "Dark"), ("colours", "Colours"), ("mono", "Black and white")]),
         R("rate", "Flashes per second", 1, 20, 6, step=0.5), R("amount", "How many", 0.05, 1, 0.35), R("lines", "Grid lines", 0, 1, 0.3), T.SEED],
        flashing=True)
def _tileflash(_t):
    """Square (i, j) is lit at step k when its hash clears a threshold; grid lines are dark seams."""
    nc = p("cols")
    nr = fmax(1.0, floor(nc / aspect + 0.5))
    i, j = cell(u * nc), cell(v * nr)
    k = floor(secs() * p("rate"))
    on = lt(fract(hash2(i + p("seed") * 5.0, j) + k * 0.618034), p("amount") * 0.6)  # about the same share lit at every step
    c = A()
    lit = T.Switch("mode", [Light(c, WHITE, 0.75 * on), CScale(c, 1.0 - 0.85 * on), CMix(c, hue(hash2(i + k, j + 3.0)), 0.8 * on),
                            Cond(on, mono(c), c)])
    du = fabs(fract(u * nc) - 0.5) * aspect / nc
    dv = fabs(fract(v * nr) - 0.5) / nr
    seam = 1.0 - p("lines") * 0.8 * (1.0 - smooth(0.0, 0.004, fmin(aspect / nc * 0.5 - du, 0.5 / nr - dv)))
    return CScale(lit, seam)


@effect("tileflip", "Flipping tiles", "Split", "A grid of copies where the tiles flip over like cards, one after another.",
        ["flip", "cards", "grid", "quarter flip", "turn", "copies"],
        [R("cols", "Across", 1, 4, 2, step=1), R("rows", "Down", 1, 4, 2, step=1), R("rate", "Flips per second", 0.25, 4, 1.2, step=0.05),
         R("gap", "Gap", 0, 0.04, 0.008, step=0.002), BG])
def _tileflip_fx(_t):
    """The tile whose turn it is squeezes to a sliver about its centre and opens again, shaded as it turns edge-on."""
    nc, nr = p("cols"), p("rows")
    i, j = cell(u * nc), cell(v * nr)
    lu, lv = fract(u * nc), fract(v * nr)
    st = secs() * p("rate")
    turn = lt(fabs(i + j * nc - mod(floor(st), nc * nr)), 0.5)
    w = Cond(turn, fabs(cos(fract(st) * PI)), 1.0)
    lx = (lu - 0.5) / fmax(w, 0.001)
    tw, th = aspect / nc, 1.0 / nr
    g = p("gap")
    hw, hh = fmax(tw * 0.5 - g * 0.5, 0.001), fmax(th * 0.5 - g * 0.5, 0.001)
    d = rbox(fabs(lx) * tw, fabs(lv - 0.5) * th, hw, hh, 0.0)
    c = CScale(A(lx * tw / (hw * 2.0) + 0.5, (lv - 0.5) * th / (hh * 2.0) + 0.5), 0.55 + 0.45 * w)
    return CMix(Solid(T.pcol("background")), c, edge(d) * gt(w, 0.002))


@effect("reels", "Reels", "Split", "Strips of the picture roll like slot-machine reels and line up, or sway out of line.",
        ["slot", "reels", "strips", "stagger", "columns", "rows", "drift"],
        [R("count", "Strips", 2, 12, 4, step=1), EN("orientation", "Strips", [("vertical", "Columns rolling up and down"), ("horizontal", "Rows sliding across")]),
         EN("mode", "Movement", [("spin", "Roll and line up"), ("sway", "Sway out of line")]), R("amount", "Distance", 0.05, 2, 1, step=0.05),
         R("gap", "Gap", 0, 0.02, 0.004, step=0.001), CYCLE])
def _reels(_t):
    """Strip i is offset along its length (wrapping like a reel); rolls ease to rest one after another, sways follow a sine."""
    vert = T.Switch("orientation", [1.0, 0.0])
    across, along_ = vert * u + (1.0 - vert) * v, vert * v + (1.0 - vert) * u
    n = p("count")
    i = cell(across * n)
    sgn = mod(i, 2.0) * 2.0 - 1.0
    ph = fract(secs() / p("cycle"))
    q = clamp(ph * 1.6 - 0.6 * i / fmax(n - 1.0, 1.0), 0.0, 1.0)
    off = T.Switch("mode", [p("amount") * sgn * pw(1.0 - q, 3.0), p("amount") * 0.12 * sgn * sin(2.0 * PI * (secs() / p("cycle")) + i * 0.9)])
    al = fract(along_ + off)
    ua, va = vert * u + (1.0 - vert) * al, vert * al + (1.0 - vert) * v
    seam = fabs(fract(across * n) - 0.5) / n * (vert * aspect + (1.0 - vert))
    return CScale(A(ua, va), smooth(0.0, 0.0008, 0.5 / n * (vert * aspect + (1.0 - vert)) - seam - p("gap") * 0.5))


@effect("bands", "Bands", "Split", "Alternate bands shown differently (black-and-white, negative, tinted...) that drift across.",
        ["bands", "stripes", "bars", "alternate", "negative bars", "mono"],
        [R("count", "Bands", 2, 24, 6, step=1), EN("orientation", "Bands run", [("vertical", "Up and down"), ("horizontal", "Across"), ("diagonal", "Diagonally")]),
         EN("treat", "Every other band", TREATS), R("width", "Width of the changed bands", 0.1, 0.9, 0.5), R("drift", "Drift", -2, 2, 0.4, step=0.05)])
def _bands(_t):
    """Bands along u, v or a diagonal; the changed part of each pair moves with time."""
    o = p("orientation")
    x = Cond(lt(o, 0.5), u, Cond(lt(o, 1.5), v, (u * aspect + v) / (aspect + 1.0)))
    pos = x * p("count") * 0.5 + secs() * p("drift")
    on = lt(fract(pos), p("width"))
    c = A()
    return Cond(on, treat(c, "treat"), c)


@effect("colorbars", "Colour columns", "Split", "Columns of strong colour fill the bright parts; dark parts stay a silhouette.",
        ["colour bars", "cmyk", "pop art", "silhouette", "columns", "rainbow"],
        [R("count", "Columns", 3, 12, 6, step=1), EN("palette", "Colours", [("bright", "Bright"), ("cmy", "Cyan, yellow, magenta"), ("pastel", "Pastel"), ("rainbow", "Rainbow")]),
         R("threshold", "Silhouette level", 0.05, 0.9, 0.35), R("texture", "Keep detail", 0, 1, 0.35), R("drift", "Drift", -1, 1, 0, step=0.05)])
def _colorbars(_t):
    """Column k gets palette colour k; it is scaled by a soft step of the picture's brightness, plus some of its detail."""
    n = p("count")
    k = cell(fract(u + secs() * p("drift") * 0.2) * n)
    col = T.Switch("palette", [palette(k, BRIGHT), palette(k, CMY), palette(k, PASTEL), hue(k / n)])
    lum = Luma(A())
    th = p("threshold")
    return CScale(col, smooth(th - 0.08, th + 0.08, lum) * (1.0 - p("texture") + p("texture") * (0.4 + lum)))


@effect("splittone", "Split look", "Split", "One side of a line, or a band, is shown differently; the line can sweep across.",
        ["split", "half", "slash", "diagonal", "recolour", "black and white", "band"],
        [R("angle", "Angle", -90, 90, 0, step=1, unit="°"), EN("treat", "Changed part", TREATS), EN("shape", "Part", [("half", "One side"), ("band", "A band")]),
         R("width", "Band width", 0.05, 0.8, 0.3), R("speed", "Sweep speed", -1, 1, 0.25, step=0.05), R("line", "Line", 0, 1, 0.6), T.COL("color", "Line colour", "#ffffff")])
def _splittone(_t):
    """Signed position across the line's normal; the line sweeps back and forth; a thin bright line marks the edge."""
    th = deg(p("angle"))
    x, y = (u - 0.5) * aspect, v - 0.5
    ext = fabs(cos(th)) * aspect + fabs(sin(th))
    d = (x * cos(th) + y * sin(th)) / ext
    pos = (mirror(secs() * p("speed") + 1.0) - 0.5) * 0.9
    band = T.Switch("shape", [d - pos, fabs(d - pos) - p("width") * 0.5])
    c = A()
    out = Cond(lt(band, 0.0), treat(c, "treat"), c)
    return Light(out, T.pcol("color"), p("line") * exp(-sq(band / 0.0025)) * 0.9)


@effect("quarters", "Quarters apart", "Split", "A black cross splits the picture into four; the quarters push apart on a beat and can change look in turn.",
        ["quarters", "four", "cross", "split", "pieces", "beat"],
        [R("gap", "Gap", 0, 0.12, 0.05, step=0.005), R("bpm", "Beats per minute", 30, 240, 100, step=1),
         EN("treat", "Quarters", [("none", "Unchanged"), ("mono", "Black-and-white in turns"), ("flash", "Flash in turns")]), BG])
def _quarters_fx(_t):
    """Each quarter is drawn shifted outward by half the (beating) gap; where the shift leaves its own quarter, the background shows."""
    beat = secs() * p("bpm") / 60.0
    gap = p("gap") * (0.35 + 0.65 * exp(-fract(beat) * 4.0))
    sx, sy = Cond(lt(u, 0.5), -1.0, 1.0), Cond(lt(v, 0.5), -1.0, 1.0)
    ua, va = u - sx * gap * 0.5 / aspect, v - sy * gap * 0.5
    ok = gt((ua - 0.5) * sx, 0.0) * gt((va - 0.5) * sy, 0.0)
    q = (sx + 1.0) * 0.5 + (sy + 1.0)
    turn = lt(fabs(q - mod(floor(beat), 4.0)), 0.5)
    c = A(ua, va)
    look = T.Switch("treat", [c, Cond(turn, mono(c), c), Light(c, WHITE, turn * 0.7 * exp(-fract(beat) * 5.0))])
    return Cond(ok, look, Solid(T.pcol("background")))


@effect("wedges", "Wedges", "Split", "The frame is cut into wedges from the centre that twist or push apart.",
        ["wedges", "radial", "slices", "spokes", "pie", "twist"],
        [R("count", "Wedges", 3, 24, 8, step=1), EN("mode", "Movement", [("twist", "Twist alternately"), ("push", "Push out alternately")]),
         R("amount", "Strength", 0, 1, 0.5), R("speed", "Speed", 0.1, 4, 1, step=0.05), R("seams", "Seams", 0, 1, 0.4)])
def _wedges(_t):
    """Polar coordinates about the centre; alternate wedges rotate or scale their contents and dark seams mark the cuts."""
    x, y = (u - 0.5) * aspect, v - 0.5
    ang, rad = atan2(y, x), hypot(x, y)
    n = p("count")
    pos = (ang + PI) / (2.0 * PI) * n
    k = cell(pos)
    sgn = mod(k, 2.0) * 2.0 - 1.0
    wob = sin(secs() * p("speed") * 2.0 * PI) * p("amount")
    a2 = ang + T.Switch("mode", [sgn * wob * 0.25, 0.0])
    r2 = rad * T.Switch("mode", [1.0, 1.0 / (1.0 + sgn * wob * 0.15)])
    c = A(mirror(r2 * cos(a2) / aspect + 0.5), mirror(r2 * sin(a2) + 0.5))
    seam = fabs(fract(pos) - 0.5) * 2.0 * PI / n * rad
    return CScale(c, 1.0 - p("seams") * 0.8 * (1.0 - smooth(0.0, 0.003, 0.5 * 2.0 * PI / n * rad - seam)))


@effect("ring", "Ring of copies", "Split", "Small copies of the picture in a turning ring.", ["ring", "circle", "copies", "orbit", "carousel"],
        [R("count", "Copies", 3, 12, 8, step=1), R("radius", "Ring size", 0.15, 0.48, 0.34), R("size", "Copy size", 0.05, 0.35, 0.15),
         R("spin", "Turn speed", -120, 120, 20, step=1, unit="°/s"), EN("tilt", "Copies", [("follow", "Follow the ring"), ("upright", "Stay upright")]), BG])
def _ring(_t):
    """The nearest slot on the ring by angle; the pixel's offset from that slot, turned into the copy's frame, samples a small copy."""
    x, y = (u - 0.5) * aspect, v - 0.5
    n = p("count")
    rot = deg(secs() * p("spin"))
    step = 2.0 * PI / n
    k = floor((atan2(y, x) - rot) / step + 0.5)
    a = rot + k * step
    dx, dy = x - p("radius") * cos(a), y - p("radius") * sin(a)
    t_ = Cond(lt(p("tilt"), 0.5), a + PI * 0.5, 0.0)
    lx = dx * cos(t_) + dy * sin(t_)
    ly = -dx * sin(t_) + dy * cos(t_)
    s = p("size")
    d = rbox(fabs(lx), fabs(ly), s * aspect * 0.5, s * 0.5, s * 0.08)
    return CMix(Solid(T.pcol("background")), A(lx / (s * aspect) + 0.5, ly / s + 0.5), edge(d))


@effect("lightgrid", "Light grid", "Light", "Glowing lines in a grid over the picture, or dark window bars that breathe.",
        ["grid", "neon", "lines", "glow", "window", "laser", "bars"],
        [R("cols", "Lines across", 1, 16, 4, step=1), R("rows", "Lines down", 1, 10, 3, step=1), EN("mode", "Lines", [("glow", "Glowing"), ("bars", "Dark bars")]),
         T.COL("color", "Colour", "#5ef2ff", simple=True), R("width", "Width", 0.002, 0.05, 0.01, step=0.001), R("speed", "Pulse speed", 0, 4, 1, step=0.05),
         T.COL("background", "Bar colour", "#000000")])
def _lightgrid(_t):
    """Distance to the nearest grid line (in frame heights); a glow falls off with it, or bars cover it, both pulsing."""
    nc, nr = p("cols") + 1.0, p("rows") + 1.0
    dx = fabs(fract(u * nc + 0.5) - 0.5) * aspect / nc
    dy = fabs(fract(v * nr + 0.5) - 0.5) / nr
    dd = fmin(dx, dy)
    pul = 0.6 + 0.4 * sin(secs() * p("speed") * 2.0 * PI)
    w = p("width")
    glow = Screen(A(), T.pcol("color"), clamp(exp(-dd / (w * 0.6)) * pul * 1.2, 0.0, 1.0))
    bars = Cond(lt(dd, w * (0.4 + pul)), Solid(T.pcol("background")), A())
    return T.Switch("mode", [glow, bars])


@effect("rays", "Light rays", "Light", "Beams of light fan out from a point and turn slowly.", ["rays", "beams", "god rays", "fan", "shine", "spotlight"],
        [R("count", "Rays", 3, 40, 14, step=1), R("amount", "Brightness", 0, 1, 0.6), R("spread", "Ray width", 0.05, 0.9, 0.35),
         R("spin", "Turn speed", -90, 90, 12, step=1, unit="°/s"), *T.POINT("focus", "From", simple=True), T.COL("color", "Colour", "#fff2c4", simple=True)])
def _rays(_t):
    """A periodic angular pattern about the focus, sharpened by a power, flickering gently and fading with distance."""
    fx, fy = T.focus()
    x, y = (u - fx) * aspect, v - fy
    ang = atan2(y, x) + deg(secs() * p("spin"))
    k = fmax(cos(ang * p("count")), 0.0)
    beam = pw(k, 1.0 / fmax(p("spread"), 0.05) * 2.0) * (0.75 + 0.25 * noise1(ang * 3.0 + secs()))
    fall = exp(-hypot(x, y) * 1.4)
    return Screen(A(), T.pcol("color"), clamp(beam * fall * p("amount") * 1.6, 0.0, 1.0))


@effect("shards", "Shards", "Split", "The picture breaks into triangular shards that drift apart and settle back.",
        ["shatter", "shards", "broken glass", "break", "pieces", "triangles"],
        [R("size", "Shards across", 2, 12, 5, step=1), R("amount", "Spread", 0, 1, 0.5), CYCLE, R("shade", "Shading", 0, 1, 0.5), BG, T.SEED])
def _shards(_t):
    """Squares split along a random diagonal; each triangle moves out from the centre (and a little at random) by a pulse.
    A pixel samples the picture shifted back by its shard's offset, and shows the background where that lands outside the shard."""
    n = p("size")
    rows = fmax(1.0, floor(n / aspect + 0.5))

    def shard(uu, vv):
        i, j = cell(uu * n), cell(vv * rows)
        fu, fv = fract(uu * n), fract(vv * rows)
        diag = gt(hash2(i + p("seed"), j), 0.5)
        tri = Cond(diag, gt(fu, fv), gt(fu + fv, 1.0))
        return i, j, tri
    i, j, tri = shard(u, v)
    cx, cy = (i + 0.5) / n - 0.5, (j + 0.5) / rows - 0.5
    h1, h2 = hash2(i * 3.0 + tri, j + p("seed")), hash2(j * 5.0 + tri, i + 11.0)
    pulse = sq(sin(fract(secs() / p("cycle")) * PI)) * p("amount") * 0.1
    ox, oy = (cx * 1.4 + h1 - 0.5) * pulse, (cy * 1.4 + h2 - 0.5) * pulse
    su, sv = u - ox / aspect, v - oy
    i2, j2, tri2 = shard(su, sv)
    same = lt(fabs(i2 - i) + fabs(j2 - j) + fabs(tri2 - tri), 0.5) * gt(su, 0.0) * lt(su, 1.0) * gt(sv, 0.0) * lt(sv, 1.0)
    c = CScale(A(su, sv), 1.0 - p("shade") * 0.6 * h1 * pulse / 0.1)
    return Cond(same, c, Solid(T.pcol("background")))


@effect("cardturn", "Card turn", "Motion", "The picture becomes a card turning round in 3D, showing its back as a mirror image.",
        ["card", "turn", "spin", "3d", "cube card", "rotate", "flip"],
        [R("rate", "Turns per second", 0.05, 2, 0.4, step=0.05), EN("axis", "Turns about", [("vertical", "Upright axis"), ("horizontal", "Level axis")]),
         R("size", "Card size", 0.4, 1, 0.8), R("perspective", "Perspective", 0, 1, 0.6, simple=False), BG])
def _cardturn(_t):
    """The flip transition's projection with a steadily increasing angle; the back face samples the picture mirrored."""
    D = 0.9 + 3.0 * (1.0 - p("perspective"))
    phi = secs() * p("rate") * 2.0 * PI
    sc = p("size")
    horiz = T.Switch("axis", [1.0, 0.0])
    xs = Cond(gt(horiz, 0.5), u - 0.5, v - 0.5) / sc
    ys = Cond(gt(horiz, 0.5), v - 0.5, u - 0.5) / sc
    c, sn = cos(phi), sin(phi)
    s = xs * D / (D * c + xs * sn)
    y = ys * (D - s * sn) / D
    ok = lt(fabs(s), 0.5) * lt(fabs(y), 0.5)
    ss = Cond(gt(c, 0.0), s, -s)
    face = Cond(gt(horiz, 0.5), A(ss + 0.5, y + 0.5), A(y + 0.5, ss + 0.5))
    return Cond(ok, CScale(face, 0.6 + 0.4 * fabs(c)), Solid(T.pcol("background")))


@effect("kaleido", "Kaleidoscope", "Split", "Mirrored slices of the picture turn around the centre like a kaleidoscope.",
        ["kaleidoscope", "mirror", "symmetry", "mandala", "trippy"],
        [R("segments", "Slices", 2, 16, 6, step=1), R("spin", "Turn speed", -90, 90, 15, step=1, unit="°/s"), R("zoom", "Zoom", 0.5, 2.5, 1, step=0.05)])
def _kaleido(_t):
    """The angle is folded into one slice and mirrored within it; the radius is scaled by the zoom."""
    x, y = (u - 0.5) * aspect, v - 0.5
    seg = 2.0 * PI / p("segments")
    a = mod(atan2(y, x) + deg(secs() * p("spin")), seg)
    a = fabs(a - seg * 0.5)
    rad = hypot(x, y) / p("zoom")
    return A(mirror(rad * cos(a) / aspect + 0.5), mirror(rad * sin(a) + 0.5))



# --------------------------------------------------------------------------------------------------- comic family
# From CapCut's Comics category: halftone print, two- and three-tone colour maps, sketch lines, pop-art panels, comic
# borders, speed and focus lines, sunbursts and colour echoes. (Its stickers, person outlines and AI pictures need assets,
# a person cut-out or a generative model, and aren't here.)
POP = [("#ffe600", "#ff2d95"), ("#00d1ff", "#ff6a00"), ("#7cff00", "#7a00ff"), ("#ff3b3b", "#00e0a4"), ("#ff8ad8", "#2a3bff"), ("#ffffff", "#ff2020")]


def px():
    """About one pixel in frame heights, for antialiasing (exports are at most a few thousand pixels tall)."""
    return 0.0012


@effect("halftone", "Halftone", "Comic", "The picture printed as dots, like a comic or newspaper; it can sweep in and out.",
        ["halftone", "dots", "comic", "print", "newspaper", "pop art", "ben day"],
        [R("size", "Dots down the frame", 20, 200, 70, step=1), R("angle", "Angle", 0, 90, 45, step=1, unit="°"),
         EN("mode", "Print", [("ink", "Ink on paper"), ("colour", "Coloured dots on paper"), ("over", "Dots over the picture")]),
         T.COL("ink", "Ink", "#161616"), T.COL("paper", "Paper", "#f3ead6"), EN("sweep", "Covers", [("all", "The whole frame"), ("sweep", "Sweeps in and out")], simple=False), CYCLE])
def _halftone(_t):
    """A rotated grid; each cell's dot radius comes from the picture's brightness at the cell centre."""
    th = deg(p("angle"))
    c_, s_ = cos(th), sin(th)
    n = p("size")
    x, y = (u - 0.5) * aspect, v - 0.5
    xr, yr = (x * c_ + y * s_) * n, (-x * s_ + y * c_) * n
    cx, cy = floor(xr) + 0.5, floor(yr) + 0.5
    bx, by = (cx * c_ - cy * s_) / n, (cx * s_ + cy * c_) / n
    cc = A(clamp(bx / aspect + 0.5, 0.0, 1.0), clamp(by + 0.5, 0.0, 1.0))
    L = Luma(cc)
    d = hypot(xr - cx, yr - cy)
    rad = T.Switch("mode", [0.72 * sqrt(clamp(1.0 - L, 0.0, 1.0)), 0.3 + 0.4 * sqrt(clamp(1.05 - L * 0.7, 0.0, 1.0)), 0.72 * sqrt(clamp(1.0 - L, 0.0, 1.0))])
    cov = clamp(0.5 + (rad - d) / (n * px() * 1.5), 0.0, 1.0)
    paper = Solid(T.pcol("paper"))
    dots = T.Switch("mode", [CMix(paper, Solid(T.pcol("ink")), cov), CMix(paper, CScale(cc, 1.08), cov), CMix(A(), Solid(T.pcol("ink")), cov * 0.85)])
    edge_ = mirror(secs() / p("cycle")) * 1.2 - 0.1
    on = Cond(gt(p("sweep"), 0.5), clamp((edge_ - u) / 0.04, 0.0, 1.0), 1.0)
    return CMix(A(), dots, on)



@effect("colourmap", "Colour map", "Colour", "Maps the picture's light and shade onto two or three colours, smooth or in hard steps.",
        ["duotone", "gradient map", "two tone", "posterise", "thermal", "pop", "negative"],
        [EN("mode", "Colours", [("two", "Two"), ("three", "Three")]), T.COL("dark", "Shadows", "#0e0e0e", simple=True),
         T.COL("mid", "Middle (three colours)", "#00b7ff"), T.COL("light", "Highlights", "#b8ff3c", simple=True),
         R("levels", "Steps (0 = smooth)", 0, 8, 2, step=1), R("cycle", "Colour cycling", 0, 2, 0, step=0.05), R("amount", "Strength", 0, 1, 1)])
def _colourmap(_t):
    """Luma, optionally stepped and shifted over time, mixed between the chosen colours."""
    L = Luma(A())
    lv = p("levels")
    L = Cond(gt(lv, 1.5), clamp(floor(L * lv * 0.999) / fmax(lv - 1.0, 1.0), 0.0, 1.0), L)
    L = Cond(gt(p("cycle"), 0.0), mirror(L * 2.0 + secs() * p("cycle") * 2.0) , L)
    dark, mid, light = Solid(T.pcol("dark")), Solid(T.pcol("mid")), Solid(T.pcol("light"))
    two = CMix(dark, light, L)
    three = Cond(lt(L, 0.5), CMix(dark, mid, clamp(L * 2.0, 0.0, 1.0)), CMix(mid, light, clamp(L * 2.0 - 1.0, 0.0, 1.0)))
    return CMix(A(), T.Switch("mode", [two, three]), p("amount"))


@effect("sketch", "Pencil sketch", "Comic", "Turns the picture into pencil lines on paper, with or without shading and a little colour.",
        ["sketch", "pencil", "drawing", "line art", "lines", "comic"],
        [R("strength", "Line darkness", 0.3, 3, 1.2, step=0.05), EN("mode", "Drawing", [("lines", "Lines only"), ("shaded", "Lines and hatching")]),
         R("colour", "Keep colour", 0, 1, 0), T.COL("paper", "Paper", "#f7f3ea")])
def _sketch(_t):
    """Brightness differences to neighbours (both directions) make the lines; dark areas get diagonal hatching."""
    e = 0.0018
    c = A()
    lx = Luma(A(u + e / aspect, v)) - Luma(A(u - e / aspect, v))
    ly = Luma(A(u, v + e)) - Luma(A(u, v - e))
    line = clamp(hypot(lx, ly) * p("strength") * 7.0, 0.0, 1.0)
    L = Luma(c)
    hatch = gt(p("mode"), 0.5) * smooth(0.55, 0.15, L) * gt(fract((u * aspect + v) * 140.0), 0.55) * 0.55
    ink = clamp(1.0 - line - hatch, 0.0, 1.0)
    paper = CMix(Solid(T.pcol("paper")), CScale(c, 1.15), p("colour") * 0.6)
    return CScale(paper, ink)


@effect("speedlines", "Speed lines", "Comic", "Manga speed lines rush towards a point or streak across, redrawn many times a second.",
        ["speed lines", "focus lines", "manga", "anime", "zoom", "racing", "action"],
        [EN("mode", "Lines", [("radial", "Towards a point"), ("across", "Streaking across")]), R("count", "Lines", 20, 240, 110, step=1),
         R("clear", "Clear middle", 0, 0.8, 0.32), R("amount", "Strength", 0, 1, 0.8), R("rate", "Redraws per second", 2, 30, 12, step=1),
         T.COL("color", "Colour", "#ffffff", simple=True), *T.POINT("focus", "Point", simple=False), T.SEED])
def _speedlines(_t):
    """Lines are angular (or vertical) bins; each frame every bin gets a random width and start, tapering towards the middle."""
    fr = floor(secs() * p("rate"))
    fx, fy = T.focus()
    x, y = (u - fx) * aspect, v - fy
    radial = lt(p("mode"), 0.5)
    pos = Cond(radial, (atan2(y, x) + PI) / (2.0 * PI), v) * p("count")
    k = floor(pos)
    fa = fract(pos)
    on = gt(hash2(k + p("seed"), fr), 0.4)
    w = 0.08 + 0.32 * hash2(k + 7.0, fr + 3.0)
    prof = 1.0 - smooth(0.0, w, fabs(fa - 0.5) * 2.0)
    start = p("clear") * (0.75 + 0.6 * hash2(k + 13.0, fr + 5.0))
    rad = hypot(x, y)
    along_ = Cond(radial, smooth(start, start + 0.18, rad), smooth(start * aspect, start * aspect + 0.5, fabs(x) + hash2(k, fr + 9.0) * 0.6))
    k_ = clamp(on * prof * along_ * p("amount") * 1.4, 0.0, 1.0)
    return CMix(A(), Solid(T.pcol("color")), k_)


@effect("border", "Comic border", "Comic", "The picture sits in a bordered panel on a coloured backdrop, plain, dotted, or split into comic panels.",
        ["border", "frame", "comic", "panel", "cartoon", "polaroid", "outline"],
        [R("width", "Border", 0, 0.06, 0.018, step=0.001), R("inset", "Backdrop showing", 0, 0.25, 0.08, step=0.005), R("round", "Rounded corners", 0, 0.1, 0.03, step=0.002),
         T.COL("color", "Border colour", "#ffffff", simple=True), T.COL("backdrop", "Backdrop", "#ff9d2e", simple=True),
         EN("style", "Style", [("plain", "Plain"), ("dots", "Dotted backdrop"), ("panels", "Comic panels")]), R("shadow", "Shadow", 0, 1, 0.5)])
def _border(_t):
    """A rounded box: picture inside (scaled to fit), border colour in its rim, backdrop outside with a soft shadow."""
    ins = p("inset")
    sc = 1.0 - ins
    x, y = (u - 0.5) * aspect, v - 0.5
    hw, hh = 0.5 * aspect * sc, 0.5 * sc
    d = rbox(fabs(x), fabs(y), hw, hh, p("round"))
    pic = A(x / (aspect * sc) + 0.5, y / sc + 0.5)
    wd = p("width")
    # comic panels: a slanted gutter down the frame and a level one on its right
    gx = x - 0.12 - (y * 0.12)
    gut = fmin(fabs(gx), Cond(gt(gx, 0.0), fabs(y - 0.06), 1.0))
    gut_ = gt(p("style"), 1.5) * lt(gut, wd * 0.6)
    n = 46.0
    dx, dy = fract(x * n) - 0.5, fract(y * n) - 0.5
    dots = gt(p("style"), 0.5) * lt(p("style"), 1.5) * lt(hypot(dx, dy), 0.26)
    back = CScale(Solid(T.pcol("backdrop")), (1.0 - dots * 0.25) * (1.0 - p("shadow") * 0.6 * exp(-fmax(d, 0.0) / 0.02)))
    inner = Cond(gut_, Solid(T.pcol("color")), pic)
    face = Cond(lt(d, -wd), inner, Solid(T.pcol("color")))
    return CMix(back, face, edge(d))


@effect("popart", "Pop art", "Comic", "Posterised copies in loud colour pairs, in a grid like a screen print.",
        ["pop art", "warhol", "posterise", "grid", "colour", "print"],
        [R("cols", "Across", 1, 4, 2, step=1), R("rows", "Down", 1, 4, 2, step=1), R("levels", "Tones", 2, 4, 2, step=1),
         R("outline", "Outlines", 0, 1, 0.6), R("shift", "Colour order", 0, 5, 0, step=1)])
def _popart(_t):
    """Each tile maps stepped brightness onto its own pair of colours; dark edges are drawn as outlines."""
    nc, nr = p("cols"), p("rows")
    i, j = cell(u * nc), cell(v * nr)
    lu, lv = fract(u * nc), fract(v * nr)
    c = A(lu, lv)
    L = Luma(c)
    lv_ = p("levels")
    q = clamp(floor(L * lv_ * 0.999) / fmax(lv_ - 1.0, 1.0), 0.0, 1.0)
    k = i + j * nc + p("shift")
    col = CMix(palette(k, [a for a, _ in POP]), palette(k, [b for _, b in POP]), q)
    e = 0.0016 * nr
    g = hypot(Luma(A(lu + e / aspect, lv)) - Luma(A(lu - e / aspect, lv)), Luma(A(lu, lv + e)) - Luma(A(lu, lv - e)))
    return CScale(col, 1.0 - p("outline") * clamp(g * 6.0, 0.0, 1.0))


@effect("sunburst", "Sunburst", "Comic", "Comic sunburst rays in two colours, over the bright parts, over everything, or tinting the picture.",
        ["sunburst", "rays", "comic", "burst", "manga", "starburst"],
        [R("count", "Rays", 6, 48, 18, step=1), T.COL("color", "Colour", "#ffcf3a", simple=True), T.COL("color2", "Second colour", "#ff7a1a", simple=True),
         EN("blend", "Shown", [("bright", "Over the bright parts"), ("all", "Over everything"), ("tint", "Tinting the picture")]),
         R("amount", "Strength", 0, 1, 0.7), R("spin", "Turn speed", -90, 90, 12, step=1, unit="°/s"), *T.POINT("focus", "Centre", simple=False)])
def _sunburst(_t):
    """Alternating angular wedges about the centre; the weight comes from the picture's brightness, a constant, or a tint."""
    fx, fy = T.focus()
    x, y = (u - fx) * aspect, v - fy
    pos = (atan2(y, x) + PI + deg(secs() * p("spin"))) / (2.0 * PI) * p("count")
    alt = mod(floor(pos), 2.0)
    col = Cond(gt(alt, 0.5), Solid(T.pcol("color")), Solid(T.pcol("color2")))
    c = A()
    L = Luma(c)
    w = T.Switch("blend", [smooth(0.45, 0.75, L), 1.0, 0.0]) * p("amount")
    over = CMix(c, col, w)
    tinted = CMix(c, CScale(col, 0.25 + 0.9 * L), p("amount"))
    return T.Switch("blend", [over, over, tinted])


@effect("echo", "Colour echo", "Comic", "A coloured echo of the picture's shapes, offset and pulsing, like a comic double outline.",
        ["echo", "ghost", "double", "outline", "offset", "comic", "glow"],
        [T.COL("color", "Colour", "#ff2b4a", simple=True), R("offset", "Offset", 0, 0.08, 0.02, step=0.001), R("grow", "Pulse size", 0, 0.2, 0.06, step=0.005),
         R("bpm", "Pulses per minute", 20, 240, 100, step=1), R("amount", "Strength", 0, 1, 0.8)])
def _echo(_t):
    """Where a shifted, scaled copy differs in brightness from the picture, light it in the colour."""
    ph = fract(secs() * p("bpm") / 60.0)
    s = 1.0 + p("grow") * (1.0 - exp(-ph * 3.0))
    g = A((u - 0.5) / s + 0.5 + p("offset") / aspect, (v - 0.5) / s + 0.5 - p("offset") * 0.5)
    c = A()
    k = clamp(fabs(Luma(g) - Luma(c)) * 3.5 * p("amount") * (0.6 + 0.4 * exp(-ph * 2.0)), 0.0, 1.0)
    return CMix(c, Solid(T.pcol("color")), k)



# ------------------------------------------------------------------------------------------------- texture family
# From CapCut's Texture category: scanlines, LED grids, paper/chalk/frost textures and noise, each with a tint.
TINT = [T.COL("tint", "Tint", "#7fb4ff"), R("tintamt", "Tint strength", 0, 1, 0)]


def tinted(c):
    return CMix(c, tint(c, Solid(T.pcol("tint"))), p("tintamt"))


@effect("scanlines", "Scanlines", "Texture", "Old-screen scanlines that can ripple and roll, with an optional tint.",
        ["scanlines", "crt", "tv", "screen", "lines", "retro", "monitor"],
        [R("count", "Lines down the frame", 80, 720, 270, step=1), R("dark", "Line darkness", 0, 1, 0.45), R("wave", "Ripple", 0, 1, 0.3),
         R("roll", "Bright band speed", 0, 2, 0.3, step=0.05), *TINT])
def _scanlines(_t):
    """Every line's centre is bright and its edge dark; a sideways sine ripple runs down the frame; a soft bright band rolls."""
    wob = sin(v * 40.0 + secs() * 6.0) * 0.004 * p("wave") + sin(v * 7.0 - secs() * 2.0) * 0.003 * p("wave")
    c = A(u + wob, v)
    ln = fabs(fract(v * p("count")) - 0.5) * 2.0
    band = exp(-sq((v - (mirror(secs() * p("roll") * 0.5) * 1.2 - 0.1)) / 0.08))
    out = CScale(c, (1.0 - p("dark") * smooth(0.2, 1.0, ln)) * (1.0 + 0.12 * band))
    return tinted(out)


@effect("led", "LED screen", "Texture", "The picture shown on a grid of glowing LED dots or square pixels.",
        ["led", "pixels", "dots", "screen", "billboard", "grid", "rgb"],
        [R("size", "Dots down the frame", 30, 240, 90, step=1), EN("shape", "Dots", [("round", "Round LEDs"), ("square", "Square pixels"), ("rgb", "Red, green and blue stripes")]),
         R("glow", "Glow", 0, 1, 0.4), *TINT])
def _led(_t):
    """Each cell takes the colour at its centre; a round, square or three-stripe mask lights it, with a soft glow between."""
    n = p("size")
    gx, gy = u * aspect * n, v * n
    cx, cy = floor(gx) + 0.5, floor(gy) + 0.5
    cc = A(clamp(cx / (aspect * n), 0.0, 1.0), clamp(cy / n, 0.0, 1.0))
    dx, dy = gx - cx, gy - cy
    rnd = 1.0 - smooth(0.28, 0.42, hypot(dx, dy))
    sqr = (1.0 - smooth(0.36, 0.46, fabs(dx))) * (1.0 - smooth(0.36, 0.46, fabs(dy)))
    lit = T.Switch("shape", [rnd, sqr, 1.0])
    k = floor(fract(gx) * 3.0)
    face = CScale(cc, lit + p("glow") * 0.35 * (1.0 - lit))
    sub = (1.0 - smooth(0.36, 0.48, fabs(dy))) * 0.7 + p("glow") * 0.2  # three upright stripes per cell, one per colour
    rgbface = Channels(CScale(cc, lt(k, 0.5) * 2.55 * sub), CScale(cc, gt(k, 0.5) * lt(k, 1.5) * 2.55 * sub), CScale(cc, gt(k, 1.5) * 2.55 * sub))
    out = Cond(gt(p("shape"), 1.5), rgbface, face)
    return tinted(out)


@effect("paper", "Paper texture", "Texture", "Paper fibres, chalk, frost or canvas laid over the picture.",
        ["paper", "texture", "chalk", "frost", "ice", "canvas", "fibre", "grunge"],
        [EN("mode", "Texture", [("paper", "Paper"), ("chalk", "Chalk"), ("frost", "Frost"), ("canvas", "Canvas")]), R("amount", "Strength", 0, 1, 0.6),
         R("drift", "Movement", 0, 1, 0.1), *TINT])
def _paper(_t):
    """Layered value noise at a few scales (stretched for fibres, crossed for canvas); chalk greys the picture, frost whitens towards the edges."""
    t_ = secs() * p("drift")
    x, y = u * aspect, v
    n1 = noise2(x * 9.0 + t_, y * 9.0) - 0.5
    n2 = noise2(x * 41.0, y * 41.0 + t_ * 2.0) - 0.5
    fib = noise2(x * 140.0, y * 9.0 + t_) - 0.5
    k = p("amount")
    c = A()
    paper = Light(CScale(c, 0.94), [1.0, 0.97, 0.9], k * (0.08 + n1 * 0.18 + n2 * 0.12 + fib * 0.1))
    chalk = Light(CScale(mono(c), 0.85 + 0.15 * (1.0 - k)), WHITE, k * clamp(n2 * 0.6 + fib * 0.4 + 0.1, 0.0, 1.0) * 0.6)
    d = hypot((u - 0.5) * aspect, v - 0.5) / hypot(0.5 * aspect, 0.5)
    ice = clamp(smooth(0.25, 1.0, d) * 1.2 + n1 * 0.8 + n2 * 0.5, 0.0, 1.0)
    frost = Screen(CMix(c, Solid([0.82, 0.9, 1.0]), 0.15 * k), [0.92, 0.97, 1.0], ice * k)
    weave = (sin(x * 260.0) * sin(y * 260.0)) * 0.5
    canvas = Light(c, WHITE, k * (weave * 0.12 + n2 * 0.08))
    return tinted(T.Switch("mode", [paper, chalk, frost, canvas]))


@effect("noise", "Noise", "Texture", "Video noise: fine grain or TV snow, in colour or grey, that can flicker into negative.",
        ["noise", "snow", "static", "tv", "grain", "signal"],
        [R("amount", "Strength", 0, 1, 0.45), R("size", "Grain size", 1, 8, 1.5, step=0.5), EN("colour", "Noise", [("grey", "Grey"), ("colour", "Coloured")]),
         R("flicker", "Negative flicker", 0, 1, 0), R("fade", "Picture fade", 0, 1, 0.1), *TINT, T.SEED], flashing=True)
def _noise(_t):
    """A new random value per grain (off the pixel grid) every frame; on some frames the picture flips to negative."""
    fr = floor(secs() * 24.0)
    s = 540.0 / p("size")
    gx, gy = floor(u * aspect * s * 1.137) + fr * 7.0 + p("seed"), floor(v * s * 1.071) + fr * 3.0
    g = hash2(gx, gy) - 0.5
    gc = Solid([hash2(gx, gy) - 0.5, hash2(gx + 31.0, gy) - 0.5, hash2(gx, gy + 57.0) - 0.5])
    c = CMix(A(), Solid([0.5, 0.5, 0.5]), p("fade") * 0.7)
    neg_ = gt(p("flicker"), 0.0) * gt(hash2(fr, 13.0), 1.0 - p("flicker") * 0.5)
    c = Cond(neg_, neg(c), c)
    k = p("amount") * 0.8
    grey = Light(c, WHITE, g * k)
    colour = CMix(c, Light(gc, WHITE, 0.5), k * 0.6)  # towards a random colour per grain
    out = T.Switch("colour", [grey, colour])
    return tinted(out)



# -------------------------------------------------------------------------------------------------- screen family
# From CapCut's Screen category: camera and analysis HUDs, phone cards, scanning lines, hologram and resolution looks.
# (Its app, phone and game mock-ups are image assets with text, and aren't here.)
@effect("viewfinder", "Camera viewfinder", "Screen", "A camera's corner brackets, centre mark, thirds grid and blinking record dot, or night vision.",
        ["viewfinder", "camera", "rec", "recording", "hud", "night vision", "camcorder"],
        [EN("mode", "Look", [("camera", "Camera"), ("night", "Night vision")]), T.COL("color", "Lines", "#ffffff", simple=True),
         R("grid", "Thirds grid", 0, 1, 0.3), R("bracket", "Bracket size", 0.03, 0.2, 0.08, step=0.005), EN("rec", "Record dot", [("blink", "Blinking"), ("off", "Off")])])
def _viewfinder(_t):
    """Distances to the nearest edges place the brackets; the cross, thirds lines and the red dot are thin shapes; night vision is green luma with noise."""
    X, Y = u * aspect, v
    fx, fy = fmin(X, aspect - X), fmin(Y, 1.0 - Y)
    m, L, th = 0.06, p("bracket"), 0.004
    br = gt(fx, m) * lt(fx, m + L) * gt(fy, m) * lt(fy, m + th) + gt(fy, m) * lt(fy, m + L) * gt(fx, m) * lt(fx, m + th)
    cx, cy = fabs(X - aspect * 0.5), fabs(Y - 0.5)
    cross = lt(cx, th * 0.5) * lt(cy, 0.025) + lt(cy, th * 0.5) * lt(cx, 0.025)
    t3 = fmin(fmin(fabs(X - aspect / 3.0), fabs(X - aspect * 2.0 / 3.0)), fmin(fabs(Y - 1.0 / 3.0), fabs(Y - 2.0 / 3.0)))
    grid = lt(t3, 0.0012) * p("grid")
    lines = clamp(br + cross, 0.0, 1.0) * 0.9 + grid * 0.6
    dot = lt(hypot(X - (m + 0.05), Y - (m + 0.05)), 0.013) * lt(p("rec"), 0.5) * lt(fract(secs()), 0.55)
    c = A()
    fr = floor(secs() * 24.0)
    night = CScale(Solid([0.35, 1.0, 0.45]), clamp(Luma(c) * 1.4 + (hash2(floor(u * 613.7) + fr, floor(v * 347.3)) - 0.5) * 0.25, 0.0, 1.0)
                   * (1.0 - 0.6 * smooth(0.45, 1.0, hypot((u - 0.5) * aspect, v - 0.5) / hypot(0.5 * aspect, 0.5))))
    base = T.Switch("mode", [c, night])
    out = CMix(base, Solid(T.pcol("color")), clamp(lines, 0.0, 1.0))
    return CMix(out, Solid([1.0, 0.15, 0.15]), dot)


@effect("trackboxes", "Tracking boxes", "Screen", "Analysis boxes pop up around the picture, outlined and lightly filled, with a tint.",
        ["tracking", "focus", "analysis", "boxes", "hud", "detect", "scan"],
        [R("rate", "Boxes per second", 0.5, 10, 3, step=0.5), R("size", "Box size", 0.05, 0.35, 0.14, step=0.005), T.COL("color", "Colour", "#3dff8c", simple=True),
         R("fill", "Fill", 0, 1, 0.15), R("tintamt", "Tint", 0, 1, 0.25), T.SEED])
def _trackboxes(_t):
    """Six slots, each living for six steps at a random place and size: it scales in, holds, and disappears; outline, corner ticks and fill."""
    X, Y = u * aspect, v
    line, fillm = 0.0, 0.0
    for i in range(6):
        ph = secs() * p("rate") / 6.0 + i / 6.0
        k = floor(ph)
        f = fract(ph)
        cx = (0.15 + 0.7 * hash2(k * 3.0 + i, p("seed") + 1.0)) * aspect
        cy = 0.15 + 0.7 * hash2(k * 5.0 + i, p("seed") + 2.0)
        sz = p("size") * (0.6 + 0.8 * hash2(k + i * 7.0, p("seed") + 3.0))
        grow = clamp(f / 0.08, 0.0, 1.0) * lt(f, 0.85)
        hw, hh = sz * 0.5 * grow, sz * 0.4 * grow
        d = rbox(fabs(X - cx), fabs(Y - cy), fmax(hw, 0.0001), fmax(hh, 0.0001), 0.0)
        on = gt(grow, 0.01)
        line = fmax(line, on * lt(fabs(d), 0.0022))
        fillm = fmax(fillm, on * lt(d, 0.0))
    c = A()
    col = Solid(T.pcol("color"))
    c = CMix(c, tint(c, col), p("tintamt"))
    c = CMix(c, col, fillm * p("fill"))
    return CMix(c, col, line)


@effect("phones", "Phone screens", "Screen", "The clip plays on tilted phone-shaped screens floating on a backdrop.",
        ["phone", "mobile", "screens", "mockup", "cards", "vertical"],
        [R("count", "Phones", 1, 4, 3, step=1), R("tilt", "Tilt", -35, 35, -15, step=1, unit="°"), R("size", "Phone size", 0.4, 1, 0.72),
         R("spread", "Spacing", 0, 0.5, 0.26), R("float", "Float", 0, 1, 0.4), BG, T.COL("bezel", "Phone colour", "#121212")])
def _phones(_t):
    """Each phone is a rounded box in a turned frame; inside its bezel it shows an upright slice of the picture. Later phones cover earlier ones."""
    X, Y = (u - 0.5) * aspect, v - 0.5
    n = p("count")
    th = deg(p("tilt"))
    hh = p("size") * 0.5
    hw = hh * 9.0 / 19.5
    b = 0.012
    out = Solid(T.pcol("background"))
    for k in range(4):
        off = k - (n - 1.0) * 0.5
        cx = off * p("spread") * 1.3
        cy = off * p("spread") * 0.25 + sin(secs() * 1.6 + k * 1.3) * 0.015 * p("float")
        dx, dy = X - cx, Y - cy
        lx = dx * cos(th) + dy * sin(th)
        ly = -dx * sin(th) + dy * cos(th)
        d = rbox(fabs(lx), fabs(ly), hw, hh, hw * 0.2)
        ds = rbox(fabs(lx), fabs(ly), hw - b, hh - b, (hw - b) * 0.18)
        scr = A(0.5 + lx / (2.0 * (hh - b)) / aspect, 0.5 + ly / (2.0 * (hh - b)))
        face = Cond(lt(ds, 0.0), scr, Solid(T.pcol("bezel")))
        shade = CScale(out, 1.0 - 0.45 * exp(-fmax(d, 0.0) / 0.03) * gt(n, k + 0.5))
        out = CMix(shade, face, edge(d) * gt(n, k + 0.5))
    return out


@effect("scan", "Scan line", "Screen", "A glowing line sweeps across; behind it the picture is tinted or gridded, as if scanned.",
        ["scan", "scanner", "laser", "sweep", "line", "x-ray", "cyber"],
        [EN("dir", "Sweeps", [("down", "Downwards"), ("up", "Upwards"), ("right", "Left to right"), ("left", "Right to left")]),
         R("speed", "Sweeps per second", 0.1, 3, 0.6, step=0.05), T.COL("color", "Colour", "#39f3ff", simple=True), R("width", "Glow", 0.005, 0.1, 0.03, step=0.001),
         EN("trail", "Behind the line", [("tint", "Tinted"), ("grid", "Grid"), ("none", "Unchanged")]), R("amount", "Strength", 0, 1, 0.6)])
def _scan(_t):
    """Position along the sweep axis; a bright core with an exponential glow; the scanned side gets a tint or grid."""
    x = T.Switch("dir", [v, 1.0 - v, u, 1.0 - u])
    pos = fract(secs() * p("speed")) * 1.3 - 0.15
    dd = fabs(x - pos)
    glow = exp(-dd / p("width")) * 0.8 + lt(dd, 0.002) * 0.6
    done = lt(x, pos)
    c = A()
    col = Solid(T.pcol("color"))
    gl_ = lt(fmin(fabs(fract(u * aspect * 12.0) - 0.5), fabs(fract(v * 12.0) - 0.5)), 0.04)
    trail = T.Switch("trail", [CMix(c, tint(c, col), done * p("amount")), CMix(c, col, done * gl_ * p("amount") * 0.6), c])
    return Screen(trail, T.pcol("color"), clamp(glow * p("amount") * 1.4, 0.0, 1.0))


@effect("hologram", "Hologram", "Screen", "A flickering see-through projection: one colour, scanlines and sideways jumps.",
        ["hologram", "projection", "sci-fi", "cyber", "glitch", "scanlines"],
        [T.COL("color", "Colour", "#5ff4ff", simple=True), R("lines", "Lines down the frame", 80, 600, 260, step=1), R("flicker", "Flicker", 0, 1, 0.5),
         R("jump", "Sideways jumps", 0, 1, 0.4), R("see", "See-through", 0, 1, 0.35)], flashing=True)
def _hologram(_t):
    """Luma tinted in the colour, darker between scanlines, some rows jumping sideways, brightness flickering, over a dark see-through backdrop."""
    fr = floor(secs() * 20.0)
    row = floor(v * 30.0)
    jmp = (hash2(row, fr) - 0.5) * 0.04 * p("jump") * gt(hash2(row + 5.0, fr), 0.82)
    c = A(u + jmp, v)
    L = Luma(c)
    ln = 0.7 + 0.3 * smooth(0.0, 0.6, fabs(fract(v * p("lines") - secs() * 3.0) - 0.5) * 2.0)
    fl = 1.0 - p("flicker") * 0.35 * hash2(fr, 3.0)
    h = CScale(Solid(T.pcol("color")), clamp(L * 1.3 * ln * fl, 0.0, 1.0))
    back = CScale(A(), 0.25)
    return CMix(h, Light(back, T.pcol("color"), L * 0.4), p("see") * 0.6)


@effect("resolve", "Resolution steps", "Screen", "The picture jumps between coarse blocks and full detail in steps, like a stream changing quality.",
        ["resolution", "quality", "pixel", "loading", "buffer", "stream", "blocky"],
        [R("steps", "Steps", 2, 6, 4, step=1), R("coarse", "Biggest blocks", 0.02, 0.2, 0.08, step=0.005),
         EN("mode", "Goes", [("sharpen", "Coarse to sharp"), ("coarsen", "Sharp to coarse"), ("pulse", "Back and forth")]), CYCLE])
def _resolve(_t):
    """Stage s of the loop uses blocks of coarse / 2^s; the last stage is the untouched picture."""
    ph = fract(secs() / p("cycle"))
    n = p("steps")
    g = T.Switch("mode", [ph, 1.0 - ph, 1.0 - fabs(ph * 2.0 - 1.0)])
    st = fmin(floor(g * (n + 1.0)), n)
    sz = p("coarse") * pw(0.5, st)
    blocky = A(clamp((floor(u * aspect / sz) + 0.5) * sz / aspect, 0.0, 1.0), clamp((floor(v / sz) + 0.5) * sz, 0.0, 1.0))
    return Cond(lt(st, n - 0.5), blocky, A())


def catalogue():
    out = []
    for item in EFFECTS:
        meta = {k: v for k, v in item.items() if k not in ("build", "builtin")}
        meta["glsl"] = T.glsl(item["id"])
        out.append(meta)
    return {"effects": out}
