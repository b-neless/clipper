"""Draws an editor text item for the export, laid out like the preview's CSS.

The preview draws a text as a block of lines (line-height 1.12) centred on (x, y) of the frame, rotated about its
middle, with a black outline (-webkit-text-stroke, of which half shows outside the letters) and an optional
rounded box behind each line. This mirrors that: same font file, size, line boxes, outline and box.

render() writes one still PNG centred on the text; render_frame() draws one frame of a text animation
(app/textanim.py) onto a transparent canvas the size of the video, the way the preview transforms the text or
each letter.
"""

import logging
import math
from pathlib import Path

log = logging.getLogger("textrender")

LINE_HEIGHT = 1.12


def font_px(t, w, h):
    """Font size in output pixels (the preview uses the same formula on its own frame size)."""
    return max(4.0, min(w, h) * float(t.get("size", 8)) / 100 * float(t.get("scale", 1) or 1))


def available():
    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _setup(t, w, h, font_file):
    from PIL import ImageFont
    size = max(4, round(font_px(t, w, h)))
    track = float(t.get("tracking", 0) or 0) * size  # letter spacing in px (CSS letter-spacing between letters)
    lh_factor = float(t.get("lh", 0) or 0) or LINE_HEIGHT
    try:
        font = ImageFont.truetype(str(font_file), size) if font_file else ImageFont.load_default(size)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default(size)
    case = t.get("case")
    text = str(t.get("text", ""))
    if case == "upper":
        text = text.upper()
    elif case == "lower":
        text = text.lower()
    elif case == "title":  # like CSS text-transform: capitalize (first letter of each word)
        import re as _re
        text = _re.sub(r"(?<![^\W_])([A-Za-z])", lambda m: m.group(1).upper(), text)
    lines = text.split("\n")
    asc, desc = font.getmetrics()
    lh = lh_factor * size
    widths = [font.getlength(line) + track * max(0, len(line) - 1) for line in lines]
    color = str(t.get("color", "#ffffff"))
    st = style_of(t)
    css_stroke = max(2.0, size * st["ow"]) if st["ow"] > 0 else 0.0  # the preview's -webkit-text-stroke width
    stroke = max(1, round(css_stroke / 2)) if css_stroke else 0
    extra = size * (st["ow2"] if st["o2"] else 0) + size * ((abs(st["sd"]) + st["sb"]) if st["shadow"] else 0) + size * (st["gs"] * 2 if st["glow"] else 0)
    return {"font": font, "size": size, "lines": lines, "asc": asc, "desc": desc, "lh": lh, "widths": widths, "track": track,
            "box_w": max(widths + [1.0]), "box_h": lh * len(lines), "stroke": stroke, "css_stroke": css_stroke, "style": st,
            "extra": math.ceil(extra), "background": bool(t.get("background")), "bubble": bubble_of(t),
            "fill": color if len(color.lstrip("#")) == 6 else "#ffffff"}


def bubble_of(t):
    """The bubble behind the text (one rounded shape around the whole block): colour, opacity, corner radius and padding
    (radius and padding are fractions of the font size). None when there's no bubble."""
    b = t.get("bubble")
    if not isinstance(b, dict):
        return None
    col = str(b.get("color", "#000000"))
    if len(col.lstrip("#")) != 6:
        col = "#000000"
    return {"color": col, "opacity": min(max(float(b.get("opacity", 0.55)), 0.0), 1.0),
            "radius": min(max(float(b.get("radius", 0.2)), 0.0), 1.0), "pad": min(max(float(b.get("pad", 0.3)), 0.0), 2.0)}


# Text style (CapCut's "Text effects"): outline colour and width, a second outer outline, a drop shadow, a glow and a
# two-colour gradient fill. The preview (ui/js/textstyle.js) draws the same with CSS. Widths are fractions of the font size.
STYLE_DEFAULTS = {"outline": "#000000", "ow": 1 / 14, "o2": "", "ow2": 0.06, "shadow": "", "sd": 0.08, "sb": 0.12,
                  "glow": "", "gs": 0.25, "fill2": ""}


def style_of(t):
    st = dict(STYLE_DEFAULTS)
    for k, v in (t.get("style") or {}).items():
        if k in st:
            st[k] = v if isinstance(STYLE_DEFAULTS[k], str) else float(v)
    for k in ("outline", "o2", "shadow", "glow", "fill2"):
        if st[k] and len(str(st[k]).lstrip("#")) != 6:
            st[k] = ""
    return st


