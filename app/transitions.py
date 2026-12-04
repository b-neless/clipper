"""Transitions, written once and run two ways.

Each transition is a small formula that gives the colour of one pixel from the outgoing picture A, the incoming
picture B, the pixel's position (u, v: 0..1 from the top left of the frame) and the progress (0..1). The same
formula becomes:

- a GLSL shader for the editor preview (WebGL 2; A and B are the two video frames, sampled bilinearly), and
- a numpy program for export, which renders the transition's frames (also bilinear, also in RGB) into a short
  lossless clip that the export joins between the untouched parts.

So preview and export run the same maths; tests/transitions_test.py renders both and compares them. Parameters are
uniforms in GLSL (sliders update live) and plain numbers in numpy. Sampling outside the frame clamps to the edge in
both. Export converts Y'CbCr <-> RGB with BT.709 (limited range) both ways, so untouched pixels round-trip exactly.

FFmpeg's own per-pixel expressions (xfade's custom transition) were measured first and rejected: they can't reuse
shared sub-results, so a film burn took minutes for under a second of 180p video.
"""

import math
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

try:
    import numpy as np
except ImportError:  # the editor still works; transitions export as plain cuts
    np = None

KR, KB = 0.2126, 0.0722
KG = 1 - KR - KB


def hex_rgb(h):
    h = str(h or "#000000").lstrip("#")
    if len(h) != 6:
        h = "000000"
    try:
        return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except ValueError:
        return [0.0, 0.0, 0.0]


# ------------------------------------------------------------------------------------------------ expression nodes
def _gl(v):
    s = f"{float(v):.6f}".rstrip("0")
    s = s + "0" if s.endswith(".") else s
    return f"({s})" if s.startswith("-") else s


def E(x):
    return x if isinstance(x, Node) else Const(float(x))


def _isnum(x):
    return isinstance(x, (float, int)) and not isinstance(x, bool)


class Node:
    colour = False
    _deps = None

    def kids(self):
        vals = [v for k, v in list(vars(self).items()) if k != "_deps"]
        return [x for x in vals if isinstance(x, Node)] + [x for l in vals if isinstance(l, list) for x in l if isinstance(x, Node)]

    def warm(self, seen=None):
        """Work out every node's dependencies before frames are rendered on several threads."""
        seen = set() if seen is None else seen
        if id(self) in seen:
            return
        seen.add(id(self))
        for k in self.kids():
            k.warm(seen)
        self.deps

    @property
    def deps(self):
        """Which pixel coordinates this depends on: a subset of {"x", "y"}."""
        if self._deps is None:
            self._deps = frozenset().union(*[k.deps for k in self.kids()]) if self.kids() else frozenset()
        return self._deps

    def __add__(s, o): return Bin("+", s, E(o))
    def __radd__(s, o): return Bin("+", E(o), s)
    def __sub__(s, o): return Bin("-", s, E(o))
    def __rsub__(s, o): return Bin("-", E(o), s)
    def __mul__(s, o): return Bin("*", s, E(o))
    def __rmul__(s, o): return Bin("*", E(o), s)
    def __truediv__(s, o): return Bin("/", s, E(o))
    def __rtruediv__(s, o): return Bin("/", E(o), s)
    def __neg__(s): return Bin("-", Const(0.0), s)

    def gl(self):
        raise NotImplementedError

    def np(self, ev):
        """Evaluate once per frame (shared nodes are cached): a float, an (h, w) array or an (h, w, 3) colour."""
        key = id(self)
        if key not in ev.cache:
            ev.cache[key] = self._np(ev)
        return ev.cache[key]


class Const(Node):
    def __init__(self, v): self.v = float(v)
    def gl(self): return _gl(self.v)
    def _np(self, ev): return self.v


class Var(Node):
    GL = {"u": "uv.x", "v": "uv.y", "r": "prog", "a": "(res.x/res.y)", "W": "res.x", "H": "res.y"}

    def __init__(self, name):
        self.name = name
        self._deps = frozenset({"u": "x", "v": "y"}.get(name, "")) - {""}

    def gl(self): return self.GL[self.name]
    def _np(self, ev): return ev.var(self.name)


class Param(Node):
    def __init__(self, name, comp=None): self.name, self.comp = name, comp
    def gl(self): return f"p_{self.name}" + (f".{'rgb'[self.comp]}" if self.comp is not None else "")

    def _np(self, ev):
        v = ev.params[self.name]
        return float(hex_rgb(v)[self.comp] if self.comp is not None else v)


class Bin(Node):
    def __init__(self, op, a, b): self.op, self.a, self.b = op, a, b
    def gl(self): return f"({self.a.gl()}{self.op}{self.b.gl()})"

    def _np(self, ev):
        a, b = self.a.np(ev), self.b.np(ev)
        op = self.op
        if op == "+": return a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if _isnum(b) and b == 0:
            return 0.0
        return a / b


def _smooth(e0, e1, x):
    t = (x - e0) / (e1 - e0)
    if _isnum(t):
        return 0.5 - 0.5 * math.cos(math.pi * min(max(t, 0.0), 1.0))
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(t, 0.0, 1.0))


def _perm(x):
    return (34.0 * x + 1.0) * x % 289.0 if _isnum(x) else np.mod((34.0 * x + 1.0) * x, 289.0)


# name: (GLSL, scalar Python, numpy)
FNS = {
    "sin": ("sin({0})", math.sin, lambda x: np.sin(x)), "cos": ("cos({0})", math.cos, lambda x: np.cos(x)),
    "abs": ("abs({0})", abs, lambda x: np.abs(x)), "floor": ("floor({0})", math.floor, lambda x: np.floor(x)),
    "sqrt": ("sqrt(max({0},0.0))", lambda x: math.sqrt(max(x, 0)), lambda x: np.sqrt(np.maximum(x, 0))),
    "exp": ("exp({0})", lambda x: math.exp(min(x, 700)), lambda x: np.exp(np.minimum(x, 80))),
    "fract": ("fract({0})", lambda x: x - math.floor(x), lambda x: x - np.floor(x)),
    "min": ("min({0},{1})", min, lambda a, b: np.minimum(a, b)), "max": ("max({0},{1})", max, lambda a, b: np.maximum(a, b)),
    "clamp": ("clamp({0},{1},{2})", lambda x, a, b: min(max(x, a), b), lambda x, a, b: np.clip(x, a, b)),
    "mix": ("mix({0},{1},{2})", lambda a, b, w: a + (b - a) * w, lambda a, b, w: a + (b - a) * w),
    "pow": ("pow(max({0},0.0),{1})", lambda a, b: max(a, 0) ** b, lambda a, b: np.power(np.maximum(a, 0), b)),
    "atan2": ("atan({0},{1})", math.atan2, lambda y, x: np.arctan2(y, x)),
    "hypot": ("length(vec2({0},{1}))", math.hypot, lambda x, y: np.hypot(x, y)),
    "mod": ("mod({0},{1})", lambda x, y: x - y * math.floor(x / y), lambda x, y: np.mod(x, y)),
    "lt": ("float({0}<{1})", lambda a, b: float(a < b), lambda a, b: np.less(a, b).astype(np.float32)),
    "gt": ("float({0}>{1})", lambda a, b: float(a > b), lambda a, b: np.greater(a, b).astype(np.float32)),
    "smooth": ("smoothc({0},{1},{2})", _smooth, _smooth),
    "perm": ("perm({0})", _perm, _perm),
}


class Fn(Node):
    def __init__(self, name, *args): self.name, self.args = name, [E(a) for a in args]
    def gl(self): return FNS[self.name][0].format(*[a.gl() for a in self.args])

    def _np(self, ev):
        vals = [a.np(ev) for a in self.args]
        if all(_isnum(x) for x in vals):
            return float(FNS[self.name][1](*vals))
        return FNS[self.name][2](*vals)


def _wt(x):
    """A per-pixel weight shaped to scale an (h, w, 3) colour."""
    return x[..., None] if isinstance(x, np.ndarray) and x.ndim == 2 else x


class Cond(Node):
    """if c > 0.5 then a else b (scalar or colour). When c is the same for the whole frame only one branch runs."""

    def __init__(self, c, a, b):
        self.c, self.a, self.b = E(c), E(a), E(b)
        self.colour = self.a.colour

    def gl(self): return f"({self.c.gl()}>0.5?{self.a.gl()}:{self.b.gl()})"

    def _np(self, ev):
        c = self.c.np(ev)
        if _isnum(c):
            return (self.a if c > 0.5 else self.b).np(ev)
        a, b = self.a.np(ev), self.b.np(ev)
        return np.where((_wt(c) if self.colour else c) > 0.5, a, b)


class Switch(Node):
    """Pick by an enum parameter: one branch in numpy, a uniform comparison in GLSL."""

    def __init__(self, name, cases):
        self.name, self.cases = name, [E(c) for c in cases]
        self.colour = self.cases[0].colour

    def gl(self):
        out = self.cases[-1].gl()
        for i in range(len(self.cases) - 2, -1, -1):
            out = f"(p_{self.name}<{i}.5?{self.cases[i].gl()}:{out})"
        return out

    def _np(self, ev):
        i = int(round(float(ev.params[self.name])))
        return self.cases[min(max(i, 0), len(self.cases) - 1)].np(ev)


# ---- colours (GLSL: vec3 RGB 0..1; numpy: (h, w, 3) float32)
class Colour(Node):
    colour = True


class Sample(Colour):
    def __init__(self, src, u, v): self.src, self.u, self.v = src, E(u), E(v)
    def gl(self): return f"smp{self.src}(vec2({self.u.gl()},{self.v.gl()}))"

    def _np(self, ev):
        if isinstance(self.u, Var) and self.u.name == "u" and isinstance(self.v, Var) and self.v.name == "v":
            return ev.rows(self.src)  # this very pixel: no resampling
        if self.u.deps <= {"x"} and self.v.deps <= {"y"}:  # columns move together and rows move together
            return ev.sample_sep(self.src, ev.line(self.u, "x"), ev.line(self.v, "y"))
        return ev.sample(self.src, self.u.np(ev), self.v.np(ev))


class Solid(Colour):
    def __init__(self, rgb): self.rgb = [E(c) for c in rgb]
    def gl(self): return "vec3(" + ",".join(c.gl() for c in self.rgb) + ")"
    def _np(self, ev):
        vals = [c.np(ev) for c in self.rgb]
        if all(_isnum(x) for x in vals):
            return np.array(vals, dtype=np.float32)
        return np.stack(np.broadcast_arrays(*[np.asarray(x, dtype=np.float32) for x in vals]), axis=-1)  # a colour per pixel


class CMix(Colour):
    def __init__(self, a, b, w): self.a, self.b, self.w = a, b, E(w)
    def gl(self): return f"mix({self.a.gl()},{self.b.gl()},{self.w.gl()})"

    def _np(self, ev):
        w = self.w.np(ev)
        if _isnum(w) and w <= 0: return self.a.np(ev)
        if _isnum(w) and w >= 1: return self.b.np(ev)
        a, b = self.a.np(ev), self.b.np(ev)
        return a + (b - a) * _wt(w)


class CAvg(Colour):
    def __init__(self, cs): self.cs = cs
    def gl(self): return "((" + "+".join(c.gl() for c in self.cs) + f")/{_gl(len(self.cs))})"

    def _np(self, ev):
        out = self.cs[0].np(ev).copy()
        for c in self.cs[1:]:
            out += c.np(ev)
        return out * (1.0 / len(self.cs))


class CScale(Colour):
    """Multiply the RGB values (k > 1 brightens, k < 1 darkens towards black)."""

    def __init__(self, c, k): self.c, self.k = c, E(k)
    def gl(self): return f"({self.c.gl()}*{self.k.gl()})"
    def _np(self, ev): return self.c.np(ev) * _wt(self.k.np(ev))


class Light(Colour):
    """Add light: c + rgb * k (additive, like a screen glow)."""

    def __init__(self, c, rgb, k): self.c, self.rgb, self.k = c, [E(x) for x in rgb], E(k)
    def gl(self): return f"({self.c.gl()}+vec3({','.join(x.gl() for x in self.rgb)})*{self.k.gl()})"

    def _np(self, ev):
        k = self.k.np(ev)
        if _isnum(k) and k == 0:
            return self.c.np(ev)
        rgb = np.array([x.np(ev) for x in self.rgb], dtype=np.float32)
        return self.c.np(ev) + rgb * _wt(k)


class Screen(Colour):
    """Screen blend a light colour: c + (1 - c) * rgb * k. Brightens without blowing out to white."""

    def __init__(self, c, rgb, k): self.c, self.rgb, self.k = c, [E(x) for x in rgb], E(k)
    def gl(self): return f"(({self.c.gl()})+(1.0-({self.c.gl()}))*vec3({','.join(x.gl() for x in self.rgb)})*{self.k.gl()})"

    def _np(self, ev):
        k = self.k.np(ev)
        if _isnum(k) and k == 0:
            return self.c.np(ev)
        c = self.c.np(ev)
        rgb = np.array([x.np(ev) for x in self.rgb], dtype=np.float32)
        return c + (1.0 - c) * rgb * _wt(k)


class Luma(Node):
    def __init__(self, c): self.c = c
    def gl(self): return f"dot({self.c.gl()},vec3({_gl(KR)},{_gl(KG)},{_gl(KB)}))"

    def _np(self, ev):
        c = self.c.np(ev)
        return c[..., 0] * KR + c[..., 1] * KG + c[..., 2] * KB


