"""Clip animations: how a part of the video comes in, goes out, or moves the whole time it's on screen.

They're written in the same small formula language as the transitions (app/transitions.py), with one picture (A) instead
of two, so the editor previews them with the same WebGL shader the export renders with numpy. Outside the moving picture
the frame is black, like the main track of other editors.

Each motion is defined once as "how settled the picture is" (q: 0 = not on screen yet, 1 = in place). The In version
runs q from 0 to 1 over its length, the Out version runs it back from 1 to 0. Combo animations loop over the whole part.
"""

from . import transitions as T
from .transitions import (A, PI, R, EN, POINT, Cond, CAvg, CScale, Channels, Light, Solid, WHITE, aspect, bell, cell,
                          clamp, cos, deg, ease, exp, fabs, floor, fmax, fmin, fract, gt, hash2, hypot, lt, mod, noise1, p,
                          pw, r, sin, smooth, sq, u, v)

ANIMATIONS = []
BLACK = [0.0, 0.0, 0.0]
DIRS = [("left", "From the left"), ("right", "From the right"), ("up", "From above"), ("down", "From below")]


def _register(id_, name, kind, family, desc, tags, dur, params, build, flashing=False):
    flat = []
    for x in params:
        flat.extend(x if isinstance(x, list) else [x])
    item = {"id": id_, "name": name, "kind": kind, "family": family, "description": desc, "purpose": desc, "tags": tags,
            "duration": {"default": dur[0], "min": dur[1], "max": dur[2]}, "params": flat, "eased": False, "perf": "light",
            "flashing": flashing, "builtin": None, "version": 1, "licence": "Original (Waver)", "media": ["video"],
            "algorithm": (build.__doc__ or "").strip(), "build": build}
    ANIMATIONS.append(item)
    T.BY_ID[id_] = item


def motion(slug, name, family, desc_in, desc_out, tags, params=(), dur=(0.5, 0.1, 5.0), flashing=False):
    """Register an In and an Out animation from one function of q (0 = off screen, 1 = in place)."""
    def deco(fn):
        def build_in(_t):
            return fn(ease(r))
        def build_out(_t):
            return fn(ease(1.0 - r))
        build_in.__doc__ = build_out.__doc__ = fn.__doc__
        _register("in_" + slug, name, "in", family, desc_in, tags, dur, list(params), build_in, flashing)
        _register("out_" + slug, name, "out", family, desc_out, tags, dur, list(params), build_out, flashing)
        return fn
    return deco


def combo(slug, name, family, desc, tags, params=()):
    def deco(fn):
        _register("combo_" + slug, name, "combo", family, desc, tags, (1.0, 0.2, 60.0), list(params), fn)
        return fn
    return deco


def placed(dx=0.0, dy=0.0, scale=1.0, rot=0.0, sx=1.0, sy=1.0, pivot=(0.5, 0.5), src=A):
    """The picture moved by (dx, dy) frame widths/heights, scaled about the pivot and rotated (degrees, clockwise);
    black where it doesn't cover the frame."""
    px, py = pivot
    x, y = (u - px - dx) * aspect, v - py - dy
    a = -deg(rot)
    c, s = cos(a), sin(a)
    x, y = x * c - y * s, x * s + y * c
    uu, vv = x / (scale * sx) / aspect + px, y / (scale * sy) + py
    inside = gt(uu, 0.0) * lt(uu, 1.0) * gt(vv, 0.0) * lt(vv, 1.0)
    return Cond(inside, src(uu, vv), Solid(BLACK))


def dir_xy(name="direction"):
    """Where the picture starts for a From-the-left/right/above/below setting (in frame units)."""
    return T.Switch(name, [-1.0, 1.0, 0.0, 0.0]), T.Switch(name, [0.0, 0.0, -1.0, 1.0])


# ------------------------------------------------------------------------------------------------ in / out
@motion("fade", "Fade", "Basic", "Fades up from black.", "Fades down to black.", ["fade", "black", "soft"])
def _fade(q):
    """Brightness scaled by q."""
    return CScale(A(), q)


@motion("zoomin", "Zoom in", "Basic", "Grows from small into place.", "Shrinks away to nothing.", ["zoom", "grow", "scale"],
        [R("from", "Start size", 0, 0.95, 0.6)])
def _zoomin(q):
    """Scale from the start size to 1, faded in over the first part."""
    return CScale(placed(scale=fmax(p("from") + (1.0 - p("from")) * q, 0.001)), clamp(q * 2.5, 0.0, 1.0))


@motion("zoomout", "Zoom out", "Basic", "Starts close up and pulls back into place.", "Pushes in close and fades.", ["zoom", "pull back", "scale"],
        [R("from", "Start size", 1.05, 3, 1.5, step=0.05)])