def _rgba(hexc, a=255):
    h = str(hexc).lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def _draw_run(img, x, base, line, L):
    """Draw one line, letter by letter when there's tracking, else in one go."""
    if not L["track"]:
        _glyphs(img, (x, base), line, L)
        return
    top, bot = base - L["asc"], base + L["desc"]
    for ch in line:
        _glyphs(img, (x, base), ch, L, letter_box=(top, bot))
        x += L["font"].getlength(ch) + L["track"]


def _glyphs(img, xy, text, L, letter_box=None):
    """Draw text at xy (anchor: left of the baseline) with the style's outer outline, outline and fill (or gradient)."""
    from PIL import Image, ImageDraw, ImageFilter
    st, font = L["style"], L["font"]
    draw = ImageDraw.Draw(img)
    if st["o2"]:  # a wider outline underneath: the glyph grown by the outline and the extra width
        draw.text(xy, text, font=font, fill=_rgba(st["o2"]), anchor="ls", stroke_width=round(L["css_stroke"] / 2 + L["size"] * st["ow2"]),
                  stroke_fill=_rgba(st["o2"]))
    oc = _rgba(st["outline"], 217)
    if not st["fill2"]:
        draw.text(xy, text, font=font, fill=L["fill"], anchor="ls", stroke_width=L["stroke"], stroke_fill=oc if L["stroke"] else None)
        return
    # gradient: like CSS background-clip:text, the fill is see-through, so the outline shows across its whole width
    # (half inside the letters) and the gradient fills what's left; top colour = the text colour, bottom = fill2
    if L["stroke"]:
        draw.text(xy, text, font=font, fill=oc, anchor="ls", stroke_width=L["stroke"], stroke_fill=oc)
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).text(xy, text, font=font, fill=255, anchor="ls")
    k = L["stroke"]
    if k:
        mask = mask.filter(ImageFilter.MinFilter(2 * k + 1))
    x0, base = xy
    top, bot = (base - L["asc"], base + L["desc"]) if letter_box is None else letter_box
    grad = Image.new("RGBA", img.size)
    c1, c2 = _rgba(L["fill"]), _rgba(st["fill2"])
    span = max(bot - top, 1.0)
    col = Image.new("RGBA", (1, img.size[1]))
    for yy in range(img.size[1]):
        f = min(max((yy + 0.5 - top) / span, 0.0), 1.0)
        col.putpixel((0, yy), tuple(round(c1[i] + (c2[i] - c1[i]) * f) for i in range(4)))
    grad = col.resize(img.size, Image.NEAREST)
    img.paste(grad, (0, 0), mask)


def _effects(img, L):
    """Glow (two passes) then a drop shadow, each made from the picture so far, like CSS filter: drop-shadow() in order."""
    from PIL import Image, ImageFilter
    st, size = L["style"], L["size"]

    def drop(src, dx, dy, blur, colour):
        a = src.getchannel("A")
        if blur > 0.05:
            a = a.filter(ImageFilter.GaussianBlur(blur / 2))  # CSS blur radius = 2 x standard deviation
        layer = Image.new("RGBA", src.size, _rgba(colour, 0))
        r, g, b, _ = _rgba(colour)
        layer = Image.merge("RGBA", (Image.new("L", src.size, r), Image.new("L", src.size, g), Image.new("L", src.size, b), a))
        shifted = Image.new("RGBA", src.size, (0, 0, 0, 0))
        shifted.paste(layer, (round(dx), round(dy)))
        out = shifted
        out.alpha_composite(src)
        return out
    if st["glow"]:
        for _ in range(2):
            img = drop(img, 0, 0, st["gs"] * size, st["glow"])
    if st["shadow"]:
        img = drop(img, st["sd"] * size * 0.6, st["sd"] * size * 0.8, st["sb"] * size, st["shadow"])
    return img