class Channels(Colour):
    """Red from one picture, green from another, blue from a third (for RGB splits)."""

    def __init__(self, r, g, b): self.r, self.g, self.b = r, g, b
    def gl(self): return f"vec3(({self.r.gl()}).r,({self.g.gl()}).g,({self.b.gl()}).b)"
    def _np(self, ev): return np.stack([self.r.np(ev)[..., 0], self.g.np(ev)[..., 1], self.b.np(ev)[..., 2]], axis=-1)


# ------------------------------------------------------------------------------------------------ helpers for formulas
PI = math.pi
u, v, r, aspect = Var("u"), Var("v"), Var("r"), Var("a")


def fn(name):
    return lambda *a: Fn(name, *a)


sin, cos, fabs, floor, sqrt, exp = fn("sin"), fn("cos"), fn("abs"), fn("floor"), fn("sqrt"), fn("exp")
fract, fmin, fmax, clamp, mix, pw = fn("fract"), fn("min"), fn("max"), fn("clamp"), fn("mix"), fn("pow")
atan2, hypot, mod, lt, gt, smooth = fn("atan2"), fn("hypot"), fn("mod"), fn("lt"), fn("gt"), fn("smooth")
WHITE = [1.0, 1.0, 1.0]


def A(uu=u, vv=v): return Sample("A", uu, vv)
def B(uu=u, vv=v): return Sample("B", uu, vv)
def p(name): return Param(name)
def pcol(name): return [Param(name, i) for i in range(3)]
def sq(x): return x * x                                             # (pow() clamps negative bases)
def bell(x=r): return sin(x * PI)                                   # 0 at the ends, 1 in the middle
def tri(x=r): return fmax(0.0, 1.0 - fabs(x - 0.5) * 2.0)           # 0 at the ends, 1 at the cut
def cell(x): return floor(x + 0.0001)                              # which band/tile (kept off exact edges)
def mirror(z): return 1.0 - fabs(1.0 - mod(z, 2.0))                 # reflect beyond the edges
def hash2(i, j): return mod(Fn("perm", Fn("perm", mod(i, 289.0)) + mod(j, 289.0)), 289.0) / 289.0
def deg(x): return x * (PI / 180.0)


def noise1(x):
    i = floor(x)
    f = fract(x)
    return mix(Fn("perm", mod(i, 289.0)) / 289.0, Fn("perm", mod(i + 1.0, 289.0)) / 289.0, smooth(0.0, 1.0, f))


def noise2(x, y):
    ix, iy, fx, fy = floor(x), floor(y), fract(x), fract(y)
    wx, wy = smooth(0.0, 1.0, fx), smooth(0.0, 1.0, fy)
    return mix(mix(hash2(ix, iy), hash2(ix + 1.0, iy), wx), mix(hash2(ix, iy + 1.0), hash2(ix + 1.0, iy + 1.0), wx), wy)


EASES = [("linear", "Linear"), ("smooth", "Smooth"), ("in", "Speed up"), ("out", "Slow down"), ("sharp", "Sharp")]


def ease(x):
    return Switch("ease", [x,
                           Cond(lt(x, 0.5), x * x * x * 4.0, 1.0 - pw(2.0 - 2.0 * x, 3.0) / 2.0),
                           x * x * x,
                           1.0 - pw(1.0 - x, 3.0),
                           Cond(lt(x, 0.5), pw(x, 5.0) * 16.0, 1.0 - pw(2.0 - 2.0 * x, 5.0) / 2.0)])


def along(angle_param):
    """Position across the frame along a direction (0 at the start edge, 1 at the far edge), and the cross axis."""
    th = deg(p(angle_param))
    c, s = cos(th), sin(th)
    x, y = (u - 0.5) * aspect, v - 0.5
    ext = fabs(c) * aspect + fabs(s)
    return (x * c + y * s) / ext + 0.5, (-x * s + y * c), c, s


def dirvec(name):
    """Content motion for a left/right/up/down parameter."""
    return Switch(name, [-1.0, 1.0, 0.0, 0.0]), Switch(name, [0.0, 0.0, -1.0, 1.0])


def focus(prefix="focus"):
    return p(prefix + "_x"), p(prefix + "_y")


def far(fx, fy):
    """Distance from a point to the farthest corner, in frame-height units."""
    return hypot(fmax(fx, 1.0 - fx) * aspect, fmax(fy, 1.0 - fy))


# ------------------------------------------------------------------------------------------------ the catalogue
DIRS = [("left", "Left"), ("right", "Right"), ("up", "Up"), ("down", "Down")]
CATALOGUE = []


def R(id_, name, lo, hi, default, step=0.01, simple=True, unit=""):
    return {"id": id_, "name": name, "kind": "range", "min": lo, "max": hi, "step": step, "default": default,
            "simple": simple, "unit": unit}


def EN(id_, name, options, default=0, simple=True):
    return {"id": id_, "name": name, "kind": "enum", "options": [list(o) for o in options], "default": default, "simple": simple}


def COL(id_, name, default, simple=False):
    return {"id": id_, "name": name, "kind": "color", "default": default, "simple": simple}


def POINT(prefix, name, simple=False):
    return [R(prefix + "_x", name + " (left to right)", 0, 1, 0.5, simple=simple),
            R(prefix + "_y", name + " (top to bottom)", 0, 1, 0.5, simple=simple)]


SEED = R("seed", "Variation", 0, 99, 7, step=1, simple=False)


def transition(id_, name, family, desc, purpose, tags, dur, params=(), eased=True, perf="light", flashing=False,
               builtin=None):
    """dur = (default, min, max) in seconds."""
    def deco(build):
        flat = []
        for x in params:
            flat.extend(x if isinstance(x, list) else [x])
        CATALOGUE.append({
            "id": id_, "name": name, "family": family, "description": desc, "purpose": purpose, "tags": tags,
            "duration": {"default": dur[0], "min": dur[1], "max": dur[2]},
            "params": flat, "eased": eased, "perf": perf, "flashing": flashing, "builtin": builtin,
            "version": 1, "licence": "Original (Waver)", "media": ["video", "image"],
            "algorithm": (build.__doc__ or "").strip(), "build": build})
        return build
    return deco


@transition("dissolve", "Dissolve", "Basic", "A clean crossfade from one shot to the next.",
            "The everyday transition: soft, invisible, works on anything.", ["crossfade", "fade", "smooth", "soft", "blend"],
            (0.6, 0.1, 3.0), builtin={"ease": 0, "name": "fade"})
def _dissolve(t):
    """Linear blend of A and B by eased progress."""
    return CMix(A(), B(), t)


@transition("dip", "Dip to colour", "Basic", "Fades out to a colour, holds, then fades in.",
            "Marks a change of scene or time; black for drama, white for a flash of memory.",
            ["fade to black", "fade through white", "blackout", "colour fade"], (0.8, 0.2, 3.0),
            [COL("color", "Colour", "#000000", simple=True), R("hold", "Hold", 0, 0.6, 0.1)])
def _dip(t):
    """Two eased fades meeting at a solid colour, with an adjustable hold in the middle."""
    e = (1.0 - p("hold")) / 2.0
    c = Solid(pcol("color"))
    first = CMix(A(), c, ease(clamp(r / e, 0.0, 1.0)))
    second = CMix(c, B(), ease(clamp((r - (1.0 - e)) / e, 0.0, 1.0)))
    return Cond(lt(r, 0.5), first, second)


@transition("luma", "Luminance dissolve", "Cinematic", "The next shot appears through the bright parts first (or the dark parts).",
            "A filmic dissolve that follows the light in the picture instead of fading everything at once.",
            ["luma", "light dissolve", "threshold", "burn through", "cinematic"], (1.0, 0.3, 3.0),
            [EN("mode", "Order", [("bright", "Bright first"), ("dark", "Dark first")]), R("soft", "Softness", 0.02, 0.6, 0.18)])
def _luma(t):
    """Per-pixel threshold on the outgoing picture's luma, with a soft feathered edge."""
    key = Switch("mode", [1.0 - Luma(A()), Luma(A())])
    s = p("soft")
    return CMix(A(), B(), clamp((t * (1.0 + s) - key) / s, 0.0, 1.0))


@transition("dream", "Dream dissolve", "Cinematic", "A soft-focus crossfade with a gentle bloom on the highlights.",
            "Flashbacks, calm moments, music edits: softer and warmer than a plain dissolve.",
            ["dreamy", "soft focus", "bloom", "glow", "memory", "flashback"], (1.0, 0.4, 3.0),
            [R("blur", "Softness", 0, 0.03, 0.012, step=0.001), R("glow", "Glow", 0, 1, 0.5), COL("tint", "Glow colour", "#dce8ff")])
def _dream(t):
    """Four-tap defocus on both shots that peaks mid-way, crossfade, plus additive glow from the highlights."""
    b = bell()
    s = p("blur") * b
    sv = s * aspect
    taps = [(-s, -sv), (s, -sv), (-s, sv), (s, sv)]
    ab = CAvg([A(u + dx, v + dy) for dx, dy in taps])
    bb = CAvg([B(u + dx, v + dy) for dx, dy in taps])
    c = CMix(ab, bb, t)
    g = clamp((Luma(CMix(A(), B(), t)) - 0.45) / 0.55, 0.0, 1.0) * p("glow") * b
    return Light(c, pcol("tint"), g * 0.55)


@transition("leak", "Light leak", "Cinematic", "A warm streak of light sweeps across and hides the cut.",
            "Adds warmth and energy between shots without a hard flash; great for vlogs and montages.",
            ["light leak", "flare", "warm", "glow", "film", "sweep"], (0.9, 0.3, 2.5),
            [COL("color", "Colour", "#ffb06b", simple=True), R("angle", "Direction", 0, 360, 25, step=1, unit="°"),
             R("intensity", "Strength", 0, 1.5, 0.9), R("width", "Width", 0.1, 0.8, 0.35, simple=False)])
def _leak(t):
    """Two moving Gaussian bands of additive light along a direction; the shots switch under the brightest moment."""
    d, cross, _, _ = along("angle")
    pos = -0.35 + 1.7 * t
    w = p("width")
    wob = 0.8 + 0.2 * sin(cross * 7.0 + r * 5.0)
    L = exp(-sq((d - pos) / w)) * wob + 0.5 * exp(-sq((d - pos + 0.28) / (w * 1.7)))
    base = CMix(A(), B(), smooth(0.38, 0.62, r))
    return Screen(base, pcol("color"), clamp(L * p("intensity") * pw(bell(), 0.7), 0.0, 1.0))


@transition("burn", "Film burn", "Cinematic", "The frame burns through from one side with glowing, ragged edges.",
            "Retro and cinematic: a celluloid burn that reveals the next scene.",
            ["film burn", "burn", "fire", "retro", "vintage", "film"], (1.0, 0.4, 2.5),
            [COL("color", "Colour", "#ff7a2e", simple=True), R("angle", "Direction", 0, 360, 0, step=1, unit="°"),
             R("exposure", "Exposure", 0, 2, 1.2), R("texture", "Texture size", 1, 8, 3, step=0.1, simple=False),
             R("soft", "Edge softness", 0.08, 0.5, 0.22, simple=False)])
def _burn(t):
    """Noise-shaped burn front along a direction; overexposed glowing edge, warm additive light."""
    d, cross, _, _ = along("angle")
    n = noise2(u * aspect * p("texture") + 3.0, v * p("texture") - r * 1.5)
    front = -0.3 + 1.6 * t
    m = clamp((front - d - (n - 0.5) * 0.55) / p("soft"), 0.0, 1.0)
    e = m * (1.0 - m) * 4.0
    base = CMix(A(), B(), smooth(0.55, 1.0, m))
    hot = CScale(base, 1.0 + e * p("exposure") * 0.5)
    glow = Screen(hot, pcol("color"), clamp(e * p("exposure") * 0.9, 0.0, 1.0))
    return Light(glow, WHITE, pw(e, 4.0) * p("exposure") * 0.18)


@transition("whip", "Whip pan", "Motion", "A fast camera whip with motion blur between the shots.",
            "Energetic cuts in montages and travel edits; the blur hides the switch.",
            ["whip", "swish", "pan", "fast", "motion blur", "swipe"], (0.35, 0.15, 0.8),
            [EN("direction", "Direction", DIRS), R("blur", "Blur", 0, 1, 0.7), R("travel", "Travel", 0.5, 2, 1.2, simple=False)],
            eased=False, perf="medium")
def _whip(t):
    """Outgoing shot accelerates away and incoming decelerates in (cubic), 5-tap directional blur, mirrored edges."""
    dx, dy = dirvec("direction")
    tr, bl = p("travel"), p("blur") * 0.07
    xa, xb = r * 2.0, (r - 0.5) * 2.0
    off_a, sp_a = tr * xa * xa * xa, bl * xa * xa * tr
    off_b, sp_b = -tr * pw(1.0 - xb, 3.0), bl * pw(1.0 - xb, 2.0) * tr

    def blurred(src, off, sp):
        return CAvg([src(mirror(u - dx * (off + i * sp * 0.5)), mirror(v - dy * (off + i * sp * 0.5))) for i in range(-4, 5)])
    return Cond(lt(r, 0.5), blurred(A, off_a, sp_a), blurred(B, off_b, sp_b))


