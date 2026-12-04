"""Keyframes for texts and images: position, size and rotation at moments in time, eased between (smoothstep),
held before the first and after the last. Same rule as ui/js/keyframes.js."""

PROPS = ("x", "y", "s", "rot", "o")
DEFAULT = {"o": 1.0}  # keyframes made before opacity was keyed have no "o"


def at(item, t):
    """The item with its keyframed values at clip time t (unchanged if it has no keyframes)."""
    keys = sorted((k for k in item.get("keys") or [] if isinstance(k, dict)), key=lambda k: float(k.get("t", 0)))
    if not keys:
        return item
    size = "w" if item.get("asset") is not None and item.get("w") is not None else "scale"

    def pick(k):
        return dict(item, x=float(k["x"]), y=float(k["y"]), rot=float(k.get("rot", 0)), opacity=float(k.get("o", 1)), **{size: float(k.get("s", 1))})
    if t <= float(keys[0]["t"]):
        return pick(keys[0])
    if t >= float(keys[-1]["t"]):
        return pick(keys[-1])
    i = next(i for i, k in enumerate(keys) if float(k["t"]) > t)
    a, b = keys[i - 1], keys[i]
    f = (t - float(a["t"])) / max(float(b["t"]) - float(a["t"]), 1e-6)
    f = f * f * (3 - 2 * f)
    def val(k, p):
        return float(k.get(p, DEFAULT.get(p, 0.0)))
    return pick({p: val(a, p) + (val(b, p) - val(a, p)) * f for p in PROPS} | {"t": t})