def _draw_block(L, letters=None):
    """The text (or the given letters) on a transparent image with the text box centred. Returns (image, box origin)."""
    from PIL import Image, ImageDraw
    size, lh, asc, desc = L["size"], L["lh"], L["asc"], L["desc"]
    pad_x, pad_y, radius = 0.25 * size, 0.08 * size, 0.12 * size
    bub = L["bubble"]
    bub_pad = bub["pad"] * size if bub else 0
    margin = math.ceil(L["stroke"] + (pad_x if L["background"] else 0) + bub_pad + 0.3 * size) + L["extra"]
    W, H = math.ceil(L["box_w"] + 2 * margin), math.ceil(L["box_h"] + 2 * margin)
    W, H = W + W % 2, H + H % 2
    ox, oy = (W - L["box_w"]) / 2, (H - L["box_h"]) / 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if bub and letters is None:  # one rounded shape around the whole text block
        r, g, b = _rgba(bub["color"])[:3]
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle([ox - bub_pad, oy - bub_pad, ox + L["box_w"] + bub_pad, oy + L["box_h"] + bub_pad],
                                                radius=min(bub["radius"] * (L["box_h"] + 2 * bub_pad), (L["box_w"] + 2 * bub_pad) / 2, (L["box_h"] + 2 * bub_pad) / 2),
                                                fill=(r, g, b, round(bub["opacity"] * 255)))
        img = Image.alpha_composite(img, layer)
    draw = ImageDraw.Draw(img)
    for i, (line, lw) in enumerate(zip(L["lines"], L["widths"])):
        x = ox + (L["box_w"] - lw) / 2
        base = oy + i * lh + (lh - (asc + desc)) / 2 + asc  # CSS centres the font's ascent+descent in the line box
        if L["background"] and not bub and line and letters is None:
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle([x - pad_x, base - asc - pad_y, x + lw + pad_x, base + desc + pad_y],
                                                    radius=radius, fill=(0, 0, 0, 140))
            img = Image.alpha_composite(img, layer)
            draw = ImageDraw.Draw(img)
        if letters is None:
            _draw_run(img, x, base, line, L)
    return _effects(img, L), (ox, oy)


def _fade(img, opacity):
    """The picture with its alpha scaled by the item's opacity (0..1)."""
    k = min(max(float(1 if opacity is None else opacity), 0.0), 1.0)
    if k < 0.999:
        img.putalpha(img.getchannel("A").point(lambda x: int(round(x * k))))
    return img


def render(t, w, h, font_file, out):
    """Write the still PNG. Returns its (width, height), or None if Pillow isn't there."""
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return None
    img, _ = _draw_block(_setup(t, w, h, font_file))
    img = _fade(img, t.get("opacity", 1))
    rot = float(t.get("rot", 0) or 0)
    if abs(rot) > 0.01:
        img = img.rotate(-rot, resample=Image.BICUBIC, expand=True)  # PIL turns anticlockwise; Waver's angle is clockwise
        W, H = img.size
        if W % 2 or H % 2:
            canvas = Image.new("RGBA", (W + W % 2, H + H % 2), (0, 0, 0, 0))
            canvas.paste(img, (0, 0))
            img = canvas
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return img.size


def letter_boxes(L):
    """Each letter's centre relative to the text box's centre (its advance box: advance wide, a line high), like the
    preview's inline-block letters."""
    out = []
    for i, (line, lw) in enumerate(zip(L["lines"], L["widths"])):
        x = (L["box_w"] - lw) / 2
        cy = i * L["lh"] + L["lh"] / 2 - L["box_h"] / 2
        for ch in line:
            adv = L["font"].getlength(ch)
            out.append((ch, x + adv / 2 - L["box_w"] / 2, cy, adv, i))
            x += adv + L["track"]
    return out


def _letter_image(L, ch):
    """One letter drawn in its own advance box (advance wide, one line high) with a margin; centre = image centre."""
    from PIL import Image, ImageDraw
    size, lh, asc, desc = L["size"], L["lh"], L["asc"], L["desc"]
    adv = L["font"].getlength(ch)
    m = math.ceil(L["stroke"] + 0.4 * size) + L["extra"]
    W, H = math.ceil(adv + 2 * m), math.ceil(lh + 2 * m)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox, oy = (W - adv) / 2, (H - lh) / 2
    _glyphs(img, (ox, oy + (lh - (asc + desc)) / 2 + asc), ch, L, letter_box=(oy, oy + lh))
    return _effects(img, L)