@transition("slide", "Slide", "Motion", "Push the shot out, slide the next one over it, or pull it away to reveal.",
            "Clean, graphic movement between shots; elastic adds a playful bounce.",
            ["push", "slide", "cover", "reveal", "move", "elastic", "bounce"], (0.5, 0.15, 1.5),
            [EN("mode", "Style", [("push", "Push"), ("cover", "Cover"), ("reveal", "Reveal")]), EN("direction", "Direction", DIRS),
             R("elastic", "Bounce", 0, 1, 0), R("shadow", "Shadow", 0, 1, 0.35, simple=False)])
def _slide(t):
    """Translation with an optional overshoot term and an edge shadow for cover/reveal."""
    dx, dy = dirvec("direction")
    ax, ay = fabs(dx), fabs(dy)
    q = t + p("elastic") * 2.55 * pw(1.0 - r, 2.0) * r
    # push
    ua, va = u - dx * q, v - dy * q
    in_a = lt(fabs(ax * ua + ay * va - 0.5), 0.5)
    push = Cond(in_a, A(ua, va), B(u - dx * (q - 1.0), v - dy * (q - 1.0)))
    # cover: B moves in over A, which stays still
    ub, vb = u - dx * (q - 1.0), v - dy * (q - 1.0)
    ob = fabs(ax * ub + ay * vb - 0.5) - 0.5
    cover = Cond(lt(ob, 0.0), B(ub, vb), CScale(A(), 1.0 - p("shadow") * exp(-ob / 0.05)))
    # reveal: A moves away from B, which stays still
    oa = fabs(ax * ua + ay * va - 0.5) - 0.5
    reveal = Cond(lt(oa, 0.0), A(ua, va), CScale(B(), 1.0 - p("shadow") * exp(-oa / 0.05)))
    return Switch("mode", [push, cover, reveal])


@transition("zoom", "Crash zoom", "Motion", "Slams into a point of the shot and back out on the next one.",
            "Hype moments and reactions; aim the focus at the action.",
            ["zoom", "crash zoom", "punch", "zoom in", "impact", "fast"], (0.4, 0.15, 1.0),
            [R("strength", "Zoom", 1.5, 6, 3.2, step=0.1), *POINT("focus", "Focus", simple=True),
             R("rotation", "Twist", -45, 45, 0, step=1, unit="°", simple=False), R("blur", "Blur", 0, 1, 0.6, simple=False)],
            eased=False, perf="medium")
def _zoom(t):
    """Scale about the focus point (cubic in, cubic out) with a twist and a 4-tap radial blur."""
    fx, fy = focus()
    k = p("strength") - 1.0
    xa, xb = r * 2.0, (r - 0.5) * 2.0
    sa, sb = 1.0 + k * xa * xa * xa, 1.0 + k * pw(1.0 - xb, 3.0)
    ra, rb = deg(p("rotation")) * xa * xa, -deg(p("rotation")) * pw(1.0 - xb, 2.0)
    ba, bb = p("blur") * 0.05 * xa * xa, p("blur") * 0.05 * pw(1.0 - xb, 2.0)

    def zoomed(src, s, ang, bl):
        x, y = (u - fx) * aspect, v - fy
        c, sn = cos(ang), sin(ang)
        x, y = x * c + y * sn, -x * sn + y * c
        return CAvg([src(x / (s * (1.0 + i * bl)) / aspect + fx, y / (s * (1.0 + i * bl)) + fy) for i in range(4)])
    return Cond(lt(r, 0.5), zoomed(A, sa, ra, ba), zoomed(B, sb, rb, bb))


@transition("roll", "Camera roll", "Motion", "The camera rolls through the cut and lands level on the next shot.",
            "Dynamic montage moments; the frame is enlarged as it turns so no black corners show.",
            ["roll", "rotate", "spin", "turn", "camera"], (0.5, 0.2, 1.2),
            [R("angle", "Angle", 90, 360, 180, step=5, unit="°"), EN("direction", "Direction", [("cw", "Clockwise"), ("ccw", "Anticlockwise")]),
             R("blur", "Blur", 0, 1, 0.5, simple=False)], eased=False, perf="medium")
def _roll(t):
    """Rotation about the centre (accelerate, then decelerate), edge-safe scaling, 3-tap angular blur."""
    sgn = Switch("direction", [1.0, -1.0])
    half = deg(p("angle")) * 0.5 * sgn
    xa, xb = r * 2.0, (r - 0.5) * 2.0
    pa, pb = half * xa * xa, -half * pw(1.0 - xb, 2.0)
    da, db = p("blur") * 0.12 * xa, p("blur") * 0.12 * (1.0 - xb)
    big = fmax(aspect, 1.0 / aspect)

    def rolled(src, ang, d):
        taps = []
        for k_ in (-1.0, 0.0, 1.0):
            a_ = ang + d * k_ * sgn
            s = fabs(cos(a_)) + fabs(sin(a_)) * big
            x, y = (u - 0.5) * aspect, v - 0.5
            c, sn = cos(a_), sin(a_)
            taps.append(src((x * c + y * sn) / s / aspect + 0.5, (-x * sn + y * c) / s + 0.5))
        return CAvg(taps)
    return Cond(lt(r, 0.5), rolled(A, pa, da), rolled(B, pb, db))


@transition("shake", "Impact shake", "Motion", "A hard cut hit with a camera shake that settles.",
            "Hits, explosions, bass drops: the cut feels physical.",
            ["shake", "impact", "hit", "earthquake", "bass", "drop", "rumble"], (0.5, 0.2, 1.2),
            [R("intensity", "Strength", 0, 0.1, 0.035, step=0.001), R("frequency", "Speed", 4, 30, 14, step=0.5),
             R("decay", "Settle", 1, 10, 5, step=0.1, simple=False), R("flash", "Flash", 0, 1, 0.25, simple=False), SEED],
            eased=False, flashing=True)
def _shake(t):
    """Deterministic two-frequency shake around the cut, scaled up to hide edges, with an optional flash."""
    env = exp(-p("decay") * fabs(r - 0.5) * 2.0) * tri() * 2.0
    env = fmin(env, 1.0)
    ph = r * p("frequency") * 2.0 * PI
    sd = p("seed")
    I = p("intensity") * env
    dx = I * (sin(ph + sd) + 0.5 * sin(ph * 2.3 + sd * 1.7))
    dy = I * (cos(ph * 1.3 + sd * 2.1) + 0.4 * sin(ph * 3.1 + sd))
    z = 1.0 + I * 2.6
    uu, vv = (u - 0.5) / z + 0.5 + dx, (v - 0.5) / z + 0.5 + dy
    c = Cond(lt(r, 0.5), A(uu, vv), B(uu, vv))
    return Light(c, WHITE, p("flash") * exp(-fabs(r - 0.5) * 25.0))


@transition("rgb", "RGB fracture", "Glitch", "The colour channels split apart at the cut while bands of the picture jump.",
            "Gaming and electronic edits: a digital glitch that stays readable.",
            ["glitch", "rgb split", "chromatic", "aberration", "digital", "split"], (0.4, 0.15, 1.0),
            [R("separation", "Split", 0, 0.08, 0.025, step=0.001), R("angle", "Angle", 0, 360, 0, step=1, unit="°"),
             R("noise", "Jitter", 0, 1, 0.6), SEED], eased=False, perf="medium")
def _rgb(t):
    """Channel offsets that peak at the cut; jittered horizontal bands that switch shots at slightly different times."""
    env = pw(tri(), 2.0)
    band = cell(v * 24.0)
    q = floor(r * 20.0)
    sd = p("seed")
    jitter = (hash2(band + sd * 7.0, q) - 0.5) * p("noise") * env * 0.12 * gt(hash2(band + 50.0, q + sd), 0.55)
    th = 0.5 + (hash2(band + 31.0, sd) - 0.5) * 0.3 * p("noise")
    ang = deg(p("angle"))
    ox, oy = p("separation") * env * cos(ang), p("separation") * env * sin(ang) * aspect

    def src(du, dv):
        return Cond(lt(r, th), A(u + jitter + du, v + dv), B(u + jitter + du, v + dv))
    return Channels(src(ox, oy), src(0.0, 0.0), src(-ox, -oy))


@transition("tear", "Digital tear", "Glitch", "The picture tears into bands that slip sideways and flip to the next shot.",
            "A rougher glitch for chaotic or funny moments.",
            ["tear", "glitch", "bands", "displace", "datamosh", "broken"], (0.45, 0.15, 1.2),
            [R("bands", "Bands", 4, 40, 14, step=1), R("displacement", "Slip", 0, 0.5, 0.22), R("speed", "Flicker", 4, 30, 12, step=1, simple=False), SEED],
            eased=False)
def _tear(t):
    """Seeded per-band slip and per-band switch time; the slip flickers at a set rate."""
    b = cell(v * p("bands"))
    sd = p("seed")
    q = floor(r * p("speed"))
    tau = 0.15 + 0.7 * hash2(b + sd * 13.0, 7.0)
    off = (hash2(b + sd * 13.0, q) - 0.5) * 2.0 * p("displacement") * tri() * gt(hash2(b + 77.0, q), 0.35)
    uu = mirror(u + off)
    return Cond(gt(r, tau), B(uu, v), A(uu, v))


@transition("pixel", "Pixel collapse", "Glitch", "The shot breaks into big pixels and rebuilds as the next one.",
            "Retro games and 8-bit moments.",
            ["pixelate", "mosaic", "8-bit", "retro", "blocks", "pixel"], (0.6, 0.2, 1.5),
            [R("size", "Pixel size", 0.005, 0.12, 0.04, step=0.001), EN("shape", "Shape", [("square", "Square"), ("round", "Dots")])])
def _pixel(t):
    """Quantised sampling whose cell size peaks mid-way; optional round dots."""
    cw = fmax(1.0 / Var("W"), p("size") * pw(bell(t), 1.5))
    ch = cw * aspect
    uq, vq = (floor(u / cw) + 0.5) * cw, (floor(v / ch) + 0.5) * ch
    c = CMix(A(uq, vq), B(uq, vq), smooth(0.4, 0.6, t))
    inside = lt(hypot((u - uq) / cw, (v - vq) / ch), 0.5)
    dots = Cond(gt(cw * Var("W"), 3.0), Cond(inside, c, CScale(c, 0.12)), c)
    return Switch("shape", [c, dots])


@transition("blocks", "Block corruption", "Glitch", "Blocks of the picture corrupt and get replaced by the next shot.",
            "A data-corruption look for gaming clips and tech edits.",
            ["blocks", "corrupt", "glitch", "squares", "digital", "broken"], (0.6, 0.2, 1.5),
            [R("size", "Block size", 0.02, 0.2, 0.07, step=0.005), R("displacement", "Scatter", 0, 0.3, 0.12), SEED])
def _blocks(t):
    """Seeded reveal order per block; each block glitches with a displaced copy just before it switches."""
    s = p("size")
    i, j = cell(u * aspect / s), cell(v / s)
    sd = p("seed")
    h = hash2(i + sd * 11.0, j)
    tau = 0.14 + 0.8 * h
    du = (hash2(i, j + 3.0 + sd) - 0.5) * p("displacement")
    dv = (hash2(i + 5.0, j + sd) - 0.5) * p("displacement")
    glitchy = Cond(lt(hash2(i + 9.0, j), 0.5), B(u + du, v + dv), CScale(A(u + du, v + dv), 1.3))
    return Cond(gt(t, tau), B(), Cond(gt(t, tau - 0.12), glitchy, A()))


@transition("signature", "Waver wave", "Liquid", "A rolling wave washes the next shot in, with a cool glow on its crest.",
            "Waver's own transition: smooth and watery, for anything you're proud of.",
            ["waver", "wave", "water", "ocean", "liquid", "wash", "signature", "tide"], (0.9, 0.4, 2.0),
            [R("height", "Wave height", 0, 0.2, 0.07, step=0.005), R("frequency", "Waves", 0.5, 5, 1.8, step=0.1),
             R("angle", "Direction", 0, 360, 0, step=1, unit="°"), R("glow", "Edge glow", 0, 1, 0.6),
             R("distortion", "Ripple", 0, 0.06, 0.018, step=0.001, simple=False), R("speed", "Flow", 0, 4, 1.2, step=0.1, simple=False),
             COL("color", "Glow colour", "#8fd3ff")], perf="medium")
def _signature(t):
    """Two-harmonic sine front travelling along a direction; water refraction and icy additive glow at the crest."""
    d, cross, c, s = along("angle")
    hgt, f, sp = p("height"), p("frequency") * 2.0 * PI, p("speed") * 2.0 * PI
    e = (-0.05 - 1.35 * hgt) + (1.1 + 2.7 * hgt) * t + hgt * sin(cross * f + r * sp) + hgt * 0.35 * sin(cross * f * 2.3 - r * sp * 1.4)
    z = d - e
    dd = p("distortion") * exp(-sq(z / 0.07)) * sin(cross * 30.0 + r * 12.0)
    uu, vv = u + dd * c, v + dd * s
    col = Cond(lt(z, 0.0), B(uu, vv), A(uu, vv))
    fade = pw(bell(), 0.35)
    g = p("glow") * fade * (0.9 * exp(-sq(z / 0.028)) + 0.3 * exp(-sq(z / 0.11)) * lt(z, 0.0))
    foam = p("glow") * fade * 0.55 * exp(-sq(z / 0.007))
    return Light(Light(col, pcol("color"), g), WHITE, foam)


@transition("ripple", "Water ripple", "Liquid", "Rings spread from a point and the next shot flows out with them.",
            "Calm, dreamy changes; a drop into the next moment.",
            ["ripple", "water", "drop", "rings", "pond", "liquid"], (1.0, 0.4, 2.5),
            [*POINT("focus", "Centre"), R("amplitude", "Ripple", 0, 0.05, 0.02, step=0.001), R("rings", "Rings", 5, 60, 24, step=1),
             R("soft", "Softness", 0.05, 0.5, 0.2, simple=False)])
