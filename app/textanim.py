"""Text animations: how a text comes in, goes out, or keeps moving (loop).

One table describes every animation; the editor gets the same table and runs the same formulas in JavaScript, so the
preview and the export agree. Each animation sets, for each letter (or for the whole text), a few properties as a
function of progress:
  alpha (0..1), dx/dy (in font-size units, right/down), scale, sx/sy (extra horizontal/vertical scale),
  rot (degrees, clockwise), blur (font-size units), wipe (0..1, how much of the text is uncovered, left to right).
In animations run progress 0 -> 1; Out animations are the same motion played backwards. Loops repeat a wave.
"""

import math

EASES = {
    "linear": lambda x: x,
    "out": lambda x: 1 - (1 - x) ** 3,
    "in": lambda x: x ** 3,
    "smooth": lambda x: 4 * x ** 3 if x < 0.5 else 1 - (2 - 2 * x) ** 3 / 2,
    "back": lambda x: 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2,
    "step": lambda x: 1.0 if x > 0 else 0.0,
}

# id, name, per ("text" or "letter"), stagger, ease, {prop: (from, to)}
MOTIONS = [
    ("fade", "Fade", "text", 0, "out", {"alpha": (0, 1)}),
    ("pop", "Pop", "text", 0, "back", {"scale": (0.3, 1), "alpha": (0, 1)}),
    ("rise", "Rise", "text", 0, "out", {"dy": (0.8, 0), "alpha": (0, 1)}),
    ("drop", "Drop", "text", 0, "back", {"dy": (-0.9, 0), "alpha": (0, 1)}),
    ("left", "Slide from left", "text", 0, "out", {"dx": (-1.6, 0), "alpha": (0, 1)}),
    ("right", "Slide from right", "text", 0, "out", {"dx": (1.6, 0), "alpha": (0, 1)}),
    ("shrink", "Shrink in", "text", 0, "out", {"scale": (2.4, 1), "alpha": (0, 1)}),
    ("spin", "Spin", "text", 0, "out", {"rot": (-180, 0), "scale": (0.2, 1), "alpha": (0, 1)}),
    ("flip", "Flip", "text", 0, "back", {"sy": (0, 1), "alpha": (0, 1)}),
    ("blur", "Blur", "text", 0, "out", {"blur": (0.35, 0), "alpha": (0, 1)}),
    ("wipe", "Wipe", "text", 0, "smooth", {"wipe": (0, 1)}),
    ("stretch", "Stretch", "text", 0, "back", {"sx": (0.2, 1), "alpha": (0, 1)}),
    ("typewriter", "Typewriter", "letter", 1.0, "step", {"alpha": (0, 1)}),
    ("letters", "Letters fade up", "letter", 0.75, "out", {"alpha": (0, 1), "dy": (0.35, 0)}),
    ("letterdrop", "Letters drop", "letter", 0.7, "back", {"dy": (-1.0, 0), "alpha": (0, 1)}),
    ("letterpop", "Letters pop", "letter", 0.7, "back", {"scale": (0, 1), "alpha": (0, 1)}),
    ("letterspin", "Letters spin", "letter", 0.65, "out", {"rot": (180, 0), "scale": (0.3, 1), "alpha": (0, 1)}),
    ("letterblur", "Letters blur in", "letter", 0.7, "out", {"blur": (0.3, 0), "alpha": (0, 1)}),
    # more from CapCut's text In/Out lists
    ("grow", "Scale up", "text", 0, "out", {"scale": (0, 1), "alpha": (0, 1)}),
    ("stamp", "Stamp", "text", 0, "back", {"scale": (2.2, 1), "alpha": (0, 1)}),
    ("swingin", "Swing in", "text", 0, "back", {"rot": (-30, 0), "dy": (-0.3, 0), "alpha": (0, 1)}),
    ("tumble", "Tumble", "text", 0, "out", {"rot": (120, 0), "dx": (-1.4, 0), "alpha": (0, 1)}),
    ("squeeze", "Squeeze", "text", 0, "back", {"sy": (2.2, 1), "sx": (0.3, 1), "alpha": (0, 1)}),
    ("blurzoom", "Blur zoom", "text", 0, "out", {"blur": (0.3, 0), "scale": (1.7, 1), "alpha": (0, 1)}),
    ("riseblur", "Rise and sharpen", "text", 0, "out", {"blur": (0.25, 0), "dy": (0.6, 0), "alpha": (0, 1)}),
    ("letterrise", "Letters rise", "letter", 0.7, "back", {"dy": (1.0, 0), "alpha": (0, 1)}),
    ("letterslide", "Letters slide in", "letter", 0.7, "out", {"dx": (1.4, 0), "alpha": (0, 1)}),
    ("letterflip", "Letters flip", "letter", 0.7, "back", {"sy": (0, 1), "alpha": (0, 1)}),
    ("letterstretch", "Letters stretch", "letter", 0.7, "back", {"sx": (0, 1), "alpha": (0, 1)}),
    ("letterzoom", "Letters shrink in", "letter", 0.7, "out", {"scale": (2.6, 1), "alpha": (0, 1)}),
    ("lettertumble", "Letters tumble", "letter", 0.6, "out", {"rot": (-90, 0), "dy": (-0.6, 0), "alpha": (0, 1)}),
    # a few more
    ("bounce", "Bounce", "text", 0, "back", {"dy": (-1.2, 0), "scale": (0.7, 1), "alpha": (0, 1)}),
    ("zoomrise", "Zoom rise", "text", 0, "out", {"scale": (0.4, 1), "dy": (0.6, 0), "alpha": (0, 1)}),
    ("roll", "Roll", "text", 0, "out", {"rot": (-360, 0), "scale": (0.3, 1), "alpha": (0, 1)}),
    ("letterwave", "Letters wave", "letter", 0.7, "out", {"dy": (0.9, 0), "rot": (18, 0), "alpha": (0, 1)}),
]

