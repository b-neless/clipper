"""Colour: looks (filters) and adjustments, turned into one 3D lookup table.

The editor shows the video through this exact table (a WebGL 3D texture, trilinear) and the export applies the same
table with FFmpeg's lut3d (trilinear), so what you see is what you export. Values are worked on as they're stored
(sRGB-encoded 0..1); exposure and white balance are done in linear light.

A project's colour settings: {"look": id, "intensity": 0..1, "temp", "tint", "saturation", "exposure", "contrast",
"highlights", "shadows", "whites", "blacks", "fade"} with the sliders -1..1 (fade 0..1). Older projects stored
{"preset", "brightness", "contrast" (multiplier), "saturation" (multiplier)}; normalise() maps those across.
"""

import base64

import numpy as np

N = 33
SLIDERS = ["temp", "tint", "saturation", "exposure", "contrast", "highlights", "shadows", "whites", "blacks", "fade"]

# Looks: their own settings, plus optional split toning (shadow / highlight tints, 0..1 amounts) and mono.
LOOKS = {
    "none": ("None", {}),
    "vivid": ("Vivid", {"saturation": 0.35, "contrast": 0.12}),
    "punchy": ("Punchy", {"contrast": 0.3, "saturation": 0.2, "exposure": 0.04}),
    "cinematic": ("Teal and orange", {"contrast": 0.15, "saturation": -0.12, "split": ("#1e6f8a", "#f0a060", 0.22)}),
    "warm": ("Warm", {"temp": 0.45, "saturation": 0.05}),
    "golden": ("Golden hour", {"temp": 0.6, "tint": 0.1, "exposure": 0.05, "highlights": -0.15, "split": ("#5a3d2a", "#ffc070", 0.2)}),
    "cool": ("Cool", {"temp": -0.45}),
    "arctic": ("Arctic", {"temp": -0.6, "exposure": 0.08, "saturation": -0.2, "whites": 0.2}),
    "bw": ("Black and white", {"mono": True, "contrast": 0.12}),
    "noir": ("Noir", {"mono": True, "contrast": 0.55, "blacks": -0.3, "shadows": -0.2}),
    "sepia": ("Sepia", {"mono": True, "split": ("#3b2a1a", "#e8c68e", 0.55), "fade": 0.12}),
    "vintage": ("Vintage", {"fade": 0.35, "temp": 0.25, "saturation": -0.25, "split": ("#2f3a2e", "#f2d39b", 0.18)}),
    "faded": ("Faded", {"fade": 0.4, "contrast": -0.15, "saturation": -0.2}),
    "matte": ("Matte", {"fade": 0.55, "blacks": 0.1, "saturation": -0.05}),
    "pastel": ("Pastel", {"fade": 0.3, "exposure": 0.12, "contrast": -0.25, "saturation": -0.15, "split": ("#a6a3d6", "#ffd6e0", 0.15)}),
    "moody": ("Moody", {"exposure": -0.12, "saturation": -0.3, "contrast": 0.2, "split": ("#14303f", "#c9b9a0", 0.25)}),
    "night": ("Night", {"temp": -0.5, "exposure": -0.2, "saturation": -0.2, "split": ("#0b1640", "#9fb6ff", 0.2)}),
    "cyber": ("Neon city", {"contrast": 0.25, "saturation": 0.25, "split": ("#00a6c8", "#ff3fb4", 0.3)}),
    "forest": ("Forest", {"tint": -0.25, "saturation": 0.1, "shadows": 0.1, "split": ("#1c3a24", "#e6f0c0", 0.15)}),
    "sunset": ("Sunset", {"temp": 0.5, "tint": 0.3, "saturation": 0.15, "split": ("#3c1a4a", "#ff9a5a", 0.25)}),
    "ocean": ("Ocean", {"temp": -0.3, "tint": -0.1, "saturation": 0.15, "split": ("#073b4c", "#bdf2ff", 0.2)}),
    "desert": ("Desert", {"temp": 0.35, "saturation": -0.1, "fade": 0.12, "split": ("#5c3b1e", "#ffe0a8", 0.2)}),
    "bleach": ("Bleach bypass", {"saturation": -0.55, "contrast": 0.4, "whites": 0.1}),
    "cross": ("Cross process", {"contrast": 0.15, "saturation": 0.2, "split": ("#003a78", "#fff06a", 0.3)}),
    "film": ("Film", {"fade": 0.15, "temp": 0.12, "contrast": 0.08, "split": ("#25443a", "#f6dcb4", 0.15)}),
    "retro": ("Retro", {"fade": 0.3, "temp": 0.35, "tint": 0.1, "saturation": -0.1, "split": ("#3a2b5a", "#ffe08a", 0.25)}),
    "dreamy": ("Dreamy", {"exposure": 0.12, "contrast": -0.2, "highlights": 0.15, "temp": 0.15, "fade": 0.12}),
    "crisp": ("Crisp", {"contrast": 0.25, "whites": 0.15, "blacks": -0.15, "saturation": 0.1}),
    # more, after going through CapCut's Mono, Movies, Night, Portrait and Landscape filters (our own grades)
    "monocool": ("Cool mono", {"mono": True, "contrast": 0.1, "split": ("#1a2a40", "#dce8ff", 0.25)}),
    "monowarm": ("Warm mono", {"mono": True, "split": ("#2e2218", "#f3e2c8", 0.3), "fade": 0.06}),
    "monohard": ("Hard mono", {"mono": True, "contrast": 0.8, "blacks": -0.4, "whites": 0.3}),
    "silver": ("Silver", {"mono": True, "contrast": -0.15, "fade": 0.2, "exposure": 0.06}),
    "bronze": ("Bronze", {"mono": True, "split": ("#2a1608", "#ffb46a", 0.6), "contrast": 0.15}),
    "deepcyan": ("Deep cyan", {"temp": -0.3, "tint": -0.15, "contrast": 0.2, "saturation": -0.1, "split": ("#003a44", "#b8fff0", 0.25)}),
    "digital": ("Digital green", {"tint": -0.5, "saturation": -0.3, "contrast": 0.25, "split": ("#062a12", "#b6ffb0", 0.3)}),
    "urban": ("Urban grey", {"saturation": -0.5, "contrast": 0.2, "temp": -0.1, "fade": 0.1}),
    "pulp": ("Pulp", {"temp": 0.3, "contrast": 0.3, "saturation": 0.15, "split": ("#3a1010", "#ffd08a", 0.25)}),
    "pinkhaze": ("Pink haze", {"fade": 0.25, "tint": 0.35, "exposure": 0.08, "contrast": -0.15, "split": ("#5a3a6a", "#ffd0e6", 0.2)}),
    "purpledusk": ("Purple dusk", {"temp": -0.2, "tint": 0.4, "exposure": -0.08, "split": ("#2a0f4a", "#ffb0e0", 0.3)}),
    "coldmist": ("Cold mist", {"temp": -0.45, "fade": 0.25, "contrast": -0.1, "saturation": -0.25}),
    "goldnight": ("Gold and teal night", {"contrast": 0.2, "saturation": 0.15, "split": ("#06303a", "#ffb347", 0.35)}),
    "greennight": ("Green night", {"tint": -0.35, "temp": -0.2, "exposure": -0.1, "split": ("#062a24", "#a0ffcf", 0.25)}),
    "softglow": ("Soft glow", {"exposure": 0.08, "contrast": -0.12, "highlights": 0.12, "temp": 0.12, "fade": 0.08, "saturation": -0.05}),
    "landscape": ("Vivid landscape", {"saturation": 0.4, "contrast": 0.15, "tint": -0.1, "split": ("#0a2a4a", "#fff0b0", 0.12)}),
    # more, after going through CapCut's Food, Travel, Portrait, Fashion, Seasons and Film-stock filters (our own grades)
    "food": ("Food", {"temp": 0.3, "saturation": 0.3, "contrast": 0.12, "highlights": 0.08, "split": ("#4a2a10", "#ffdca0", 0.14)}),
    "cafe": ("Cafe", {"temp": 0.38, "fade": 0.18, "saturation": -0.08, "contrast": 0.06, "split": ("#3a2416", "#f4dcbe", 0.2)}),
    "travel": ("Travel", {"saturation": 0.28, "contrast": 0.14, "tint": -0.08, "whites": 0.1, "split": ("#0c3a52", "#ffe6a6", 0.14)}),
    "vlog": ("Vlog", {"contrast": 0.1, "saturation": 0.12, "highlights": 0.08, "temp": 0.1, "fade": 0.06}),
    "portrait": ("Portrait", {"temp": 0.14, "saturation": -0.06, "highlights": 0.1, "contrast": -0.06, "split": ("#3a2a28", "#ffe4d2", 0.16)}),
    "glam": ("Glam", {"exposure": 0.08, "contrast": 0.08, "saturation": 0.08, "highlights": 0.12, "whites": 0.12, "split": ("#4a2838", "#ffe0ec", 0.12)}),
    "fashion": ("Fashion", {"saturation": -0.12, "contrast": 0.22, "whites": 0.15, "blacks": -0.1, "temp": -0.06}),
    "clean": ("Clean", {"exposure": 0.06, "contrast": 0.06, "whites": 0.1, "saturation": -0.04}),
    "autumn": ("Autumn", {"temp": 0.4, "tint": 0.08, "saturation": 0.14, "contrast": 0.1, "split": ("#3a1c0a", "#ffbe6a", 0.24)}),
    "spring": ("Spring", {"tint": -0.12, "exposure": 0.08, "saturation": 0.18, "highlights": 0.08, "split": ("#1e3a24", "#ffe8c0", 0.12)}),
    "winter": ("Winter", {"temp": -0.4, "saturation": -0.12, "contrast": 0.08, "whites": 0.14, "split": ("#123050", "#e4f2ff", 0.18)}),
    "summer": ("Summer", {"temp": 0.22, "saturation": 0.26, "exposure": 0.06, "contrast": 0.08, "split": ("#0e3a52", "#fff0b8", 0.12)}),
    "kodak": ("Kodak", {"temp": 0.2, "saturation": 0.16, "contrast": 0.12, "fade": 0.08, "split": ("#2a3a18", "#ffe2b0", 0.16)}),
    "fuji": ("Fuji", {"temp": -0.08, "tint": -0.1, "saturation": 0.1, "contrast": 0.06, "split": ("#123a3a", "#f6e8c6", 0.14)}),
    "vhs": ("VHS colour", {"saturation": 0.2, "contrast": -0.08, "fade": 0.2, "tint": 0.12, "split": ("#201050", "#ffd0b0", 0.22)}),
    "teal": ("Teal fade", {"temp": -0.25, "tint": -0.12, "fade": 0.2, "saturation": -0.08, "split": ("#0a3a44", "#dff6ff", 0.2)}),
}
LEGACY = {"bw": "bw", "vintage": "vintage", "cinematic": "cinematic", "warm": "warm", "cool": "cool", "punchy": "punchy",
          "faded": "faded", "vivid": "vivid", "none": "none"}