def _zoomout(q):
    """Scale from the start size down to 1, faded in over the first part."""
    return CScale(placed(scale=p("from") + (1.0 - p("from")) * q), clamp(q * 2.5, 0.0, 1.0))


@motion("slide", "Slide", "Basic", "Slides in from a side.", "Slides out to a side.", ["slide", "move", "enter", "push"],
        [EN("direction", "Direction", DIRS), R("distance", "Distance", 0.1, 1, 1, simple=False)])
def _slide(q):
    """Translation from the chosen side, distance times (1 - q)."""
    dx, dy = dir_xy()
    k = p("distance") * (1.0 - q)
    return placed(dx=dx * k, dy=dy * k)


@motion("drop", "Drop", "Bounce", "Falls in from above and bounces to rest.", "Jumps and falls away downwards.", ["drop", "fall", "bounce"],
        [R("bounce", "Bounce", 0, 1, 0.6)])
def _drop(q):
    """A falling motion with damped bounces: height = (1 - q)^2 minus a decaying |sin| bounce."""
    b = p("bounce")
    fallen = clamp(q * 1.6, 0.0, 1.0)
    h = sq(1.0 - fallen) + b * 0.18 * fabs(sin((q - 0.625) * PI * 3.2)) * exp(-(q - 0.625) * 4.0) * gt(q, 0.625) * (1.0 - q) * 2.6
    return placed(dy=-h)


@motion("rise", "Rise", "Bounce", "Rises from below, overshoots a little and settles.", "Dips, then drops out of the bottom.", ["rise", "up", "spring"],
        [R("overshoot", "Overshoot", 0, 1, 0.5)])
def _rise(q):
    """Back-easing from below: y = 1 - q - overshoot * sin(pi q) * q."""
    return placed(dy=(1.0 - q) - p("overshoot") * 0.12 * sin(PI * q) * q)


@motion("spin", "Spin", "Rotate", "Spins in while growing.", "Spins away while shrinking.", ["spin", "rotate", "twirl"],
        [R("turns", "Turn", -720, 720, -180, step=15, unit="°"), R("from", "Start size", 0, 1, 0.2)])
def _spin(q):
    """Rotation by turns * (1 - q) and scale from the start size, faded in quickly."""
    s = fmax(p("from") + (1.0 - p("from")) * q, 0.001)
    return CScale(placed(scale=s, rot=p("turns") * (1.0 - q)), clamp(q * 3.0, 0.0, 1.0))


@motion("pop", "Pop", "Bounce", "Pops up past full size and settles.", "Swells, then pops out.", ["pop", "bounce", "scale", "spring"],
        [R("overshoot", "Overshoot", 0, 0.5, 0.15)])
def _pop(q):
    """Scale 0 -> 1 + overshoot -> 1 (sine bump on a linear ramp)."""
    s = fmax(q + p("overshoot") * sin(PI * q) * q * 1.6, 0.001)
    return CScale(placed(scale=s), clamp(q * 4.0, 0.0, 1.0))


@motion("swing", "Swing", "Rotate", "Swings down from the top edge like a hinged sign.", "Swings up and away from the top edge.", ["swing", "hinge", "pendulum", "sign"],
        [R("angle", "Angle", 10, 120, 60, step=1, unit="°")])
def _swing(q):
    """Rotation about the top centre that decays like a damped pendulum."""
    a = p("angle") * (1.0 - q) * cos(q * PI * 2.5) * exp(-q * 1.5)
    return CScale(placed(rot=a, pivot=(0.5, 0.0)), clamp(q * 3.0, 0.0, 1.0))


@motion("blur", "Blur", "Soft", "Comes into focus from a blur.", "Blurs away to black.", ["blur", "focus", "soft", "dream"],
        [R("amount", "Blur", 0.005, 0.08, 0.03, step=0.005)])
def _blur(q):
    """A 9-tap box of offsets whose spread shrinks to nothing, with a fade."""
    k = p("amount") * (1.0 - q)
    taps = [A(u + i * k, v + j * k * aspect) for i in (-1.0, 0.0, 1.0) for j in (-1.0, 0.0, 1.0)]
    return CScale(CAvg(taps), clamp(q * 1.5, 0.0, 1.0))


@motion("flicker", "Flicker", "Flash", "Flickers on like a faulty light.", "Flickers off.", ["flicker", "strobe", "blink", "light"],
        [R("rate", "Flickers", 2, 20, 8, step=1)], flashing=True)
def _flicker(q):
    """On/off steps whose on-time grows with q (random per step), fully on at the end."""
    n = p("rate")
    k = cell(q * n)
    on = lt(hash2(k, 17.0), q * 1.2) * lt(q, 0.999) + gt(q, 0.999)
    return CScale(A(), clamp(on, 0.0, 1.0))


