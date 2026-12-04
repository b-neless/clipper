"""Waver's own sticker pack, drawn with Pillow on first use (no licensed artwork is shipped).

Emphasis and reaction stickers of the kinds CapCut's sticker panel is full of: arrows, a scribbled circle, a comic
burst, speech and thought bubbles, marks, a heart, sparkles, a crown, a crosshair, a lightning bolt, ticks and crosses,
an underline swoosh and a few gaming words. Each is drawn large, given a white sticker edge and a soft shadow, and
saved as a 512x512 PNG.
"""

import math
from pathlib import Path

VERSION = "3"
S = 1024  # drawn at twice the saved size, then scaled down for smooth edges


def _poly_star(cx, cy, r1, r2, n, rot=-90):
    pts = []
    for i in range(n * 2):
        r = r1 if i % 2 == 0 else r2
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _arrow(d, col, ang=40):
    """A fat arrow from the top left pointing down and right."""
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    px, py = -uy, ux
    cx, cy = S / 2, S / 2
    L, w, hw, hl = 640, 70, 170, 230
    tail = (cx - ux * L / 2, cy - uy * L / 2)
    neck = (cx + ux * (L / 2 - hl), cy + uy * (L / 2 - hl))
    tip = (cx + ux * L / 2, cy + uy * L / 2)
    pts = [(tail[0] + px * w, tail[1] + py * w), (neck[0] + px * w, neck[1] + py * w), (neck[0] + px * hw, neck[1] + py * hw), tip,
           (neck[0] - px * hw, neck[1] - py * hw), (neck[0] - px * w, neck[1] - py * w), (tail[0] - px * w, tail[1] - py * w)]
    d.polygon(pts, fill=col)


def _curved_arrow(d, col):
    box = (180, 230, 840, 890)
    d.arc(box, 200, 330, fill=col, width=95)
    a = math.radians(330)
    ex, ey = 510 + 330 * math.cos(a), 560 + 330 * math.sin(a)
    d.polygon([(ex + 150, ey + 40), (ex - 60, ey - 130), (ex - 40, ey + 170)], fill=col)


def _scribble(d, col):
    for k, (dx, dy, rx, ry) in enumerate(((0, 0, 400, 300), (12, -10, 385, 320), (-8, 14, 410, 290))):
        d.ellipse((S / 2 - rx + dx, S / 2 - ry + dy, S / 2 + rx + dx, S / 2 + ry + dy), outline=col, width=34 - k * 6)


def _burst(d, col, col2=None):
    pts = []
    for i in range(28):
        r = 470 if i % 2 == 0 else 330 + 40 * math.sin(i * 1.7)
        a = math.radians(-90 + i * 360 / 28 + (5 if i % 4 == 1 else 0))
        pts.append((S / 2 + r * math.cos(a), S / 2 + r * math.sin(a)))
    d.polygon(pts, fill=col)
    if col2:
        d.polygon([(S / 2 + (x - S / 2) * 0.72, S / 2 + (y - S / 2) * 0.72) for x, y in pts], fill=col2)


def _bubble(d, col, thought=False):
    d.rounded_rectangle((120, 160, 904, 700), radius=220, fill=col, outline=(20, 20, 20, 255), width=26)
    if thought:
        for (x, y, r) in ((300, 790, 70), (210, 900, 42)):
            d.ellipse((x - r, y - r, x + r, y + r), fill=col, outline=(20, 20, 20, 255), width=20)
    else:
        d.polygon([(330, 660), (480, 680), (250, 900)], fill=col)
        d.line([(330, 672), (250, 900), (480, 690)], fill=(20, 20, 20, 255), width=26, joint="curve")