def _ripple(t):
    """Radial sinusoidal displacement from a point; the incoming shot grows outward with a soft edge."""
    fx, fy = focus()
    x, y = (u - fx) * aspect, v - fy
    d = hypot(x, y)
    mx = far(fx, fy)
    sft = p("soft")
    R_ = t * (mx + sft)
    disp = p("amplitude") * bell() * sin(d / mx * p("rings") * 2.0 * PI - r * 18.0)
    n = fmax(d, 0.0001)
    uu, vv = u + x / n * disp / aspect, v + y / n * disp
    return CMix(A(uu, vv), B(uu, vv), clamp((R_ - d) / sft, 0.0, 1.0))


@transition("shockwave", "Shockwave", "Liquid", "A ring of force bursts out from a point and pushes the next shot in.",
            "Impacts and power moves; aim it at the hit.",
            ["shockwave", "blast", "impact", "ring", "explosion", "power"], (0.6, 0.2, 1.5),
            [*POINT("focus", "Centre", simple=True), R("width", "Ring width", 0.02, 0.4, 0.12, step=0.005),
             R("strength", "Push", 0, 0.12, 0.05, step=0.001, simple=False), R("glow", "Glow", 0, 1, 0.3, simple=False),
             COL("color", "Glow colour", "#ffffff")])
def _shockwave(t):
    """An expanding refracting band (sine profile) with a glow; inside the ring is the incoming shot."""
    fx, fy = focus()
    x, y = (u - fx) * aspect, v - fy
    d = hypot(x, y)
    w = p("width")
    R_ = -w + t * (far(fx, fy) + 2.0 * w)
    q = (d - R_) / w
    band = lt(fabs(q), 1.0)
    disp = p("strength") * sin(q * PI) * (1.0 - fabs(q)) * band
    n = fmax(d, 0.0001)
    uu, vv = u - x / n * disp / aspect, v - y / n * disp
    col = Cond(lt(d, R_), B(uu, vv), A(uu, vv))
    return Light(col, pcol("color"), p("glow") * exp(-sq(q * 2.5)))


@transition("melt", "Liquid melt", "Liquid", "The shot melts away in drips, revealing the next one underneath.",
            "Funny or surreal moments; slow it down for a trippy feel.",
            ["melt", "drip", "liquid", "paint", "slime", "surreal"], (1.0, 0.3, 2.5),
            [R("columns", "Drips", 4, 40, 20, step=1), R("irregularity", "Irregularity", 0, 1, 0.6),
             EN("direction", "Direction", [("down", "Down"), ("up", "Up")], simple=False), SEED])
def _melt(t):
    """Per-column smooth noise sets each drip's speed; the outgoing shot slides off, with a darker lip at the front."""
    vv = Switch("direction", [v, 1.0 - v])
    irr = p("irregularity")
    n = pw(noise1(u * p("columns") + p("seed")), 2.0)
    off = fmax(0.0, t * (1.0 + irr) - irr * n)
    lip = 1.0 - 0.3 * exp(-(vv - off) / 0.02) * clamp(off * 40.0, 0.0, 1.0)
    a_v = Switch("direction", [vv - off, 1.0 - (vv - off)])
    return Cond(lt(vv, off), B(), CScale(A(u, a_v), lip))


@transition("wipe", "Wipe", "Shapes", "A straight edge sweeps across at any angle.",
            "Clean, classic and readable; feather it for something softer.",
            ["wipe", "linear", "edge", "sweep", "line"], (0.6, 0.15, 2.0),
            [R("angle", "Direction", 0, 360, 0, step=1, unit="°"), R("feather", "Feather", 0, 0.5, 0.06, step=0.005),
             R("edge", "Edge line", 0, 0.02, 0, step=0.001, simple=False), COL("color", "Edge colour", "#ffffff")])
def _wipe(t):
    """Projected position along a direction against eased progress, with a feathered edge and optional line."""
    d, _, _, _ = along("angle")
    f = fmax(p("feather"), 0.001)
    th = t * (1.0 + f)
    c = CMix(A(), B(), clamp((th - d) / f, 0.0, 1.0))
    ew = fmax(p("edge"), 0.0001)
    return Light(c, pcol("color"), gt(p("edge"), 0.0) * exp(-sq((th - f * 0.5 - d) / ew)) * bell(t))


@transition("shape", "Shape reveal", "Shapes", "The next shot opens out of a circle, diamond, square, star or heart.",
            "Spotlight a subject or close in on a detail; set the centre on the action.",
            ["iris", "circle", "diamond", "star", "heart", "love", "spotlight", "shape", "reveal"], (0.7, 0.2, 2.0),
            [EN("shape", "Shape", [("circle", "Circle"), ("diamond", "Diamond"), ("square", "Square"), ("star", "Star"), ("heart", "Heart")]),
             EN("mode", "Way", [("open", "Open out"), ("close", "Close in")]), *POINT("focus", "Centre"),
             R("feather", "Feather", 0.002, 0.3, 0.03, step=0.002, simple=False), R("rotation", "Rotation", -180, 180, 0, step=1, unit="°", simple=False)])
def _shape(t):
    """Signed distance to a rotated shape, compared with a radius that grows to cover the farthest corner."""
    fx, fy = focus()
    ang = deg(p("rotation"))
    c, s = cos(ang), sin(ang)

    def sd(x, y):
        x, y = x * c + y * s, -x * s + y * c
        return Switch("shape", [hypot(x, y), (fabs(x) + fabs(y)) * 0.7071, fmax(fabs(x), fabs(y)),
                                hypot(x, y) / (0.72 + 0.28 * cos(5.0 * atan2(y, x)))])
    here = sd((u - fx) * aspect, v - fy)
    corners = [sd((cx - fx) * aspect, cy - fy) for cx, cy in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0))]
    mx = fmax(fmax(corners[0], corners[1]), fmax(corners[2], corners[3])) * 1.02
    f = p("feather")
    opened = CMix(A(), B(), clamp((t * (mx + f) - here) / f, 0.0, 1.0))
    closed = CMix(B(), A(), clamp(((1.0 - t) * (mx + f) - here) / f, 0.0, 1.0))
    # heart: an exact signed distance (two arcs and a point), scaled up until it covers the frame
    hx, hy = (u - fx) * aspect, -(v - fy)
    hx, hy = hx * c + hy * s, -hx * s + hy * c
    big = fmax(fmax(far(fx, fy), 0.05) / 0.3, 0.05)

    def heart(rad):
        rad = fmax(rad, 0.0005)
        x, y = fabs(hx / rad), hy / rad + 0.55
        d_top = hypot(x - 0.25, y - 0.75) - 0.35355
        k = fmax(x + y, 0.0) * 0.5
        d_low = sqrt(fmin(sq(x) + sq(y - 1.0), sq(x - k) + sq(y - k))) * Cond(gt(x - y, 0.0), 1.0, -1.0)
        return Cond(gt(y + x, 1.0), d_top, d_low) * rad
    hopen = CMix(A(), B(), clamp(-heart(t * (big + f)) / f, 0.0, 1.0))
    hclose = CMix(B(), A(), clamp(-heart((1.0 - t) * (big + f)) / f, 0.0, 1.0))
    base = Switch("mode", [opened, closed])
    hearts = Switch("mode", [hopen, hclose])
    return Switch("shape", [base, base, base, base, hearts])


@transition("clock", "Clock wipe", "Shapes", "A hand sweeps round like a clock and uncovers the next shot.",
            "Time skips, countdowns and recaps.",
            ["clock", "radial", "sweep", "time", "countdown", "pie"], (0.8, 0.2, 2.0),
            [EN("direction", "Direction", [("cw", "Clockwise"), ("ccw", "Anticlockwise")]), R("start", "Start angle", 0, 360, 0, step=1, unit="°"),
             *POINT("pivot", "Centre"), R("feather", "Feather", 0.002, 0.2, 0.015, step=0.001, simple=False)])
def _clock(t):
    """Angle around a pivot from the start angle, against eased progress."""
    fx, fy = focus("pivot")
    th = atan2((u - fx) * aspect, -(v - fy))
    n = mod((th - deg(p("start"))) / (2.0 * PI), 1.0)
    n = Switch("direction", [n, 1.0 - n])
    f = p("feather")
    return CMix(A(), B(), clamp((t * (1.0 + f) - n) / f, 0.0, 1.0))


@transition("blinds", "Shutter", "Shapes", "Slats open across the frame, one after another.",
            "Rhythmic, graphic changes that sit well on a beat.",
            ["blinds", "shutter", "slats", "venetian", "strips", "stripes"], (0.7, 0.2, 2.0),
            [R("count", "Slats", 3, 40, 9, step=1), EN("orientation", "Slats run", [("vertical", "Up and down"), ("horizontal", "Across")]),
             R("stagger", "Stagger", 0, 1, 0.5)])
def _blinds(t):
    """Each slat opens from its centre; slats start one after another by the stagger."""
    c = Switch("orientation", [u, v])
    n = p("count")
    idx, f = cell(c * n), fract(c * n)
    st = p("stagger")
    o = clamp(t * (1.0 + st) - st * idx / fmax(n - 1.0, 1.0), 0.0, 1.0)
    return CMix(A(), B(), clamp((o * 0.54 - fabs(f - 0.5)) / 0.04, 0.0, 1.0))


@transition("mosaic", "Grid mosaic", "Shapes", "Tiles flip from one shot to the next in a sweep, from the centre or at random.",
            "Playful, techy changes; random order for a scattered feel.",
            ["grid", "tiles", "mosaic", "squares", "checker"], (0.8, 0.3, 2.0),
            [R("tiles", "Tiles across", 3, 30, 10, step=1), EN("order", "Order", [("sweep", "Sweep"), ("radial", "From the centre"), ("random", "Random")]), SEED])
def _mosaic(t):
    """Each tile grows the incoming shot from its centre, starting at a time set by the order."""
    cols = p("tiles")
    rows = fmax(1.0, floor(cols / aspect + 0.5))
    i, j = cell(u * cols), cell(v * rows)
    fu, fv = fract(u * cols), fract(v * rows)
    key = Switch("order", [(i + j) / fmax(cols + rows - 2.0, 1.0),
                           hypot(i + 0.5 - cols / 2.0, (j + 0.5 - rows / 2.0)) / hypot(cols / 2.0, rows / 2.0),
                           hash2(i + p("seed") * 3.0, j)])
    spread = 0.65
    g = clamp((t * (1.0 + spread) - key * spread), 0.0, 1.0)
    return CMix(A(), B(), lt(fmax(fabs(fu - 0.5), fabs(fv - 0.5)), g * 0.52))


def _box(phi, D, xs, ys):
    """Inverse perspective for one face of a box rotating about the vertical axis.

    Returns (s, y, valid, facing) for the outgoing face (A) and the incoming face (B)."""
    k = (D - 0.5) / D
    c, sn = cos(phi), sin(phi)

    def face(cx, cz, ex, ez):
        s = (xs / k * (D - cz) - D * cx) / (D * ex + xs / k * ez)
        Z = cz + s * ez
        y = ys * (D - Z) / (D * k)
        ok = lt(fabs(s), 0.5) * lt(fabs(y), 0.5)
        return s, y, ok
    return face(-0.5 * sn, 0.5 * c, c, sn), face(0.5 * c, 0.5 * sn, sn, -c)


@transition("cube", "Cube", "3D", "The shots sit on two sides of a cube that turns.",
            "A polished 3D move for intros, chapters and product shots.",
            ["cube", "3d", "rotate", "box", "turn", "perspective"], (0.8, 0.3, 2.0),
            [EN("direction", "Direction", DIRS), R("perspective", "Perspective", 0, 1, 0.6), R("light", "Shading", 0, 1, 0.45, simple=False),
             COL("background", "Background", "#000000")], perf="medium")
def _cube(t):
    """Two faces of a box under perspective, solved per pixel; faces darken as they turn away."""
    D = 0.8 + 3.0 * (1.0 - p("perspective"))
    phi = t * (PI / 2.0)
    horiz = Switch("direction", [1.0, 1.0, 0.0, 0.0])
    flip = Switch("direction", [1.0, -1.0, 1.0, -1.0])
    # work in (x along the turn, y across it); "right" and "down" mirror the turn
    xs = Cond(gt(horiz, 0.5), (u - 0.5), (v - 0.5)) * flip
    ys = Cond(gt(horiz, 0.5), (v - 0.5), (u - 0.5))
    (sa, ya, oka), (sb, yb, okb) = _box(phi, D, xs, ys)

    def pick(src, s, y):
        s = s * flip
        return Cond(gt(horiz, 0.5), src(s + 0.5, y + 0.5), src(y + 0.5, s + 0.5))
    lt_ = p("light")
    fa = CScale(pick(A, sa, ya), 1.0 - lt_ * (1.0 - cos(phi)))
    fb = CScale(pick(B, sb, yb), 1.0 - lt_ * (1.0 - sin(phi)))
    oka, okb = oka * gt(cos(phi), 0.001), okb * gt(sin(phi), 0.001)
    return Cond(oka, fa, Cond(okb, fb, Solid(pcol("background"))))