def _place(canvas, img, centre_out, local, st, size, item_rot):
    """Paste img (centred on its own middle) so its middle lands at centre_out + R(item_rot)(local + (dx, dy) * size),
    turned by item_rot + st.rot and scaled by st.scale * (sx, sy), with alpha, blur and wipe applied first."""
    from PIL import Image, ImageFilter
    if st["alpha"] <= 0.002:
        return
    if st["blur"] > 0.001:
        img = img.filter(ImageFilter.GaussianBlur(st["blur"] * size))
    if st["wipe"] < 0.999:
        cut = Image.new("L", img.size, 0)
        cut.paste(255, (0, 0, max(0, int(round(img.size[0] * st["wipe"]))), img.size[1]))
        a = img.getchannel("A")
        img.putalpha(Image.composite(a, cut, cut))
    if st["alpha"] < 0.999:
        img.putalpha(img.getchannel("A").point(lambda x, k=st["alpha"]: int(round(x * k))))
    sx, sy = st["scale"] * st["sx"], st["scale"] * st["sy"]
    if abs(sx) < 1e-3 or abs(sy) < 1e-3:
        return
    ir, r = math.radians(item_rot), math.radians(item_rot + st["rot"])
    lx, ly = local[0] + st["dx"] * size, local[1] + st["dy"] * size
    cx = centre_out[0] + lx * math.cos(ir) - ly * math.sin(ir)
    cy = centre_out[1] + lx * math.sin(ir) + ly * math.cos(ir)
    # output pixel (X, Y) -> image pixel: undo the move, the turn, then the scale
    c, s = math.cos(r), math.sin(r)
    iw, ih = img.size
    a_, b_, d_, e_ = c / sx, s / sx, -s / sy, c / sy
    coeffs = (a_, b_, iw / 2 - a_ * cx - b_ * cy, d_, e_, ih / 2 - d_ * cx - e_ * cy)
    moved = img.transform(canvas.size, Image.AFFINE, coeffs, resample=Image.BICUBIC)
    canvas.alpha_composite(moved)


def render_frame(t, w, h, font_file, anim, p, tsec, out, speed=1.5):
    """One frame of a text animation onto a transparent w x h canvas, saved to `out`."""
    from PIL import Image
    from . import textanim
    L = _setup(t, w, h, font_file)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    centre = (float(t.get("x", 0.5)) * w, float(t.get("y", 0.5)) * h)
    rot = float(t.get("rot", 0) or 0)
    op = min(max(float(t.get("opacity", 1) if t.get("opacity") is not None else 1), 0.0), 1.0)
    a = textanim.BY_ID.get(anim)
    if a and a["per"] == "letter":
        boxes = [b for b in letter_boxes(L) if b[0].strip()]
        allb = letter_boxes(L)
        n = len(allb)
        for i, (ch, lx, ly, _adv, _line) in enumerate(allb):
            if not ch.strip():
                continue
            st = textanim.state(anim, p, i, n, tsec, speed)
            st["alpha"] *= op
            _place(canvas, _letter_image(L, ch), centre, (lx, ly), st, L["size"], rot)
        del boxes
    else:
        img, _ = _draw_block(L)
        st = textanim.state(anim, p, 0, 1, tsec, speed)
        st["alpha"] *= op
        _place(canvas, img, centre, (0.0, 0.0), st, L["size"], rot)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)


def render_image_frame(path, ov, w, h, ow, anim, p, tsec, since_start, out, speed=1.5):
    """One frame of an image/GIF overlay's animation on a transparent w x h canvas. The motion unit is the image's
    height / 1.12 (a one-line text's font size for the same height), as in the preview."""
    from PIL import Image
    from . import textanim
    frames, durs = _image_frames(str(path), ow)
    img = frames[0]
    if len(frames) > 1:  # the GIF frame for this moment
        tms, total = since_start * 1000 % max(sum(durs), 1), 0
        for k, dms in enumerate(durs):
            total += dms
            if tms < total:
                img = frames[k]
                break
    img = img.copy()
    oh = img.height
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    st = textanim.state(anim, p, 0, 1, tsec, speed)
    st["alpha"] *= min(max(float(ov.get("opacity", 1) if ov.get("opacity") is not None else 1), 0.0), 1.0)
    _place(canvas, img, (float(ov.get("x", 0.5)) * w, float(ov.get("y", 0.5)) * h), (0.0, 0.0), st, oh / LINE_HEIGHT,
           float(ov.get("rot", 0) or 0))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)


_FRAMES = {}


def _image_frames(path, ow):
    """Every frame of an image or GIF, scaled to ow wide, with each frame's duration in ms (cached per export size)."""
    from PIL import Image, ImageSequence
    key = (path, ow)
    if key not in _FRAMES:
        if len(_FRAMES) > 8:
            _FRAMES.clear()
        src = Image.open(path)
        frames, durs = [], []
        for fr in ImageSequence.Iterator(src):
            im = fr.convert("RGBA")
            oh = max(2, round(im.height * ow / max(im.width, 1)))
            frames.append(im.resize((ow, oh), Image.BICUBIC))
            durs.append(max(20, fr.info.get("duration", 100)))
        _FRAMES[key] = (frames, durs)
    return _FRAMES[key]