def normalise(c):
    """Today's settings from whatever a project stored (old projects had a preset and three multipliers)."""
    c = dict(c or {})
    out = {k: float(c.get(k, 0) or 0) for k in SLIDERS}
    out["look"] = c.get("look") or LEGACY.get(c.get("preset", "none"), "none")
    out["intensity"] = float(c.get("intensity", 1) if c.get("intensity") is not None else 1)
    if "look" not in c and any(k in c for k in ("brightness", "preset")):  # an old project
        out["exposure"] = float(c.get("brightness", 0) or 0) * 2.0
        out["contrast"] = float(c.get("contrast", 1) or 1) - 1.0
        out["saturation"] = float(c.get("saturation", 1) or 1) - 1.0
    for k in SLIDERS:
        out[k] = min(max(out[k], -1.0 if k != "fade" else 0.0), 1.0)
    out["intensity"] = min(max(out["intensity"], 0.0), 1.0)
    if out["look"] not in LOOKS:
        out["look"] = "none"
    return out


def is_identity(c):
    c = normalise(c)
    return (c["look"] == "none" or c["intensity"] <= 0.001) and all(abs(c[k]) < 1e-4 for k in SLIDERS)


def _hex(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


def _lin(c): return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
def _srgb(c): c = np.clip(c, 0, None); return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
def _luma(c): return c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722
def _smooth(e0, e1, x): t = np.clip((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t)


def _apply(c, s):
    """The adjustment model on an (..., 3) array of colours 0..1."""
    lin = _lin(c)
    lin = lin * 2.0 ** (s.get("exposure", 0) * 2.0)
    temp, tint = s.get("temp", 0), s.get("tint", 0)
    lin = lin * np.array([1 + 0.18 * temp, 1 - 0.1 * tint, 1 - 0.18 * temp], np.float32)
    c = np.clip(_srgb(lin), 0, 1)
    bp, wp = -0.12 * s.get("blacks", 0), 1 - 0.15 * s.get("whites", 0)
    c = np.clip((c - bp) / (wp - bp), 0, 1)
    L = _luma(c)[..., None]
    c = c + (s.get("highlights", 0) * 0.22 * _smooth(0.45, 1.0, L) + s.get("shadows", 0) * 0.22 * (1 - _smooth(0.0, 0.55, L)))
    k = s.get("contrast", 0)
    c = np.clip(c, 0, 1)
    c = c + (_smooth(0.0, 1.0, c) - c) * k * 1.6 if k > 0 else 0.5 + (c - 0.5) * (1 + k * 0.6)
    if s.get("mono"):
        c = np.repeat(_luma(c)[..., None], 3, axis=-1)
    L = _luma(c)[..., None]
    c = L + (c - L) * (1 + s.get("saturation", 0))
    split = s.get("split")
    if split:
        sh, hi, amt = _hex(split[0]), _hex(split[1]), split[2]
        L = np.clip(_luma(c)[..., None], 0, 1)
        tone = sh * (1 - L) + hi * L
        c = c + (tone - L) * amt * (1 - np.abs(L - 0.5))  # tint towards the shadow/highlight colours, keep brightness
    f = s.get("fade", 0)
    c = c * (1 - 0.28 * f) + 0.13 * f
    return np.clip(c, 0, 1)


def build(colour):
    """The table for a project's colour settings: (N, N, N, 3) float32 indexed [b, g, r]."""
    c = normalise(colour)
    g = np.linspace(0, 1, N, dtype=np.float32)
    b_, g_, r_ = np.meshgrid(g, g, g, indexing="ij")
    grid = np.stack([r_, g_, b_], axis=-1)
    look = dict(LOOKS[c["look"]][1])
    out = _apply(grid, look) if look else grid
    if c["intensity"] < 0.999:
        out = grid + (out - grid) * c["intensity"]
    adj = {k: c[k] for k in SLIDERS if abs(c[k]) > 1e-4}
    if adj:
        out = _apply(out, adj)
    return np.clip(out, 0, 1).astype(np.float32)


def cube_text(table):
    """The .cube file (red changes fastest, as the format requires)."""
    lines = ["TITLE \"Waver look\"", f"LUT_3D_SIZE {N}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    flat = table.reshape(-1, 3)
    lines += [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in flat]
    return "\n".join(lines) + "\n"


def for_editor(colour):
    """The table as bytes for a WebGL RGB8-style 3D texture (r fastest, then g, then b), base64, rounded exactly as
    the export's float table would be sampled."""
    t = build(colour)
    return {"n": N, "data": base64.b64encode(np.round(t * 255).astype(np.uint8).tobytes()).decode()}


def catalogue():
    return {"looks": [{"id": k, "name": v[0]} for k, v in LOOKS.items()], "sliders": SLIDERS}