@transition("flip", "Card flip", "3D", "The frame flips over like a card, with the next shot on the back.",
            "Reveals, before-and-after, and switching sides.",
            ["flip", "card", "turn over", "3d", "rotate"], (0.7, 0.3, 2.0),
            [EN("axis", "Flip", [("horizontal", "Sideways"), ("vertical", "Over the top")]), R("perspective", "Perspective", 0, 1, 0.5),
             R("zoom", "Pull back", 0, 0.5, 0.15, simple=False), COL("background", "Background", "#000000")], perf="medium")
def _flip(t):
    """A plane rotating 180° under perspective; the back face shows the incoming shot the right way round."""
    D = 0.9 + 3.0 * (1.0 - p("perspective"))
    phi = t * PI
    sc = 1.0 - p("zoom") * bell(t)
    horiz = Switch("axis", [1.0, 0.0])
    xs = Cond(gt(horiz, 0.5), u - 0.5, v - 0.5) / sc
    ys = Cond(gt(horiz, 0.5), v - 0.5, u - 0.5) / sc
    c, sn = cos(phi), sin(phi)
    s = xs * D / (D * c + xs * sn)
    Z = s * sn
    y = ys * (D - Z) / D
    ok = lt(fabs(s), 0.5) * lt(fabs(y), 0.5)
    front = lt(t, 0.5)

    def at(src, ss):
        return Cond(gt(horiz, 0.5), src(ss + 0.5, y + 0.5), src(y + 0.5, ss + 0.5))
    shade = 0.6 + 0.4 * fabs(c)
    face = Cond(front, CScale(at(A, s), shade), CScale(at(B, -s), shade))
    return Cond(ok, face, Solid(pcol("background")))


@transition("impact", "Anime impact", "Gaming", "Speed lines burst from the action with a punch-in and a flash.",
            "Kills, clutches and big plays: an anime-style impact frame.",
            ["anime", "speed lines", "impact", "manga", "punch", "hype"], (0.45, 0.15, 1.0),
            [*POINT("focus", "Centre", simple=True), R("lines", "Speed lines", 0, 1, 0.7), R("punch", "Punch-in", 0, 0.4, 0.15, simple=False),
             R("flash", "Flash", 0, 1, 0.35, simple=False), COL("color", "Line colour", "#ffffff")], eased=False, flashing=True)
def _impact(t):
    """Seeded radial line pattern outside an inner clear zone, punch-in zoom and a flash at the cut."""
    fx, fy = focus()
    env = pw(tri(), 3.0)
    z = 1.0 + p("punch") * env
    x, y = (u - fx) * aspect, v - fy
    d = hypot(x, y)
    uu, vv = (u - fx) / z + fx, (v - fy) / z + fy
    base = Cond(lt(r, 0.5), A(uu, vv), B(uu, vv))
    ray = cell((atan2(y, x) / (2.0 * PI) + 0.5) * 110.0)
    on = gt(hash2(ray, floor(r * 14.0)), 1.0 - p("lines") * 0.55)
    mask = on * smooth(0.18, 0.6, d / far(fx, fy)) * env
    lines = CMix(base, Solid(pcol("color")), mask * 0.9)
    return Light(lines, WHITE, p("flash") * exp(-fabs(r - 0.5) * 22.0))


# Export speed, measured: one 1080p frame on a 2-core test machine. light < 0.3 s, medium 0.3-1 s, heavy > 1 s.
# ------------------------------------------------------------------------------------------------ batch 2 (December 2026)
@transition("strobe", "Strobe cut", "Basic", "Flickers between the two shots a few times, then lands on the next one.",
            "Beat drops and hype edits: the cut stutters on the rhythm.",
            ["strobe", "flicker", "stutter", "flash cut", "beat"], (0.5, 0.2, 1.5),
            [R("flashes", "Flickers", 1, 8, 3, step=1), R("white", "White flash", 0, 1, 0.3)], eased=False, flashing=True)
def _strobe(t):
    """The time is cut into an even number of steps that alternate A, B, A, B...; a white pulse starts each step."""
    n = p("flashes") * 2.0
    q = clamp(r * n, 0.0, n - 0.001)
    k = cell(q)
    c = Cond(lt(mod(k, 2.0), 0.5), A(), B())
    return Light(c, WHITE, p("white") * exp(-fract(q) * 9.0) * gt(r, 0.001) * lt(r, 0.999))


@transition("doors", "Doors", "Shapes", "The shot parts down the middle like a pair of doors, or the next shot closes in over it.",
            "Reveals and entrances: open onto a new place, or close a scene.",
            ["doors", "open", "split", "barn doors", "curtain", "part"], (0.7, 0.2, 2.0),
            [EN("orientation", "Seam", [("vertical", "Up and down"), ("horizontal", "Across")]),
             EN("mode", "Way", [("open", "Open (doors move away)"), ("close", "Close (next shot slides in)")]), R("shadow", "Shadow", 0, 1, 0.4, simple=False)])
def _doors(t):
    """Each half slides along the seam's normal; the gap shows the other shot, with a soft shadow on the moving edge."""
    vert = Switch("orientation", [1.0, 0.0])
    c = vert * u + (1.0 - vert) * v
    side = Cond(lt(c, 0.5), -1.0, 1.0)
    q = t * 0.5
    # open: A's halves move outwards
    ca = c - side * q
    still_a = gt((ca - 0.5) * side, 0.0)
    ua, va = vert * ca + (1.0 - vert) * u, vert * v + (1.0 - vert) * ca
    dist_a = fabs(c - 0.5) - q
    opened = Cond(still_a, A(ua, va), CScale(B(), 1.0 - p("shadow") * 0.6 * exp(fmin(dist_a, 0.0) / 0.04) * (1.0 - t)))
    # close: B's halves come in from the outside
    qb = (1.0 - t) * 0.5
    cb = c + side * qb
    in_b = gt(fabs(c - 0.5), qb)
    ub, vb = vert * cb + (1.0 - vert) * u, vert * v + (1.0 - vert) * cb
    closed = Cond(in_b, B(ub, vb), CScale(A(), 1.0 - p("shadow") * 0.6 * exp(-fmax(qb - fabs(c - 0.5), 0.0) / 0.04) * t))
    return Switch("mode", [opened, closed])


@transition("quarters", "Quarters", "Shapes", "The shot breaks into four quarters that fly out to the corners.",
            "Punchy reveals for montages and intros.",
            ["split", "quarters", "four", "corners", "break apart"], (0.7, 0.2, 2.0),
            [EN("move", "Quarters move", [("corners", "To the corners"), ("sideways", "Sideways"), ("updown", "Up and down")]),
             R("shadow", "Shadow", 0, 1, 0.35, simple=False)])
def _quarters(t):
    """Each quarter of A translates away from the centre; where none covers, B shows."""
    sx, sy = Cond(lt(u, 0.5), -1.0, 1.0), Cond(lt(v, 0.5), -1.0, 1.0)
    mx, my = Switch("move", [1.0, 1.0, 0.0]), Switch("move", [1.0, 0.0, 1.0])
    q = t * 0.5
    ua, va = u - sx * q * mx, v - sy * q * my
    ok = gt((ua - 0.5) * sx, 0.0) * gt((va - 0.5) * sy, 0.0) * gt(ua, 0.0) * lt(ua, 1.0) * gt(va, 0.0) * lt(va, 1.0)
    gap = fmin(fabs(u - 0.5) * mx + (1.0 - mx), fabs(v - 0.5) * my + (1.0 - my))
    return Cond(ok, A(ua, va), CScale(B(), 1.0 - p("shadow") * 0.5 * (1.0 - smooth(0.0, 0.08, q - gap)) * (1.0 - t)))


@transition("strips", "Sliding strips", "Shapes", "The shot is cut into strips that slide away in alternate directions.",
            "Graphic, rhythmic changes; fewer strips for drama, more for texture.",
            ["strips", "split", "bars", "slices", "stripes", "columns"], (0.7, 0.2, 2.0),
            [R("count", "Strips", 2, 16, 3, step=1), EN("orientation", "Strips run", [("vertical", "Up and down"), ("horizontal", "Across")]),
             R("stagger", "Stagger", 0, 1, 0.3)])
def _strips(t):
    """Strip i moves along its length, up or down by turns, starting after a stagger; uncovered parts show B."""
    vert = Switch("orientation", [1.0, 0.0])
    across, along_ = vert * u + (1.0 - vert) * v, vert * v + (1.0 - vert) * u
    n = p("count")
    i = cell(across * n)
    sgn = mod(i, 2.0) * 2.0 - 1.0
    st = p("stagger")
    q = clamp(t * (1.0 + st) - st * i / fmax(n - 1.0, 1.0), 0.0, 1.0)
    al = along_ - sgn * q
    inside = gt(al, 0.0) * lt(al, 1.0)
    ua, va = vert * u + (1.0 - vert) * al, vert * al + (1.0 - vert) * v
    return Cond(inside, A(ua, va), B())


@transition("card", "Card", "Motion", "The next shot grows out of a card in the middle, or this shot shrinks away into one.",
            "Picture-in-picture style changes and clean, modern reveals.",
            ["card", "grow", "shrink", "centre", "enlarge", "pop", "picture in picture"], (0.6, 0.2, 2.0),
            [EN("mode", "Way", [("grow", "Next shot grows"), ("shrink", "This shot shrinks")]), R("round", "Rounded corners", 0, 0.2, 0.04, step=0.005),
             R("shadow", "Shadow", 0, 1, 0.5, simple=False)])
def _card(t):
    """A centred rectangle scaled by eased progress, sampled with the shot squeezed into it, rounded corners and a drop shadow."""
    s = Switch("mode", [fmax(t, 0.001), fmax(1.0 - t, 0.001)])
    x, y = (u - 0.5) / s, (v - 0.5) / s
    rr = p("round") * Switch("mode", [clamp((1.0 - t) * 4.0, 0.0, 1.0), clamp(t * 4.0, 0.0, 1.0)]) / fmax(s, 0.05)
    qx, qy = fabs(x) * aspect - 0.5 * aspect + rr, fabs(y) - 0.5 + rr
    d = hypot(fmax(qx, 0.0), fmax(qy, 0.0)) + fmin(fmax(qx, qy), 0.0) - rr  # rounded-box distance, < 0 inside
    inner = Switch("mode", [B(x + 0.5, y + 0.5), A(x + 0.5, y + 0.5)])
    outer = Switch("mode", [A(), B()])
    sh = CScale(outer, 1.0 - p("shadow") * 0.55 * exp(-fmax(d * s, 0.0) / 0.03))
    return CMix(sh, inner, clamp(-d * s / 0.004, 0.0, 1.0) * gt(s, 0.002))


@transition("fall", "Fall back", "3D", "The shot tips over backwards like a board falling flat, uncovering the next one.",
            "Comic or dramatic exits; the next shot is already waiting behind.",
            ["fall", "tip over", "tilt", "3d", "board", "drop"], (0.7, 0.3, 2.0),
            [EN("hinge", "Hinge", [("bottom", "Bottom edge"), ("top", "Top edge")]), R("perspective", "Perspective", 0.5, 4, 1.6, step=0.1, simple=False),
             R("shade", "Shading", 0, 1, 0.6, simple=False)])
def _fall(t):
    """Inverse perspective of a plane rotating about a horizontal hinge (0 to 90°), seen from the hinge's height."""
    hb = Switch("hinge", [1.0, 0.0])
    sgn = hb * 2.0 - 1.0
    th = t * PI * 0.5
    D = p("perspective")
    yh = (hb - v) * sgn                          # height above the hinge, in frame heights
    den = D * cos(th) - yh * sin(th)
    Y = yh * D / fmax(den, 0.0001)               # where on the board this pixel sees
    X = (u - 0.5) * (D + Y * sin(th)) / D + 0.5
    ok = gt(den, 0.0) * gt(Y, 0.0) * lt(Y, 1.0) * gt(X, 0.0) * lt(X, 1.0)
    return Cond(ok, CScale(A(X, hb - sgn * Y), 1.0 - p("shade") * t * 0.7), B())


@transition("swirl", "Swirl", "Liquid", "The picture twists into a whirlpool and untwists into the next shot.",
            "Dreamy or dizzy moments, flashbacks and magic.",
            ["swirl", "twirl", "whirl", "vortex", "spiral", "twist"], (0.8, 0.3, 2.0),
            [R("strength", "Twist", 1, 12, 5, step=0.5), EN("direction", "Direction", [("cw", "Clockwise"), ("ccw", "Anticlockwise")]),
             *POINT("focus", "Centre"), R("radius", "Size", 0.2, 1.5, 0.8, simple=False)], eased=False, perf="medium")
def _swirl(t):
    """Rotation about the centre by an angle that falls off with distance and peaks at the cut; a short crossfade under the peak."""
    fx, fy = focus()
    x, y = (u - fx) * aspect, v - fy
    d = hypot(x, y) / p("radius")
    fall = sq(fmax(1.0 - d, 0.0))
    ang = Switch("direction", [1.0, -1.0]) * p("strength") * fall * pw(bell(), 1.5)
    c, s = cos(ang), sin(ang)
    xs, ys = (x * c - y * s) / aspect + fx, (x * s + y * c) + fy
    return CMix(A(xs, ys), B(xs, ys), smooth(0.4, 0.6, r))


@transition("wave", "Wave", "Liquid", "The picture ripples sideways in waves and settles on the next shot.",
            "Heat haze, underwater and dream moments.",
            ["wave", "wavy", "warp", "liquid", "heat", "underwater"], (0.8, 0.3, 2.0),
            [R("amplitude", "Height", 0.005, 0.12, 0.04, step=0.005), R("frequency", "Waves", 1, 30, 8, step=0.5),
             EN("orientation", "Waves move", [("sideways", "Sideways"), ("updown", "Up and down")])], eased=False)
