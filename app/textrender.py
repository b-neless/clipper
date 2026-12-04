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
    try:
        font = ImageFont.truetype(str(font_file), size) if font_file else ImageFont.load_default(size)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default(size)
    lines = str(t.get("text", "")).split("\n")
    asc, desc = font.getmetrics()
    lh = LINE_HEIGHT * size
    widths = [font.getlength(line) for line in lines]
    color = str(t.get("color", "#ffffff"))
    return {"font": font, "size": size, "lines": lines, "asc": asc, "desc": desc, "lh": lh, "widths": widths,
            "box_w": max(widths + [1.0]), "box_h": lh * len(lines), "stroke": max(1, round(max(2.0, size / 14) / 2)),
            "background": bool(t.get("background")), "fill": color if len(color.lstrip("#")) == 6 else "#ffffff"}


def _draw_block(L, letters=None):
    """The text (or the given letters) on a transparent image with the text box centred. Returns (image, box origin)."""
    from PIL import Image, ImageDraw
    size, lh, asc, desc = L["size"], L["lh"], L["asc"], L["desc"]
    pad_x, pad_y, radius = 0.25 * size, 0.08 * size, 0.12 * size
    margin = math.ceil(L["stroke"] + (pad_x if L["background"] else 0) + 0.3 * size)
    W, H = math.ceil(L["box_w"] + 2 * margin), math.ceil(L["box_h"] + 2 * margin)
    W, H = W + W % 2, H + H % 2
    ox, oy = (W - L["box_w"]) / 2, (H - L["box_h"]) / 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i, (line, lw) in enumerate(zip(L["lines"], L["widths"])):
        x = ox + (L["box_w"] - lw) / 2
        base = oy + i * lh + (lh - (asc + desc)) / 2 + asc  # CSS centres the font's ascent+descent in the line box
        if L["background"] and line and letters is None:
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle([x - pad_x, base - asc - pad_y, x + lw + pad_x, base + desc + pad_y],
                                                    radius=radius, fill=(0, 0, 0, 140))
            img = Image.alpha_composite(img, layer)
            draw = ImageDraw.Draw(img)
        if letters is None:
            draw.text((x, base), line, font=L["font"], fill=L["fill"], anchor="ls", stroke_width=L["stroke"], stroke_fill=(0, 0, 0, 217))
    return img, (ox, oy)


def render(t, w, h, font_file, out):
    """Write the still PNG. Returns its (width, height), or None if Pillow isn't there."""
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return None
    img, _ = _draw_block(_setup(t, w, h, font_file))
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
            x += adv
    return out


def _letter_image(L, ch):
    """One letter drawn in its own advance box (advance wide, one line high) with a margin; centre = image centre."""
    from PIL import Image, ImageDraw
    size, lh, asc, desc = L["size"], L["lh"], L["asc"], L["desc"]
    adv = L["font"].getlength(ch)
    m = math.ceil(L["stroke"] + 0.4 * size)
    W, H = math.ceil(adv + 2 * m), math.ceil(lh + 2 * m)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox, oy = (W - adv) / 2, (H - lh) / 2
    ImageDraw.Draw(img).text((ox, oy + (lh - (asc + desc)) / 2 + asc), ch, font=L["font"], fill=L["fill"], anchor="ls",
                             stroke_width=L["stroke"], stroke_fill=(0, 0, 0, 217))
    return img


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
    a = textanim.BY_ID.get(anim)
    if a and a["per"] == "letter":
        boxes = [b for b in letter_boxes(L) if b[0].strip()]
        allb = letter_boxes(L)
        n = len(allb)
        for i, (ch, lx, ly, _adv, _line) in enumerate(allb):
            if not ch.strip():
                continue
            st = textanim.state(anim, p, i, n, tsec, speed)
            _place(canvas, _letter_image(L, ch), centre, (lx, ly), st, L["size"], rot)
        del boxes
    else:
        img, _ = _draw_block(L)
        _place(canvas, img, centre, (0.0, 0.0), textanim.state(anim, p, 0, 1, tsec, speed), L["size"], rot)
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