# id, name, per, {prop: (base, amplitude, kind)}: kind "sin" = base + amp * sin(phase), "abs" = base + amp * |sin|,
# "lin" = base + amp per cycle (keeps turning), "hash" = flicker
LOOPS = [
    ("pulse", "Pulse", "text", {"scale": (1, 0.08, "abs")}),
    ("wiggle", "Wiggle", "text", {"rot": (0, 7, "sin")}),
    ("bob", "Bob", "text", {"dy": (0, 0.12, "sin")}),
    ("flicker", "Flicker", "text", {"alpha": (1, 0.75, "hash")}),
    ("shake", "Shake", "text", {"dx": (0, 0.06, "hash"), "dy": (0, 0.06, "hash2")}),
    ("wave", "Wave", "letter", {"dy": (0, 0.18, "sin")}),
    ("jump", "Letters jump", "letter", {"dy": (0, -0.25, "abs")}),
    ("swing", "Swing", "text", {"rot": (0, 10, "sin"), "dx": (0, 0.05, "sin")}),
    ("float", "Float", "text", {"dy": (0, 0.08, "sin"), "rot": (0, 3, "sin")}),
    ("breathe", "Breathe", "text", {"scale": (1, 0.05, "sin"), "alpha": (0.85, 0.15, "sin")}),
    ("jelly", "Jelly", "text", {"sx": (1, 0.08, "sin"), "sy": (1, -0.08, "sin")}),
    ("spinloop", "Spin", "text", {"rot": (0, 360, "lin")}),
    ("lettershake", "Letters shake", "letter", {"dx": (0, 0.05, "hash"), "dy": (0, 0.05, "hash2")}),
    ("letterpulse", "Letters pulse", "letter", {"scale": (1, 0.2, "abs")}),
    ("tilt", "Letters rock", "letter", {"rot": (0, 12, "sin")}),
    ("swayloop", "Sway", "text", {"dx": (0, 0.14, "sin")}),
    ("hover", "Hover", "text", {"dy": (0, 0.1, "sin"), "scale": (1, 0.03, "sin")}),
    ("letterripple", "Letters ripple", "letter", {"dx": (0, 0.12, "sin")}),
    ("lettertick", "Letters tick", "letter", {"rot": (0, 9, "hash")}),
]

NEUTRAL = {"alpha": 1.0, "dx": 0.0, "dy": 0.0, "scale": 1.0, "sx": 1.0, "sy": 1.0, "rot": 0.0, "blur": 0.0, "wipe": 1.0}


def _hash(x):
    s = math.sin(x * 12.9898) * 43758.5453
    return s - math.floor(s)


def catalogue():
    items = []
    for mid, name, per, st, ease, props in MOTIONS:
        for kind in ("in", "out"):
            items.append({"id": f"{kind}_{mid}", "kind": kind, "name": name, "per": per, "stagger": st, "ease": ease,
                          "props": {k: list(v) for k, v in props.items()}, "duration": {"default": 0.6, "min": 0.1, "max": 5.0}})
    for lid, name, per, props in LOOPS:
        items.append({"id": f"loop_{lid}", "kind": "loop", "name": name, "per": per, "props": {k: list(v) for k, v in props.items()},
                      "speed": {"default": 1.5, "min": 0.2, "max": 8.0}})
    return items


BY_ID = {x["id"]: x for x in catalogue()}


def state(anim_id, p, i=0, n=1, t=0.0, speed=1.5):
    """Properties for letter i of n (or the whole text: i=0, n=1) at progress p (in/out) or time t seconds (loop)."""
    a = BY_ID.get(anim_id)
    out = dict(NEUTRAL)
    if not a:
        return out
    if a["kind"] == "loop":
        ph = t * speed * 2 * math.pi + (i * 0.55 if a["per"] == "letter" else 0.0)
        step = math.floor(t * speed * 8)
        for k, (base, amp, kind) in a["props"].items():
            if kind == "sin":
                out[k] = base + amp * math.sin(ph)
            elif kind == "abs":
                out[k] = base + amp * abs(math.sin(ph))
            elif kind == "lin":  # keeps going: amp per cycle
                out[k] = base + amp * ph / (2 * math.pi)
            elif k == "alpha":  # flicker: mostly on, sometimes dimmed
                out[k] = 1.0 if _hash(step) > 0.3 else 1.0 - amp
            else:  # random jitter, a new value 8 times per cycle
                out[k] = base + amp * (_hash(step + (31.0 if kind == "hash2" else 0.0) + i * 7.0) - 0.5) * 2
        return out
    q = p if a["kind"] == "in" else 1 - p
    st = a["stagger"]
    if a["per"] == "letter" and n > 1:
        q = min(max(q * (1 + st) - st * i / (n - 1), 0.0), 1.0) if st < 1 else min(max(q * n - i, 0.0), 1.0)
    else:
        q = min(max(q, 0.0), 1.0)
    e = EASES[a["ease"]](q)
    for k, (v0, v1) in a["props"].items():
        out[k] = v0 + (v1 - v0) * e
    if "alpha" in out:
        out["alpha"] = min(max(out["alpha"], 0.0), 1.0)
    return out