def _wave(t):
    """A travelling sine displacement whose height peaks at the cut, with a crossfade under the peak."""
    side = Switch("orientation", [1.0, 0.0])
    amp = p("amplitude") * bell()
    ph = r * 2.0 * PI * 2.0
    off = amp * sin(Cond(gt(side, 0.5), v, u) * p("frequency") * 2.0 * PI + ph)
    uu, vv = u + side * off, v + (1.0 - side) * off
    return CMix(A(mirror(uu), mirror(vv)), B(mirror(uu), mirror(vv)), smooth(0.35, 0.65, r))


@transition("vhs", "VHS", "Glitch", "Tracking lines, colour bleed and tape noise roll through the cut.",
            "Retro edits, flashbacks and found-footage looks.",
            ["vhs", "tape", "retro", "tracking", "analog", "80s", "90s"], (0.6, 0.2, 1.5),
            [R("jitter", "Tracking", 0, 1, 0.6), R("bleed", "Colour bleed", 0, 1, 0.6), R("noise", "Noise", 0, 1, 0.5), SEED],
            eased=False, flashing=True)
def _vhs(t):
    """Row jitter from 1D noise, a red/blue horizontal offset, a bright tracking band and grain, all peaking at the cut."""
    env = pw(tri(), 1.5)
    sd = p("seed")
    fr = floor(r * 24.0)
    jit = (noise1(v * 40.0 + fr * 3.1 + sd) - 0.5) * 0.08 * p("jitter") * env
    band_y = mod(r * 1.7 + sd * 0.13, 1.0)
    band = exp(-sq((v - band_y) / 0.025)) * env
    ox = 0.012 * p("bleed") * env + band * 0.03 * p("jitter")
    def src(du):
        return Cond(lt(r, 0.5), A(u + jit + du, v), B(u + jit + du, v))
    c = Channels(src(ox), src(0.0), src(-ox))
    grain = (hash2(floor(u * 480.0) + fr * 7.0, floor(v * 270.0) + sd) - 0.5) * p("noise") * env * 0.5
    lines = 1.0 - 0.18 * env * gt(mod(v * 270.0, 2.0), 1.0)
    return Light(CScale(c, lines), WHITE, grain + band * 0.25 * p("noise"))


@transition("static", "TV static", "Glitch", "Cuts through a burst of television snow.",
            "Channel changes, horror beats and tech failures.",
            ["static", "snow", "tv", "noise", "channel", "signal"], (0.5, 0.2, 1.5),
            [R("hold", "Snow", 0.1, 1, 0.45), R("grain", "Grain size", 1, 8, 2, step=1, simple=False), R("tint", "Colour", 0, 1, 0.15, simple=False), SEED],
            eased=False, flashing=True)
def _static(t):
    """Per-frame random grey noise faded in around the cut; the shots switch at the middle under full snow."""
    h = p("hold")
    amt = clamp((0.5 - fabs(r - 0.5)) / fmax(0.5 * (1.0 - h), 0.001), 0.0, 1.0)
    fr = floor(r * 30.0)
    g = p("grain")
    n = hash2(floor(u * 640.0 / g) + fr * 13.0 + p("seed"), floor(v * 360.0 / g) + fr * 7.0)
    snow = CScale(Solid([1.0 + p("tint") * 0.4 * (hash2(fr, 5.0) - 0.5), 1.0, 1.0 + p("tint") * 0.4 * (hash2(fr, 3.0) - 0.5)]), n)
    return CMix(Cond(lt(r, 0.5), A(), B()), snow, amt)


@transition("glow", "Glow flash", "Light", "The shot blooms into a bright glow and the next one comes out of it.",
            "Soft, bright changes for memories, music and beauty shots.",
            ["glow", "bloom", "flash", "light", "bright", "dreamy"], (0.6, 0.2, 2.0),
            [R("brightness", "Brightness", 0.2, 2, 0.7, step=0.05), R("blur", "Bloom", 0, 1, 0.5), COL("color", "Glow colour", "#fff4e6", simple=False)],
            eased=False, perf="medium")
def _glow(t):
    """A 5-tap bloom whose size and added light peak at the cut; the shots crossfade under the brightest frames."""
    env = bell()
    bl = p("blur") * 0.03 * env
    def bloom(src):
        return CAvg([src(u, v), src(u + bl, v), src(u - bl, v), src(u, v + bl * aspect), src(u, v - bl * aspect)])
    c = CMix(bloom(A), bloom(B), smooth(0.4, 0.6, r))
    return Screen(CScale(c, 1.0 + p("brightness") * 0.6 * env), pcol("color"), fmin(p("brightness") * pw(env, 3.0), 1.0))


@transition("dots", "Dot screen", "Shapes", "The next shot appears through a grid of dots that grow until they join.",
            "Pop-art and print looks; comic and retro edits.",
            ["dots", "halftone", "polka", "circles", "pop art", "print"], (0.7, 0.2, 2.0),
            [R("size", "Dots across", 6, 60, 18, step=1), EN("order", "Order", [("together", "All together"), ("sweep", "Sweep"), ("centre", "From the centre")])])
def _dots(t):
    """Round cells on a grid whose radius grows with progress (optionally staggered); B inside the dots."""
    n = p("size")
    rows = fmax(1.0, floor(n / aspect + 0.5))
    i, j = cell(u * n), cell(v * rows)
    fu, fv = fract(u * n) - 0.5, fract(v * rows) - 0.5
    key = Switch("order", [0.0, (i + j) / fmax(n + rows - 2.0, 1.0),
                           hypot(i + 0.5 - n / 2.0, j + 0.5 - rows / 2.0) / hypot(n / 2.0, rows / 2.0)])
    sp = Switch("order", [0.0, 0.6, 0.6])
    g = clamp(t * (1.0 + sp) - key * sp, 0.0, 1.0)
    d = hypot(fu, fv)
    rad = g * 0.76
    return CMix(A(), B(), clamp((rad - d) / 0.03, 0.0, 1.0))


@transition("tileflip", "Tile flip", "3D", "Tiles turn over one after another, each showing the next shot on its back.",
            "Playful grid reveals, galleries and quizzes.",
            ["tiles", "flip", "cards", "grid", "turn", "mosaic"], (0.9, 0.3, 2.5),
            [R("tiles", "Tiles across", 2, 16, 6, step=1), EN("order", "Order", [("sweep", "Sweep"), ("random", "Random"), ("centre", "From the centre")]),
             COL("background", "Behind the tiles", "#000000", simple=False), SEED])
def _tileflip(t):
    """Each tile squeezes to a sliver about its vertical centre (A) and opens out again (B), starting at a time set by the order."""
    n = p("tiles")
    rows = fmax(1.0, floor(n / aspect + 0.5))
    i, j = cell(u * n), cell(v * rows)
    fu = fract(u * n) - 0.5
    key = Switch("order", [(i + j) / fmax(n + rows - 2.0, 1.0), hash2(i + p("seed") * 3.0, j),
                           hypot(i + 0.5 - n / 2.0, j + 0.5 - rows / 2.0) / hypot(n / 2.0, rows / 2.0)])
    sp = 0.6
    g = clamp(t * (1.0 + sp) - key * sp, 0.0, 1.0)
    w = fabs(cos(g * PI))
    lx = fu / fmax(w, 0.001)
    inside = lt(fabs(lx), 0.5) * gt(w, 0.002)
    uu = (i + 0.5 + lx) / n
    face = Cond(lt(g, 0.5), A(uu, v), B(uu, v))
    return Cond(inside, CScale(face, 0.55 + 0.45 * w), Solid(pcol("background")))


# ---- batch 3, after going through CapCut's Classic, Blur, Movement, Glitch and Distortion transition panels
@transition("blur", "Blur through", "Basic", "The shot goes out of focus, and the next one comes back into focus.",
            "Soft changes of time or place; gentler than a dissolve.", ["blur", "defocus", "focus", "soft", "dream"], (0.7, 0.2, 2.5),
            [R("amount", "Blur", 0.002, 0.04, 0.016, step=0.001)])
def _blurthrough(t):
    """A 9-tap blur whose spread peaks at the cut; the shots swap in the middle with a short crossfade."""
    k = p("amount") * bell(t)
    ab = CAvg([A(u + i * k, v + j * k * aspect) for i in (-1.0, 0.0, 1.0) for j in (-1.0, 0.0, 1.0)])
    bb = CAvg([B(u + i * k, v + j * k * aspect) for i in (-1.0, 0.0, 1.0) for j in (-1.0, 0.0, 1.0)])
    return CMix(ab, bb, smooth(0.4, 0.6, t))


@transition("zoomblur", "Zoom through", "Motion", "Rushes into the shot with a zoom blur and out of the next one.",
            "Fast, energetic cuts in action and travel edits.", ["zoom", "blur", "rush", "punch", "radial", "warp"], (0.5, 0.15, 1.5),
            [R("amount", "Zoom", 0.2, 2, 0.8, step=0.05), R("blur", "Blur", 0, 1, 0.7), *POINT("focus", "Centre", simple=False)])
def _zoomblur(t):
    """Before the cut A scales up towards the centre, after it B scales down from big; nine samples along the zoom make the blur."""
    fx, fy = focus()
    first = lt(t, 0.5)
    z = Cond(first, 1.0 + p("amount") * sq(t * 2.0), 1.0 + p("amount") * sq((1.0 - t) * 2.0))
    spread = p("blur") * 0.08 * bell(t)
    def at(src, zz):
        return CAvg([src(fx + (u - fx) / (zz * (1.0 + k * spread)), fy + (v - fy) / (zz * (1.0 + k * spread))) for k in (-1.0, -0.5, 0.0, 0.5, 1.0)])
    return Cond(first, at(A, z), at(B, z))


@transition("shatter", "Shatter", "Glitch", "The shot breaks into shards that fly apart, uncovering the next one.",
            "Hard hits, breaks and drops; big moments in gaming clips.", ["shatter", "glass", "break", "shards", "smash", "pieces"], (0.8, 0.3, 2.0),
            [R("size", "Shards across", 3, 12, 6, step=1), R("spread", "Spread", 0.2, 2, 1, step=0.05), *POINT("focus", "Impact point", simple=False), SEED])
def _shatter(t):
    """Squares split into triangles; each triangle moves out from the impact point and down, faster for ones nearer the impact.
    A pixel samples A shifted back by its shard's offset; where that leaves the shard, B shows through."""
    fx, fy = focus()
    n = p("size")
    rows = fmax(1.0, floor(n / aspect + 0.5))

    def shard(uu, vv):
        i, j = cell(uu * n), cell(vv * rows)
        fu, fv = fract(uu * n), fract(vv * rows)
        tri = Cond(gt(hash2(i + p("seed"), j), 0.5), gt(fu, fv), gt(fu + fv, 1.0))
        return i, j, tri
    i, j, tri = shard(u, v)
    cx, cy = (i + 0.5) / n - fx, (j + 0.5) / rows - fy
    dist = hypot(cx * aspect, cy)
    h = hash2(i * 3.0 + tri, j + p("seed"))
    go = clamp(t * 1.6 - dist * 0.5 - h * 0.15, 0.0, 1.0)
    ox = (cx / fmax(dist, 0.05) * 0.4 + (h - 0.5) * 0.3) * go * p("spread")
    oy = (cy / fmax(dist, 0.05) * 0.4 + 0.9 * go) * go * p("spread")
    su, sv = u - ox / aspect, v - oy
    i2, j2, tri2 = shard(su, sv)
    same = lt(fabs(i2 - i) + fabs(j2 - j) + fabs(tri2 - tri), 0.5) * gt(su, 0.0) * lt(su, 1.0) * gt(sv, 0.0) * lt(sv, 1.0)
    crack = gt(t, 0.02) * lt(go, 0.02) * lt(fmin(fmin(fract(u * n), 1.0 - fract(u * n)), fmin(fract(v * rows), 1.0 - fract(v * rows))), 0.015)
    piece = CScale(A(su, sv), 1.0 - 0.35 * go * h)
    return Cond(same, Light(piece, WHITE, crack * 0.6), B())


@transition("pageturn", "Page turn", "3D", "The shot peels away from a corner like a page, showing the next one underneath.",
            "Storybook, scrapbook and recap edits.", ["page", "turn", "curl", "peel", "book", "corner"], (0.8, 0.3, 2.5),
            [EN("corner", "Peels from", [("br", "Bottom right"), ("tr", "Top right"), ("bl", "Bottom left"), ("tl", "Top left")]),
             R("shade", "Shading", 0, 1, 0.6)])