@motion("glitch", "Glitch", "Glitch", "Glitches in with colour splits and torn rows.", "Glitches out.", ["glitch", "rgb", "digital", "tear"],
        [R("amount", "Strength", 0, 1, 0.7), T.SEED], flashing=True)
def _glitch(q):
    """Row jitter and a red/blue offset that shrink to nothing; random rows stay dark until late."""
    k = p("amount") * (1.0 - q)
    sd = p("seed")
    fr = floor(r * 24.0)
    row = cell(v * 18.0)
    jit = (hash2(row + sd, fr) - 0.5) * 0.15 * k * gt(hash2(row + 9.0, fr + sd), 0.5)
    off = 0.025 * k
    c = Channels(A(u + jit + off, v), A(u + jit, v), A(u + jit - off, v))
    vis = gt(q * 1.3, hash2(row + 31.0, sd))
    return CScale(c, vis)


@motion("wipe", "Wipe", "Reveal", "Is uncovered from one side.", "Is covered towards one side.", ["wipe", "reveal", "uncover"],
        [EN("direction", "From", DIRS), R("feather", "Feather", 0.001, 0.3, 0.05, simple=False)])
def _wipe(q):
    """A straight edge moving across; the picture shows behind it."""
    dx, dy = dir_xy()
    pos = Cond(lt(dx, -0.5), u, Cond(gt(dx, 0.5), 1.0 - u, Cond(lt(dy, -0.5), v, 1.0 - v)))
    f = p("feather")
    return CScale(A(), clamp((q * (1.0 + f) - pos) / f, 0.0, 1.0))


@motion("iris", "Circle", "Reveal", "Opens out of a circle in the middle.", "Closes into a circle.", ["circle", "iris", "reveal", "spotlight"],
        [*POINT("focus", "Centre"), R("feather", "Feather", 0.002, 0.3, 0.02, simple=False)])
def _iris(q):
    """A circle about the centre whose radius grows to reach the farthest corner."""
    fx, fy = p("focus_x"), p("focus_y")
    d = hypot((u - fx) * aspect, v - fy)
    f = p("feather")
    mx = T.far(fx, fy) + f
    return CScale(A(), clamp((q * mx - d) / f, 0.0, 1.0))


@motion("blinds", "Blinds", "Reveal", "Opens through slats.", "Closes behind slats.", ["blinds", "slats", "shutter", "stripes"],
        [R("count", "Slats", 2, 30, 8, step=1), EN("orientation", "Slats run", [("vertical", "Up and down"), ("horizontal", "Across")])])
def _blinds(q):
    """Each slat opens from its middle."""
    c = T.Switch("orientation", [u, v])
    f = fract(c * p("count"))
    return CScale(A(), clamp((q * 0.54 - fabs(f - 0.5)) / 0.04, 0.0, 1.0))


@motion("pixel", "Pixelate", "Glitch", "Sharpens out of big blocks.", "Breaks up into big blocks.", ["pixel", "mosaic", "blocks", "8-bit"],
        [R("size", "Block size", 0.01, 0.2, 0.08, step=0.005)])
def _pixel(q):
    """Sampling snapped to a grid whose cell shrinks to one pixel; faded in."""
    s = fmax(p("size") * sq(1.0 - q), 0.0005)
    uu, vv = (floor(u * aspect / s) + 0.5) * s / aspect, (floor(v / s) + 0.5) * s
    return CScale(Cond(gt(q, 0.995), A(), A(clamp(uu, 0.0, 1.0), clamp(vv, 0.0, 1.0))), clamp(q * 2.0, 0.0, 1.0))


@motion("flip", "Flip", "3D", "Turns in on a vertical axis like a card.", "Turns away on a vertical axis.", ["flip", "3d", "card", "turn"],
        [EN("axis", "Turns about", [("vertical", "Vertical axis"), ("horizontal", "Horizontal axis")]), R("perspective", "Perspective", 0.5, 4, 1.8, step=0.1, simple=False)])
def _flip(q):
    """Inverse perspective of the picture rotated (1 - q) * 90° about its middle."""
    th = (1.0 - q) * PI * 0.5
    D = p("perspective")
    vert = T.Switch("axis", [1.0, 0.0])
    a_ = vert * (u - 0.5) * aspect + (1.0 - vert) * (v - 0.5)      # across the turning axis
    b_ = vert * (v - 0.5) + (1.0 - vert) * (u - 0.5) * aspect      # along it
    den = D * cos(th) - a_ * sin(th)
    X = a_ * D / fmax(den, 0.0001)
    Y = b_ * (D + X * sin(th)) / D
    uu = vert * (X / aspect + 0.5) + (1.0 - vert) * (Y / aspect + 0.5)
    vv = vert * (Y + 0.5) + (1.0 - vert) * (X + 0.5)
    ok = gt(den, 0.0) * gt(uu, 0.0) * lt(uu, 1.0) * gt(vv, 0.0) * lt(vv, 1.0)
    return Cond(ok, CScale(A(uu, vv), 0.55 + 0.45 * q), Solid(BLACK))


