"""Builds every Waver logo/icon file from brand/wave-source.png (the supplied artwork on black).

Run: python brand/make_brand.py   (needs Pillow + numpy). Outputs go to brand/ and ui/img/.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "brand" / "wave-source.png"
OUT = ROOT / "brand"
UI = ROOT / "ui" / "img"
UI.mkdir(parents=True, exist_ok=True)


def transparent_wave():
    """Black background -> alpha. Colour is un-premultiplied so it looks identical over black."""
    a = np.asarray(Image.open(SRC).convert("RGB")).astype(np.float32)
    m = a.max(axis=2)
    alpha = np.clip(m / 110.0, 0, 1) ** 0.85
    rgb = np.where(alpha[..., None] > 0.004, a / np.maximum(alpha[..., None], 0.004), 0)
    rgba = np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8)
    img = Image.fromarray(rgba, "RGBA")
    box = img.getchannel("A").point(lambda v: 255 if v > 6 else 0).getbbox()
    return img.crop(box)


def fit(img, w, h, pad=0.0):
    """Scale img to fit inside w x h (minus padding) and centre it on a transparent canvas."""
    cw, ch = int(w * (1 - pad * 2)), int(h * (1 - pad * 2))
    s = min(cw / img.width, ch / img.height)
    r = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
    c = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    c.alpha_composite(r, ((w - r.width) // 2, (h - r.height) // 2))
    return c


def tile(size, wave, small=False):
    """App icon: the wave on a Midnight Tide rounded tile, readable on light and dark taskbars."""
    S = size * 4
    bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    top, bot = np.array([16, 40, 62]), np.array([4, 8, 15])
    rows = np.linspace(0, 1, S)[:, None]
    g = (top * (1 - rows) + bot * rows)
    grad = Image.fromarray(np.dstack([np.repeat(g[:, None, :], S, axis=1).astype(np.uint8)[..., c] for c in range(3)]
                                     + [np.full((S, S), 255, np.uint8)]), "RGBA")
    mask = Image.new("L", (S, S), 0)
    r = int(S * 0.23)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=r, fill=255)
    bg.paste(grad, (0, 0), mask)
    # soft moonlight glow behind the crest
    glow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(glow).ellipse((S * 0.25, S * 0.12, S * 0.95, S * 0.82), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.12))
    light = Image.new("RGBA", (S, S), (130, 191, 240, 0))
    light.putalpha(Image.fromarray((np.asarray(glow) * (np.asarray(mask) / 255)).astype(np.uint8)))
    bg.alpha_composite(light)
    w = wave
    if small:  # simplified derivative: drop faint strokes, brighten, so 16-32 px stays a clear wave
        arr = np.asarray(w).astype(np.float32)
        al = arr[..., 3]
        al = np.clip((al - 70) * 1.8, 0, 255)
        rgb = np.clip(arr[..., :3] * 1.25 + 18, 0, 255)
        w = Image.fromarray(np.dstack([rgb, al]).astype(np.uint8), "RGBA")
    bg.alpha_composite(fit(w, S, S, pad=0.035 if small else 0.07))
    edge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(edge).rounded_rectangle((1, 1, S - 2, S - 2), radius=r, outline=(71, 139, 192, 90), width=max(2, S // 96))
    bg.alpha_composite(edge)
    return bg.resize((size, size), Image.LANCZOS)


def main():
    wave = transparent_wave()
    wave.save(OUT / "waver-wave.png")                       # hero mark, transparent, full resolution
    fit(wave, 1024, 1024, pad=0.04).save(OUT / "waver-wave-square-1024.png")
    w512 = fit(wave, 512, 320, pad=0.02)
    w512.save(UI / "wave.png")                               # used in the UI (splash, rail, empty states)
    mono = wave.copy()
    al = mono.getchannel("A")
    Image.new("RGBA", mono.size, (237, 248, 255, 255)).putalpha(al) if False else None
    white = Image.new("RGBA", mono.size, (237, 248, 255, 0))
    white.putalpha(al)
    white.save(OUT / "waver-wave-white.png")                  # monochrome treatment
    navy = Image.new("RGBA", mono.size, (16, 40, 62, 0))
    navy.putalpha(al)
    navy.save(OUT / "waver-wave-light-bg.png")                # for light backgrounds
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    icons = [tile(s, wave, small=s <= 32) for s in sizes]
    icons[-1].save(OUT / "waver-icon-256.png")
    tile(512, wave).save(OUT / "waver-icon-512.png")
    tile(1024, wave).save(OUT / "waver-icon-1024.png")
    icons[-1].save(OUT / "waver.ico", sizes=[(s, s) for s in sizes], append_images=icons[:-1])
    tile(64, wave).save(UI / "icon-64.png")
    tile(32, wave, small=True).save(UI / "favicon.png")
    # tray: transparent wave, simplified, with a tiny dark backing so it reads on light taskbars too
    for s in (16, 24, 32, 64):
        tile(s, wave, small=s <= 32).save(OUT / f"tray-{s}.png")
    # installer artwork (Inno Setup wants 24-bit BMPs; 100% and 200% DPI)
    for scale in (1, 2):
        w, h = 164 * scale, 314 * scale
        rows = np.linspace(0, 1, h)[:, None, None]
        top, bot = np.array([16, 40, 62]), np.array([4, 8, 15])
        art = Image.fromarray(np.repeat((top * (1 - rows) + bot * rows).astype(np.uint8), w, axis=1), "RGB").convert("RGBA")
        glow = Image.new("L", (w, h), 0)
        ImageDraw.Draw(glow).ellipse((-w * 0.3, h * 0.25, w * 1.3, h * 0.75), fill=60)
        glow = glow.filter(ImageFilter.GaussianBlur(w * 0.25))
        light = Image.new("RGBA", (w, h), (130, 191, 240, 0))
        light.putalpha(glow)
        art.alpha_composite(light)
        art.alpha_composite(fit(wave, w, int(h * 0.5), pad=0.06), (0, int(h * 0.25)))
        art.convert("RGB").save(OUT / f"installer-wizard{'' if scale == 1 else '-2x'}.bmp")
        small = tile(55 * scale, wave).convert("RGBA")
        bg = Image.new("RGBA", small.size, (255, 255, 255, 255))
        bg.alpha_composite(small)
        bg.convert("RGB").save(OUT / f"installer-small{'' if scale == 1 else '-2x'}.bmp")
    print("brand assets written")


if __name__ == "__main__":
    main()