def _pageturn(t):
    """A fold line moves across from the corner. Ahead of it the page is gone (B); just behind it the folded-over back of
    the page (A mirrored across the fold, paler) covers a strip; the rest is A, shaded near the fold."""
    sx = Switch("corner", [1.0, 1.0, -1.0, -1.0])
    sy = Switch("corner", [1.0, -1.0, 1.0, -1.0])
    x, y = (u - 0.5) * aspect * sx, (v - 0.5) * sy            # corner at (+aspect/2, +1/2)
    dx, dy = aspect * 0.5, 0.5
    L = hypot(dx, dy)
    nx, ny = dx / L, dy / L                                    # direction towards the corner
    d = x * nx + y * ny                                        # distance along it
    fold = L * (1.0 - t * 2.02)                                # the fold sweeps from the corner past the far corner
    gone = gt(d, fold)
    mirror_d = 2.0 * fold - d                                  # where the folded back of the page lands
    back = lt(d, fold) * gt(d, fold - (L - fold) * 0.9 * gt(L - fold, 0.0)) * gt(2.0 * fold - d, fold)
    bx, by = x + (mirror_d - d) * nx, y + (mirror_d - d) * ny
    bu, bv = bx / (aspect * sx) + 0.5, by / sy + 0.5
    inside_back = back * gt(bu, 0.0) * lt(bu, 1.0) * gt(bv, 0.0) * lt(bv, 1.0) * lt(mirror_d, L)
    shade = 1.0 - p("shade") * 0.45 * exp(-fabs(d - fold) / 0.04)
    paper = Light(CScale(A(bu, bv), 0.55), WHITE, 0.35)
    under = CScale(B(), 1.0 - p("shade") * 0.5 * exp(-fmax(d - fold, 0.0) / 0.05) * gt(t, 0.01))
    return Cond(inside_back, CScale(paper, 0.8 + 0.2 * smooth(0.0, 0.1, fold - d)), Cond(gone, under, CScale(A(), shade)))


@transition("kaleido", "Kaleidoscope", "Distortion", "The shot folds into a turning kaleidoscope and unfolds as the next one.",
            "Trippy music edits and dreamlike changes.", ["kaleidoscope", "mirror", "trippy", "mandala", "spin"], (0.9, 0.3, 2.5),
            [R("segments", "Slices", 3, 12, 6, step=1), R("turn", "Turn", -360, 360, 120, step=5, unit="°")])
def _kaleido(t):
    """The kaleidoscope fold strengthens towards the cut and relaxes after it; the shots crossfade around the middle."""
    k = bell(t)
    x, y = (u - 0.5) * aspect, v - 0.5
    seg = 2.0 * PI / p("segments")
    a0 = atan2(y, x) + deg(p("turn")) * t
    a = fabs(mod(a0, seg) - seg * 0.5)
    rad = hypot(x, y) * (1.0 - 0.3 * k)
    fa = a0 * (1.0 - k) + a * k                                # blend from the plain angle to the folded one
    uu, vv = mirror(rad * cos(fa) / aspect + 0.5), mirror(rad * sin(fa) + 0.5)
    return CMix(A(uu, vv), B(uu, vv), smooth(0.35, 0.65, t))


@transition("sweep", "Colour sweep", "Basic", "A band of colour sweeps across, swapping the shots behind it.",
            "A clean, colourful wipe for upbeat edits.", ["sweep", "colour wipe", "bar", "band"], (0.6, 0.2, 2.0),
            [COL("color", "Colour", "#ffffff", simple=True), R("width", "Band width", 0.04, 0.5, 0.14),
             EN("dir", "Direction", [("right", "Left to right"), ("left", "Right to left"), ("down", "Top to bottom"), ("up", "Bottom to top")])])
def _sweep(t):
    """A colour band travels across; ahead of it is the first shot, behind it the next."""
    pos = Switch("dir", [u, 1.0 - u, v, 1.0 - v])
    w = p("width")
    lead = t * (1.0 + w)
    trail = lead - w
    to_a = smooth(trail, trail + 1e-3, pos)                                   # 0 behind (next shot), 1 ahead (first shot)
    band = clamp(smooth(trail, trail + 1e-3, pos) - smooth(lead, lead + 1e-3, pos), 0.0, 1.0)
    return CMix(CMix(B(), A(), to_a), Solid(pcol("color")), band)


@transition("glowfade", "Glow fade", "Cinematic", "A crossfade that blooms bright through the middle.",
            "A dreamy change for soft, emotional moments.", ["glow", "bloom", "fade", "light"], (0.7, 0.2, 2.5),
            [R("amount", "Bloom", 0, 1, 0.7)])
def _glowfade(t):
    """The two shots crossfade and the picture brightens most at the midpoint."""
    return Screen(CMix(A(), B(), t), WHITE, bell(t) * p("amount"))


@transition("duofade", "Duotone fade", "Stylise", "The crossfade passes through two colours at the midpoint.",
            "A stylish, graphic change for music and titles.", ["duotone", "two tone", "colour", "fade"], (0.7, 0.2, 2.5),
            [COL("dark", "Shadows", "#241a4a", simple=True), COL("light", "Highlights", "#ff6aa0", simple=True), R("amount", "Strength", 0, 1, 0.8)])
def _duofade(t):
    """A and B crossfade, and at the middle the blend is mapped to two colours by brightness."""
    blend = CMix(A(), B(), t)
    duo = CMix(Solid(pcol("dark")), Solid(pcol("light")), Luma(blend))
    return CMix(blend, duo, bell(t) * p("amount"))


MEASURED_MS = {"dissolve": 61, "dip": 42, "luma": 82, "dream": 1774, "leak": 106, "burn": 1091, "whip": 1706, "slide": 384,
               "sweep": 70, "glowfade": 66, "duofade": 78,
               "zoom": 1229, "roll": 935, "shake": 219, "rgb": 2088, "tear": 995, "pixel": 143, "blocks": 1250, "signature": 773,
               "ripple": 676, "shockwave": 677, "melt": 634, "wipe": 95, "shape": 88, "clock": 90, "blinds": 80, "mosaic": 94,
               "cube": 729, "flip": 382, "impact": 438,
               # batch 2, scaled to the same machine by re-timing dissolve, slide and rgb
               "strobe": 44, "doors": 418, "quarters": 373, "strips": 385, "card": 269, "fall": 327, "swirl": 523, "wave": 443,
               "vhs": 1147, "static": 169, "glow": 995, "dots": 78, "tileflip": 610,
               # batch 3, scaled the same way (2026-12-04)
               "blur": 2011, "zoomblur": 1020, "shatter": 1142, "pageturn": 543, "kaleido": 624}
for _x in CATALOGUE:
    _ms = MEASURED_MS.get(_x["id"])
    _x["perf"] = "light" if _ms is not None and _ms < 300 else "medium" if _ms is not None and _ms <= 1000 else "heavy"
    _x["frame_ms_1080p_2core"] = _ms
BY_ID = {x["id"]: x for x in CATALOGUE}

# ------------------------------------------------------------------------------------------------ running it
def defaults(tid):
    d = {"ease": 1}
    for prm in BY_ID[tid]["params"]:
        d[prm["id"]] = prm["default"]
    return d


def clean_params(tid, params):
    """Valid values only (unknown keys dropped, ranges clamped, enums by index, colours as #rrggbb)."""
    out = defaults(tid)
    params = params if isinstance(params, dict) else {}
    if "ease" in params:
        try:
            out["ease"] = min(max(int(params["ease"]), 0), len(EASES) - 1)
        except (TypeError, ValueError):
            pass
    for prm in BY_ID[tid]["params"]:
        if prm["id"] not in params:
            continue
        val = params[prm["id"]]
        try:
            if prm["kind"] == "range":
                val = min(max(float(val), prm["min"]), prm["max"])
                out[prm["id"]] = float(round(val)) if prm["step"] >= 1 else val  # whole numbers stay whole (seeds, counts)
            elif prm["kind"] == "enum":
                out[prm["id"]] = min(max(int(val), 0), len(prm["options"]) - 1)
            elif prm["kind"] == "color":
                h = str(val).lstrip("#")
                int(h, 16)
                if len(h) == 6:
                    out[prm["id"]] = "#" + h.lower()
        except (TypeError, ValueError):
            pass
    return out


_BODIES = {}


def _body(tid):
    if tid not in _BODIES:
        item = BY_ID[tid]
        body = item["build"](ease(r) if item["eased"] else r)
        body.warm()
        _BODIES[tid] = body
    return _BODIES[tid]


class Frame:
    """Evaluation state for rows y0..y1 of one output frame (or a single row / column of it)."""

    def __init__(self, params, A, B, prog, y0, y1, shape=None):
        self.params, self.A, self.B, self.prog = params, A, B, float(prog)
        self.H, self.W = A.shape[:2]
        self.y0, self.y1 = y0, y1
        self.shape = shape or (y1 - y0, self.W)
        self.cache = {}

    def line(self, node, axis):
        """Evaluate a coordinate that depends on one axis only: an array along that axis, or a number."""
        sub = Frame(self.params, self.A, self.B, self.prog, self.y0, self.y1 if axis == "y" else self.y0 + 1,
                    (1, self.W) if axis == "x" else (self.y1 - self.y0, 1))
        val = node.np(sub)
        return val if _isnum(val) else np.asarray(val, dtype=np.float32).reshape(-1)

    def sample_sep(self, src, ux, vy):
        img = self.A if src == "A" else self.B
        H, W = self.H, self.W
        ux = np.broadcast_to(np.asarray(ux, dtype=np.float32), (W,))
        vy = np.broadcast_to(np.asarray(vy, dtype=np.float32), (self.y1 - self.y0,))
        x = np.clip(np.clip(ux, 0.0, 1.0) * W - 0.5, 0.0, W - 1.0)
        y = np.clip(np.clip(vy, 0.0, 1.0) * H - 0.5, 0.0, H - 1.0)
        x0, y0 = x.astype(np.int32), y.astype(np.int32)
        fx, fy = x - x0, y - y0
        same_rows = not fy.any() and y0[0] == self.y0 and y0[-1] == self.y1 - 1 and (len(y0) < 2 or (np.diff(y0) == 1).all())
        rows = img[self.y0:self.y1] if same_rows else img[y0]
        if fy.any():
            rows = rows + (img[np.minimum(y0 + 1, H - 1)] - rows) * fy[:, None, None]
        out = rows[:, x0]
        if fx.any():
            out = out + (rows[:, np.minimum(x0 + 1, W - 1)] - out) * fx[None, :, None]
        return out

    def var(self, name):
        if name == "r": return self.prog
        if name == "a": return self.W / self.H
        if name == "W": return float(self.W)
        if name == "H": return float(self.H)
        if name == "u":
            return np.broadcast_to(((np.arange(self.shape[1], dtype=np.float32) + 0.5) / self.W)[None, :], self.shape)
        return np.broadcast_to(((np.arange(self.y0, self.y0 + self.shape[0], dtype=np.float32) + 0.5) / self.H)[:, None], self.shape)

    def rows(self, src):
        return (self.A if src == "A" else self.B)[self.y0:self.y1]

    def sample(self, src, u, v):
        """Bilinear, clamped to the edge: the same as WebGL's LINEAR + CLAMP_TO_EDGE."""
        img = self.A if src == "A" else self.B
        H, W = self.H, self.W
        u = np.broadcast_to(np.asarray(u, dtype=np.float32), self.shape)
        v = np.broadcast_to(np.asarray(v, dtype=np.float32), self.shape)
        x = np.clip(np.clip(u, 0.0, 1.0) * W - 0.5, 0.0, W - 1.0)
        y = np.clip(np.clip(v, 0.0, 1.0) * H - 0.5, 0.0, H - 1.0)
        x0, y0 = x.astype(np.int32), y.astype(np.int32)
        fx, fy = (x - x0)[..., None], (y - y0)[..., None]
        x1, y1 = np.minimum(x0 + 1, W - 1), np.minimum(y0 + 1, H - 1)
        flat = img.reshape(-1, 3)
        r0, r1 = y0 * W, y1 * W
        top = flat[r0 + x0]
        top += (flat[r0 + x1] - top) * fx
        bot = flat[r1 + x0]
        bot += (flat[r1 + x1] - bot) * fx
        return top + (bot - top) * fy


_POOL = None