@motion("squash", "Stretch", "Bounce", "Stretches out of a thin line and springs into shape.", "Squashes into a line.", ["stretch", "squash", "spring", "elastic"],
        [EN("axis", "Stretches", [("across", "Across"), ("updown", "Up and down")])])
def _squash(q):
    """One axis scales 0 -> 1 with a springy overshoot; the other overshoots the opposite way a little."""
    spring = q + 0.25 * sin(PI * q * 2.0) * (1.0 - q) * 1.3
    other = 1.0 - 0.12 * sin(PI * q) * (1.0 - q)
    across = T.Switch("axis", [1.0, 0.0])
    sx = across * spring + (1.0 - across) * other
    sy = (1.0 - across) * spring + across * other
    return placed(sx=fmax(sx, 0.001), sy=fmax(sy, 0.001))


# ------------------------------------------------------------------------------------------------ combo (the whole part)
@combo("pendulum", "Pendulum", "Rotate", "Swings from the top edge for as long as the part lasts.", ["pendulum", "swing", "sway", "loop"],
       [R("angle", "Angle", 2, 30, 8, step=0.5, unit="°"), R("speed", "Swings", 0.5, 10, 2, step=0.5)])
def _pendulum(_t):
    """Rotation about a point above the top centre, a sine of the part's progress."""
    a = p("angle") * sin(r * PI * 2.0 * p("speed"))
    return placed(rot=a, pivot=(0.5, -0.2), scale=1.0 + p("angle") * 0.012)


@combo("rock", "Rocking boat", "Rotate", "Rocks and bobs like a boat.", ["rock", "boat", "sway", "bob", "loop"],
       [R("angle", "Angle", 1, 15, 5, step=0.5, unit="°"), R("speed", "Rocks", 0.5, 10, 2, step=0.5)])
def _rock(_t):
    """Rotation about the bottom centre and a bob up and down, a quarter-cycle apart."""
    ph = r * PI * 2.0 * p("speed")
    return placed(rot=p("angle") * sin(ph), dy=0.02 * cos(ph), pivot=(0.5, 1.1), scale=1.06 + p("angle") * 0.02)


@combo("pulse", "Pulse", "Bounce", "Breathes in and out to a steady beat.", ["pulse", "beat", "breathe", "zoom", "loop"],
       [R("amount", "Amount", 0.01, 0.3, 0.06, step=0.01), R("speed", "Beats", 0.5, 20, 4, step=0.5)])
def _pulse(_t):
    """Scale 1 + amount * a sharp beat curve (|sin|^4) repeated over the part."""
    beat = pw(fabs(sin(r * PI * p("speed"))), 4.0)
    return placed(scale=1.0 + p("amount") * beat)


@combo("shake", "Shake", "Shake", "A constant handheld shake.", ["shake", "handheld", "earthquake", "loop"],
       [R("amount", "Amount", 0.002, 0.05, 0.012, step=0.001), R("speed", "Speed", 1, 30, 10, step=0.5), T.SEED])
def _shake(_t):
    """Smooth noise offsets in x and y, zoomed in slightly to hide the edges."""
    k = p("amount")
    t_ = r * p("speed") * 6.0 + p("seed") * 13.0
    return placed(dx=(noise1(t_) - 0.5) * 2.0 * k, dy=(noise1(t_ + 57.0) - 0.5) * 2.0 * k, scale=1.0 + k * 3.0)


@combo("sway", "Sway", "Move", "Drifts gently from side to side.", ["sway", "drift", "float", "loop"],
       [R("amount", "Amount", 0.005, 0.1, 0.025, step=0.005), R("speed", "Sways", 0.5, 10, 1.5, step=0.5)])
def _sway(_t):
    """Horizontal sine drift with a slight tilt, zoomed in to hide the edges."""
    ph = r * PI * 2.0 * p("speed")
    return placed(dx=p("amount") * sin(ph), rot=p("amount") * 30.0 * sin(ph + 0.6), scale=1.0 + p("amount") * 4.0)


def catalogue():
    """Everything the editor needs: metadata, parameters and the preview shader of every animation."""
    out = []
    for item in ANIMATIONS:
        meta = {k: v for k, v in item.items() if k not in ("build", "builtin")}
        meta["glsl"] = T.glsl(item["id"])
        out.append(meta)
    return {"animations": out, "kinds": ["in", "out", "combo"]}
