"""Draws an editor text item to a transparent PNG for the export, laid out like the preview's CSS.

The preview draws a text as a block of lines (line-height 1.12) centred on (x, y) of the frame, rotated about its
middle, with a black outline (-webkit-text-stroke, of which half shows outside the letters) and an optional
rounded box behind each line. This mirrors that: same font file, size, line boxes, outline and box, so the PNG can be
overlaid with its centre on (x * W, y * H).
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


def render(t, w, h, font_file, out):
    """Write the PNG. Returns its (width, height), or None if Pillow isn't there."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:  # noqa: BLE001
        return None
    px = font_px(t, w, h)
    size = max(4, round(px))
    try:
        font = ImageFont.truetype(str(font_file), size) if font_file else ImageFont.load_default(size)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default(size)
    lines = str(t.get("text", "")).split("\n")
    asc, desc = font.getmetrics()
    lh = LINE_HEIGHT * size
    widths = [font.getlength(line) for line in lines]
    box_w, box_h = max(widths + [1.0]), lh * len(lines)
    stroke = max(1, round(max(2.0, size / 14) / 2))  # the part of the CSS stroke outside the letters
    background = bool(t.get("background"))
    pad_x, pad_y, radius = 0.25 * size, 0.08 * size, 0.12 * size
    margin = math.ceil(stroke + (pad_x if background else 0) + 0.3 * size)
    W, H = math.ceil(box_w + 2 * margin), math.ceil(box_h + 2 * margin)
    W, H = W + W % 2, H + H % 2
    ox, oy = (W - box_w) / 2, (H - box_h) / 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = str(t.get("color", "#ffffff"))
    fill = color if len(color.lstrip("#")) == 6 else "#ffffff"
    for i, (line, lw) in enumerate(zip(lines, widths)):
        x = ox + (box_w - lw) / 2
        base = oy + i * lh + (lh - (asc + desc)) / 2 + asc  # CSS centres the font's ascent+descent in the line box
        if background and line:
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle([x - pad_x, base - asc - pad_y, x + lw + pad_x, base + desc + pad_y],
                                                    radius=radius, fill=(0, 0, 0, 140))
            img = Image.alpha_composite(img, layer)
            draw = ImageDraw.Draw(img)
        draw.text((x, base), line, font=font, fill=fill, anchor="ls", stroke_width=stroke, stroke_fill=(0, 0, 0, 217))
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
