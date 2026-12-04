"""Video effects: looks and motion laid over a stretch of the edit (CapCut's effect track).

Written in the transition formula language with one picture (A). r runs 0..1 across the effect's stretch and the
hidden "len" parameter is that stretch's length in seconds, so effects can beat at a steady rate. The editor draws
them with WebGL and the export renders the same formulas with numpy on the edit's frames.
"""

from . import transitions as T
from .transitions import (A, PI, R, EN, Cond, CAvg, CScale, Channels, Light, Screen, Solid, Luma, WHITE, aspect, cell, clamp,
                          cos, exp, fabs, floor, fmax, fmin, fract, gt, hash2, hypot, lt, mirror, mod, noise1, noise2, p, pw, r,
                          sin, smooth, sq, u, v)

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


def catalogue():
    out = []
    for item in EFFECTS:
        meta = {k: v for k, v in item.items() if k not in ("build", "builtin")}
        meta["glsl"] = T.glsl(item["id"])
        out.append(meta)
    return {"effects": out}