def _text(d, text, font_file, col, size=360, stroke=(20, 20, 20, 255)):
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(str(font_file), size) if font_file else ImageFont.load_default(size)
    except Exception:  # noqa: BLE001
        f = ImageFont.load_default(size)
    d.text((S / 2, S / 2), text, font=f, fill=col, anchor="mm", stroke_width=max(6, size // 14), stroke_fill=stroke)


def _heart(d, col):
    pts = []
    for i in range(200):
        t = i / 200 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((S / 2 + x * 25, S / 2 - y * 25 - 20))
    d.polygon(pts, fill=col)


def _sparkles(d, col):
    for cx, cy, r in ((450, 470, 330), (790, 260, 150), (760, 780, 110)):
        d.polygon(_poly_star(cx, cy, r, r * 0.22, 4), fill=col)


def _crown(d, col):
    d.polygon([(170, 760), (220, 330), (380, 560), (512, 250), (644, 560), (804, 330), (854, 760)], fill=col)
    d.rounded_rectangle((170, 740, 854, 840), radius=20, fill=col)
    for x in (220, 512, 804):
        d.ellipse((x - 50, (250 if x == 512 else 330) - 50 - 30, x + 50, (250 if x == 512 else 330) + 50 - 30), fill=col)


def _crosshair(d, col):
    d.ellipse((190, 190, 834, 834), outline=col, width=60)
    d.ellipse((450, 450, 574, 574), fill=col)
    for (x0, y0, x1, y1) in ((512, 90, 512, 330), (512, 694, 512, 934), (90, 512, 330, 512), (694, 512, 934, 512)):
        d.line([(x0, y0), (x1, y1)], fill=col, width=60)


def _bolt(d, col):
    d.polygon([(600, 80), (250, 560), (480, 560), (400, 944), (790, 420), (550, 420), (680, 80)], fill=col)


def _check(d, col):
    d.line([(220, 540), (430, 760), (820, 270)], fill=col, width=150, joint="curve")


def _cross(d, col):
    d.line([(250, 250), (774, 774)], fill=col, width=150)
    d.line([(774, 250), (250, 774)], fill=col, width=150)


def _swoosh(d, col):
    pts = [(120 + i * 8, 600 - 120 * math.sin(i / 98 * math.pi) * (0.4 + i / 98 * 0.6)) for i in range(99)]
    d.line(pts, fill=col, width=70, joint="curve")


def _mark(d, ch, font_file, col):
    _text(d, ch, font_file, col, size=780)


STICKERS = [
    ("Arrow", lambda d, f: _arrow(d, (255, 59, 48, 255))),
    ("Arrow up", lambda d, f: _arrow(d, (255, 214, 10, 255), ang=-90)),
    ("Curved arrow", lambda d, f: _curved_arrow(d, (255, 214, 10, 255))),
    ("Circle it", lambda d, f: _scribble(d, (255, 59, 48, 255))),
    ("Burst", lambda d, f: _burst(d, (255, 214, 10, 255), (255, 120, 40, 255))),
    ("Speech bubble", lambda d, f: _bubble(d, (255, 255, 255, 255))),
    ("Thought bubble", lambda d, f: _bubble(d, (255, 255, 255, 255), thought=True)),
    ("Exclamation", lambda d, f: _mark(d, "!", f, (255, 59, 48, 255))),
    ("Question", lambda d, f: _mark(d, "?", f, (255, 214, 10, 255))),
    ("Heart", lambda d, f: _heart(d, (255, 45, 85, 255))),
    ("Sparkles", lambda d, f: _sparkles(d, (255, 236, 140, 255))),
    ("Crown", lambda d, f: _crown(d, (255, 200, 40, 255))),
    ("Crosshair", lambda d, f: _crosshair(d, (255, 59, 48, 255))),
    ("Lightning", lambda d, f: _bolt(d, (255, 214, 10, 255))),
    ("Tick", lambda d, f: _check(d, (52, 199, 89, 255))),
    ("Cross", lambda d, f: _cross(d, (255, 59, 48, 255))),
    ("Underline", lambda d, f: _swoosh(d, (255, 214, 10, 255))),
    ("GG", lambda d, f: (_burst(d, (40, 120, 255, 255)), _text(d, "GG", f, (255, 255, 255, 255)))),
    ("WOW", lambda d, f: (_burst(d, (255, 45, 149, 255)), _text(d, "WOW", f, (255, 236, 0, 255), size=280))),
    ("OMG", lambda d, f: (_burst(d, (255, 214, 10, 255)), _text(d, "OMG", f, (255, 59, 48, 255), size=280))),
    ("EZ", lambda d, f: _text(d, "EZ", f, (52, 199, 89, 255), size=480)),
    ("CLUTCH", lambda d, f: _text(d, "CLUTCH", f, (255, 214, 10, 255), size=225)),
    ("POG", lambda d, f: (_burst(d, (52, 199, 89, 255)), _text(d, "POG", f, (255, 255, 255, 255), size=280))),
    ("NICE", lambda d, f: _text(d, "NICE", f, (52, 199, 89, 255), size=270)),
    ("ACE", lambda d, f: (_burst(d, (255, 59, 48, 255)), _text(d, "ACE", f, (255, 236, 0, 255), size=300))),
    ("RIP", lambda d, f: _text(d, "RIP", f, (200, 200, 210, 255), size=320)),
    ("GGWP", lambda d, f: _text(d, "GGWP", f, (40, 120, 255, 255), size=230)),
    ("W", lambda d, f: _text(d, "W", f, (52, 199, 89, 255), size=520)),
    ("L", lambda d, f: _text(d, "L", f, (255, 59, 48, 255), size=520)),
    ("NO", lambda d, f: (_scribble(d, (255, 59, 48, 255)), _text(d, "NO", f, (255, 255, 255, 255), size=300))),
]


def _finish(img):
    """A white sticker edge (the shape grown by a few percent) and a soft shadow, then scaled to 512."""
    from PIL import Image, ImageFilter
    a = img.getchannel("A")
    # grow the shape by about 18 px: blur the alpha and keep everything the blur reaches (much faster than a max filter)
    edge = a.filter(ImageFilter.GaussianBlur(9)).point(lambda v: 255 if v > 24 else v * 10)
    shadow = edge.filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * 0.45))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 255))
    sh.putalpha(shadow)
    out.alpha_composite(sh, (10, 16))
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    white.putalpha(edge)
    out.alpha_composite(white)
    out.alpha_composite(img)
    return out.resize((S // 2, S // 2), Image.LANCZOS)


def ensure(folder, font_file=None):
    """Draw any missing stickers into folder (again for all of them when the designs change)."""
    from PIL import Image, ImageDraw
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = folder / ".version"
    fresh = not stamp.exists() or stamp.read_text().strip() != VERSION
    for name, draw in STICKERS:
        p = folder / f"{name}.png"
        if p.exists() and not fresh:
            continue
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        draw(ImageDraw.Draw(img), font_file)
        _finish(img).save(p)
    stamp.write_text(VERSION)