def render_frame(tid, params, A, B, prog, workers=None):
    """One output frame (h, w, 3 float32 RGB 0..1) at raw progress `prog` from frames A and B (same shape)."""
    global _POOL
    params = clean_params(tid, params)
    body = _body(tid)
    H = A.shape[0]
    workers = workers or min(16, os.cpu_count() or 2)
    step = max(16, -(-H // workers))
    spans = [(y, min(H, y + step)) for y in range(0, H, step)]

    def run(span):
        ev = Frame(params, A, B, prog, *span)
        with np.errstate(all="ignore"):
            out = body.np(ev)
            out = np.broadcast_to(np.asarray(out, dtype=np.float32), (span[1] - span[0], A.shape[1], 3))
            return np.clip(np.nan_to_num(out), 0.0, 1.0)
    if len(spans) == 1:
        return run(spans[0])
    if _POOL is None:
        _POOL = ThreadPoolExecutor(max_workers=min(16, os.cpu_count() or 2), thread_name_prefix="transition")
    return np.concatenate(list(_POOL.map(run, spans)), axis=0)


# BT.709, limited range
def yuv_to_rgb(y, u, v):
    Y = (y.astype(np.float32) - 16.0) / 219.0
    Cb = (u.astype(np.float32) - 128.0) / 224.0
    Cr = (v.astype(np.float32) - 128.0) / 224.0
    out = np.empty(y.shape + (3,), dtype=np.float32)
    out[..., 0] = Y + 2 * (1 - KR) * Cr
    out[..., 1] = Y - (2 * KB * (1 - KB) / KG) * Cb - (2 * KR * (1 - KR) / KG) * Cr
    out[..., 2] = Y + 2 * (1 - KB) * Cb
    return out


def rgb_to_yuv(rgb):
    Y = rgb[..., 0] * KR + rgb[..., 1] * KG + rgb[..., 2] * KB
    Cb = (rgb[..., 2] - Y) / (2 * (1 - KB))
    Cr = (rgb[..., 0] - Y) / (2 * (1 - KR))
    planes = (16.0 + 219.0 * Y, 128.0 + 224.0 * Cb, 128.0 + 224.0 * Cr)
    return [np.clip(np.rint(p), 0, 255).astype(np.uint8) for p in planes]


def plan(segs, trs, dur, fps):
    """Which cuts get a transition, and how long each really is.

    segs: [(a, b, speed)] in clip time; trs[k]: the transition after segment k (or None). A transition is centred
    on its cut and uses footage beyond the cut on both sides (handles), so the edit's length doesn't change. It's
    shortened when the clip has no footage past the cut, and each part gives at most half its length to each side.
    Lengths are whole, even numbers of frames. Returns [{k, id, params, frames, d, wanted}]."""
    out = []
    for k in range(len(segs) - 1):
        tr = trs[k] if k < len(trs) else None
        if not tr or tr.get("id") not in BY_ID:
            continue
        (a0, b0, s0), (a1, b1, s1) = segs[k], segs[k + 1]
        wanted = float(tr.get("dur") or BY_ID[tr["id"]]["duration"]["default"])
        d = min(wanted, 2 * (dur - b0) / s0, 2 * a1 / s1, (b0 - a0) / s0 - 2 / fps, (b1 - a1) / s1 - 2 / fps)
        frames = int(d * fps / 2) * 2
        if frames >= 2:
            out.append({"k": k, "id": tr["id"], "params": clean_params(tr["id"], tr.get("params")),
                        "frames": frames, "d": frames / fps, "wanted": wanted})
    return out


def _read_frames(proc, w, h, n):
    size = w * h * 3
    frames = []
    for _ in range(n):
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        p = np.frombuffer(buf, dtype=np.uint8).reshape(3, h, w)
        frames.append(yuv_to_rgb(p[0], p[1], p[2]))
    return frames


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a + 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def build_mask(mask, w, h):
    """A coverage array (h, w) in 0..1: 1 where the effect shows, 0 where the original shows. Shapes: linear (one side
    of a line), mirror (a band), circle/ellipse, rectangle. Matches fxMask in ui/js/effects.js."""
    if not mask:
        return None
    shape = mask.get("shape", "circle")
    cx, cy = float(mask.get("x", 0.5)), float(mask.get("y", 0.5))
    size = max(0.02, float(mask.get("size", 0.5)))
    ratio = max(0.1, float(mask.get("ratio", 1.0)))
    feather = min(max(float(mask.get("feather", 0.2)), 0.0), 1.0)
    ang = math.radians(float(mask.get("angle", 0.0)))
    aspect = w / h
    ys, xs = np.mgrid[0:h, 0:w]
    X = ((xs + 0.5) / w - cx) * aspect
    Y = (ys + 0.5) / h - cy
    ca, sa = math.cos(ang), math.sin(ang)
    Xr, Yr = X * ca + Y * sa, -X * sa + Y * ca
    if shape == "linear":
        fw = feather * 0.5 + 1e-3
        cov = _smoothstep(-fw, fw, Yr)
    elif shape == "mirror":
        fw = feather * size + 1e-3
        cov = 1.0 - _smoothstep(size - fw, size + fw, np.abs(Yr))
    elif shape == "rectangle":
        rx, ry = size, size * ratio
        d = np.maximum(np.abs(Xr) / rx, np.abs(Yr) / ry)
        cov = 1.0 - _smoothstep(1.0 - feather - 1e-3, 1.0, d)
    else:  # circle / ellipse
        rx, ry = size, size * ratio
        d = np.sqrt((Xr / rx) ** 2 + (Yr / ry) ** 2)
        cov = 1.0 - _smoothstep(1.0 - feather - 1e-3, 1.0, d)
    if mask.get("invert"):
        cov = 1.0 - cov
    return cov.astype(np.float32)


def _blend_mask(orig, eff, cov):
    c = cov[:, :, None]  # orig and eff are (h, w, 3); cov is (h, w)
    return orig * (1.0 - c) + eff * c


def _interp_params(base, pk, p):
    """base params with the keyframed ones interpolated at progress p (0..1 within the effect). pk is sorted
    [(p, params)]; numbers are eased linearly, anything else takes the keyframe at or before p."""
    if not pk:
        return base
    if p <= pk[0][0]:
        kp = pk[0][1]
    elif p >= pk[-1][0]:
        kp = pk[-1][1]
    else:
        kp = pk[0][1]
        for (p0, a), (p1, b) in zip(pk, pk[1:]):
            if p0 <= p <= p1:
                f = (p - p0) / (p1 - p0) if p1 > p0 else 0.0
                kp = {}
                for k in set(a) | set(b):
                    va, vb = a.get(k), b.get(k)
                    kp[k] = va + (vb - va) * f if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and not isinstance(va, bool) else (a[k] if k in a else b[k])
                break
    return {**base, **kp}


def render_passes(ff_path, src, passes, start, n, fps, w, h, out, encoder_args, progress=None, cancelled=lambda: False):
    """n frames of `src` from `start` seconds (already at the export's size and rate) through one or more one-picture
    formulas in turn; passes = [(id, params, progress at the first frame, progress after the last)]."""
    dec = subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, start):.4f}", "-i", str(src),
                            "-an", "-sn", "-vf", f"fps={fps},scale={w}:{h},format=yuv444p", "-frames:v", str(n),
                            "-f", "rawvideo", "-pix_fmt", "yuv444p", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_no_window())
    enc = subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv444p",
                            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *encoder_args, str(out)],
                           stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_no_window())
    last = None
    try:
        size = w * h * 3
        prepared = []
        for pid, params, q0, q1, *rest in passes:
            pk = rest[0] if rest else None
            cov = build_mask(rest[1], w, h) if len(rest) > 1 and rest[1] else None
            prepared.append((pid, params, q0, q1, pk, cov))
        passes = prepared
        for i in range(n):
            if cancelled():
                raise InterruptedError
            raw = dec.stdout.read(size)
            if len(raw) == size:
                p_ = np.frombuffer(raw, np.uint8).reshape(3, h, w)
                last = yuv_to_rgb(p_[0], p_[1], p_[2])
            if last is None:
                raise RuntimeError("Couldn't read the frames for an effect")
            rgb = last
            for pid, params, q0, q1, pk, cov in passes:
                p = q0 + (q1 - q0) * i / n
                pf = _interp_params(params, pk, p) if pk else params
                eff = render_frame(pid, pf, rgb, rgb, p)
                rgb = _blend_mask(rgb, eff, cov) if cov is not None else eff
            enc.stdin.write(b"".join(q.tobytes() for q in rgb_to_yuv(rgb)))
            if progress:
                progress((i + 1) / n)
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError(enc.stderr.read().decode(errors="replace")[-400:])
    finally:
        dec.kill()
        if enc.poll() is None:
            enc.kill()


def render_single(ff_path, src, anim_id, params, start, speed, n, fps, geometry, w, h, out, encoder_args, flip="",
                  progress=None, cancelled=lambda: False):
    """Render an animation (one picture) to `out`: n frames from `start` (source seconds) at `speed`, frame k at progress k/n."""
    vf = f"setpts=(PTS-STARTPTS)/{speed:.6f},fps={fps}" + (f",{flip}" if flip else "") + \
        (f",{geometry.replace('@', 'g')}" if geometry else "") + f",scale={w}:{h},format=yuv444p"
    dec = subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, start):.4f}", "-i", str(src),
                            "-an", "-sn", "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "yuv444p", "-"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_no_window())
    enc = subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv444p",
                            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *encoder_args, str(out)],
                           stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_no_window())
    last = None
    try:
        frame_bytes = w * h * 3
        for i in range(n):
            if cancelled():
                raise InterruptedError
            raw = dec.stdout.read(frame_bytes)
            if len(raw) == frame_bytes:
                p_ = np.frombuffer(raw, np.uint8).reshape(3, h, w)
                last = yuv_to_rgb(p_[0], p_[1], p_[2])
            if last is None:
                raise RuntimeError("Couldn't read the frames for an animation")
            rgb = render_frame(anim_id, params, last, last, i / n)
            enc.stdin.write(b"".join(q.tobytes() for q in rgb_to_yuv(rgb)))
            if progress:
                progress((i + 1) / n)
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError(enc.stderr.read().decode(errors="replace")[-400:])
    finally:
        dec.kill()
        if enc.poll() is None:
            enc.kill()


def render_clip(ff_path, src, item, a_start, a_speed, b_start, b_speed, fps, geometry, w, h, out, encoder_args,
                progress=None, cancelled=lambda: False, flips=("", "")):
    """Render one transition to `out`: decode its two windows, run the formula on every frame, encode losslessly."""
    n = item["frames"]

    def decoder(start, speed, flip):
        vf = f"setpts=(PTS-STARTPTS)/{speed:.6f},fps={fps}" + (f",{flip}" if flip else "") + (f",{geometry.replace('@', 'g')}" if geometry else "") + f",scale={w}:{h},format=yuv444p"
        return subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, start):.4f}", "-i", str(src),
                                 "-an", "-sn", "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "yuv444p", "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_no_window())
    da, db = decoder(a_start, a_speed, flips[0]), decoder(b_start, b_speed, flips[1])
    fa, fb = [], []
    ta = threading.Thread(target=lambda: fa.extend(_read_frames(da, w, h, n)))
    tb = threading.Thread(target=lambda: fb.extend(_read_frames(db, w, h, n)))
    ta.start(); tb.start(); ta.join(); tb.join()
    da.wait(); db.wait()
    if not fa or not fb:
        raise RuntimeError("Couldn't read the frames around a transition")
    fa += [fa[-1]] * (n - len(fa))
    fb += [fb[-1]] * (n - len(fb))
    enc = subprocess.Popen([ff_path, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv444p",
                            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *encoder_args, str(out)],
                           stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_no_window())
    try:
        for i in range(n):
            if cancelled():
                raise InterruptedError
            rgb = render_frame(item["id"], item["params"], fa[i], fb[i], i / n)
            enc.stdin.write(b"".join(p.tobytes() for p in rgb_to_yuv(rgb)))
            if progress:
                progress((i + 1) / n)
        enc.stdin.close()
        err = enc.stderr.read().decode(errors="ignore")
        if enc.wait() != 0:
            raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else "Couldn't encode a transition")
    finally:
        if enc.poll() is None:
            enc.kill()


def _no_window():
    if os.name == "nt":
        return {"creationflags": 0x08000000}
    return {}


GLSL_HEAD = """#version 300 es
precision highp float;
uniform sampler2D uA, uB;
uniform vec4 cropA, cropB;   // where the frame sits in each video texture (x, y, w, h; 0..1)
uniform vec2 res;            // frame size in pixels
uniform float prog;          // raw progress 0..1
uniform float p_ease;
in vec2 vuv;
out vec4 outColor;
vec3 smpA(vec2 p) { p = clamp(p, 0.0, 1.0); return texture(uA, cropA.xy + p * cropA.zw).rgb; }
vec3 smpB(vec2 p) { p = clamp(p, 0.0, 1.0); return texture(uB, cropB.xy + p * cropB.zw).rgb; }
float perm(float x) { return mod((34.0 * x + 1.0) * x, 289.0); }
float smoothc(float e0, float e1, float x) { return 0.5 - 0.5 * cos(3.14159265 * clamp((x - e0) / (e1 - e0), 0.0, 1.0)); }
"""


def _shared_locals(body):
    """GLSL for a formula with every sub-expression used more than once computed once into a local variable.
    Formulas reuse the same Python node in many places (a particle's offset, a tile index...); written out in full each
    time the shader would be hundreds of kilobytes. Returns (local declarations, the body expression)."""
    counts, order, seen = {}, [], set()

    def walk(n):
        for k in n.kids():
            counts[id(k)] = counts.get(id(k), 0) + 1
            if id(k) not in seen:
                seen.add(id(k))
                walk(k)
                order.append(k)  # children before parents
    walk(body)
    lines, patched = [], []
    try:
        for n in order:
            if counts[id(n)] < 2 or isinstance(n, (Const, Var, Param)):
                continue
            code = n.gl()
            if len(code) < 24:
                continue
            name = f"s{len(lines)}"
            lines.append(f"  {'vec3' if n.colour else 'float'} {name} = {code};")
            n.gl = (lambda nm: (lambda: nm))(name)
            patched.append(n)
        return "\n".join(lines), body.gl()
    finally:
        for n in patched:
            del n.gl


def glsl(tid):
    item = BY_ID[tid]
    uniforms = [f"uniform {'vec3' if prm['kind'] == 'color' else 'float'} p_{prm['id']};" for prm in item["params"]]
    decls, expr = _shared_locals(_body(tid))
    return (GLSL_HEAD + "\n".join(uniforms) +
            f"\nvoid main() {{\n  vec2 uv = vuv;\n{decls}\n  vec3 c = {expr};\n  outColor = vec4(clamp(c, 0.0, 1.0), 1.0);\n}}\n")


def catalogue():
    """What the editor needs: metadata, parameters and the preview shader of every transition."""
    out = []
    for item in CATALOGUE:
        meta = {k: v for k, v in item.items() if k not in ("build", "builtin")}
        meta["glsl"] = glsl(item["id"])
        meta["preview"] = "WebGL 2 shader"
        meta["export"] = "numpy renderer, same formula, lossless intermediate"
        out.append(meta)
    return {"transitions": out, "eases": [list(e) for e in EASES],
            "families": list(dict.fromkeys(x["family"] for x in CATALOGUE)), "export_ready": np is not None}
