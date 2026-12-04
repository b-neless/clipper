"""Creative assets for the editor: sound effects and images/GIFs/memes.

Waver ships an original sound-effects pack synthesised on first use (no licensing issues).
Users add their own sounds, music, images, GIFs and meme packs with Import - nothing
copyrighted is bundled.
"""

import json
import math
import random
import shutil
import struct
import threading
import wave
from pathlib import Path

from .util import data_dir, safe_name, unique_path

RATE = 44100
SOUND_EXT = {".wav", ".mp3", ".ogg", ".m4a", ".flac", ".aac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _write(path, samples):
    peak = max(1e-6, max(abs(x) for x in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        n = len(samples)
        fade = int(RATE * 0.01)
        w.writeframes(b"".join(struct.pack("<h", int(32000 * min(1, (n - i) / fade) * x / peak))
                               for i, x in enumerate(samples)))


def _noise(n, seed=1):
    r = random.Random(seed)
    return [r.uniform(-1, 1) for _ in range(n)]


def _lowpass(xs, a):
    out, y = [], 0.0
    for x in xs:
        y += a * (x - y)
        out.append(y)
    return out


def _synth(name):
    """Original sound designs, built from sine/noise maths."""
    if name == "Whoosh":
        n = int(RATE * 0.7)
        base = _noise(n, 2)
        out, y = [], 0.0
        for i, x in enumerate(base):
            t = i / n
            a = 0.02 + 0.35 * math.sin(math.pi * t) ** 2  # filter opens then closes
            y += a * (x - y)
            out.append(y * math.sin(math.pi * t) ** 1.5)
        return out
    if name == "Impact":
        n = int(RATE * 0.9)
        nz = _lowpass(_noise(n, 3), 0.08)
        return [math.sin(2 * math.pi * (60 + 90 * math.exp(-i / 900)) * i / RATE) * math.exp(-i / (RATE * 0.25))
                + 0.6 * nz[i] * math.exp(-i / (RATE * 0.05)) for i in range(n)]
    if name == "Riser":
        n = int(RATE * 2.0)
        nz = _noise(n, 4)
        return [(0.6 * math.sin(2 * math.pi * (200 * (1 + 3 * (i / n) ** 2)) * i / RATE) + 0.4 * nz[i] * (i / n))
                * (i / n) ** 1.5 for i in range(n)]
    if name == "Bass drop":
        n = int(RATE * 1.6)
        ph, out = 0.0, []
        for i in range(n):
            f = 40 + 160 * math.exp(-i / (RATE * 0.35))
            ph += 2 * math.pi * f / RATE
            out.append(math.sin(ph) * min(1, i / 400) * math.exp(-i / (RATE * 0.9)))
        return out
    if name == "Pop":
        n = int(RATE * 0.15)
        return [math.sin(2 * math.pi * (900 - 2500 * i / n) * i / RATE) * math.exp(-i / 700) for i in range(n)]
    if name == "Ding":
        n = int(RATE * 1.2)
        return [(math.sin(2 * math.pi * 1760 * i / RATE) + 0.4 * math.sin(2 * math.pi * 3520 * i / RATE))
                * math.exp(-i / (RATE * 0.3)) for i in range(n)]
    if name == "Glitch":
        r = random.Random(9)
        out = []
        while len(out) < RATE * 0.6:
            f, d = r.choice([120, 240, 480, 960, 1900]), r.randint(400, 2600)
            out += [(1 if math.sin(2 * math.pi * f * i / RATE) > 0 else -1) * 0.6 for i in range(d)]
            out += [0.0] * r.randint(0, 600)
        return out
    if name == "Laser":
        n = int(RATE * 0.35)
        ph, out = 0.0, []
        for i in range(n):
            ph += 2 * math.pi * (1800 * math.exp(-i / 4000) + 200) / RATE
            out.append((1 if math.sin(ph) > 0 else -1) * 0.5 * math.exp(-i / 9000))
        return out
    if name == "Coin":
        a, b = int(RATE * 0.08), int(RATE * 0.35)
        sq = lambda f, i: 1 if math.sin(2 * math.pi * f * i / RATE) > 0 else -1  # noqa: E731
        return [0.5 * sq(988, i) for i in range(a)] + [0.5 * sq(1319, i) * math.exp(-i / (RATE * 0.12)) for i in range(b)]
    if name == "Boom":
        n = int(RATE * 1.8)
        nz = _lowpass(_noise(n, 5), 0.03)
        return [(0.8 * nz[i] + 0.7 * math.sin(2 * math.pi * 45 * i / RATE)) * math.exp(-i / (RATE * 0.5)) for i in range(n)]
    if name == "Tick":
        n = int(RATE * 0.05)
        nz = _noise(n, 6)
        return [nz[i] * math.exp(-i / 120) for i in range(n)]
    if name == "Swipe up":
        n = int(RATE * 0.45)
        nz = _noise(n, 7)
        out, y = [], 0.0
        for i, x in enumerate(nz):
            t = i / n
            y += (0.03 + 0.5 * t) * (x - y)
            out.append(y * math.sin(math.pi * t))
        return out
    raise KeyError(name)


ORIGINALS = ["Whoosh", "Swipe up", "Impact", "Boom", "Bass drop", "Riser", "Pop", "Ding", "Coin", "Laser", "Glitch", "Tick"]


class Assets:
    def __init__(self):
        self.root = data_dir() / "assets"
        for sub in ("sounds", "images", "originals", "stickers"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    _sticker_lock = threading.Lock()

    def ensure_stickers(self):
        """Draw the sticker pack if it isn't there (once; the app starts this in the background at launch)."""
        with self._sticker_lock:
            try:
                from . import editor, stickers
                font = next((f for f in editor.FONTS["bold"] if Path(f).exists()), None)
                stickers.ensure(self.root / "stickers", font)
            except Exception:  # noqa: BLE001  (no Pillow: the sticker pack just doesn't appear)
                pass

    def ensure_originals(self):
        for name in ORIGINALS:
            p = self.root / "originals" / f"{name}.wav"
            if not p.exists():
                _write(p, _synth(name))

    def list(self):
        self.ensure_originals()
        self.ensure_stickers()
        out = []
        from . import stickers
        order = {name: i for i, (name, _) in enumerate(stickers.STICKERS)}  # the pack's own order, not alphabetical
        for kind, folder, exts in (("sound", "originals", SOUND_EXT), ("sound", "sounds", SOUND_EXT),
                                   ("image", "stickers", IMAGE_EXT), ("image", "images", IMAGE_EXT)):
            files = sorted((self.root / folder).iterdir(), key=lambda f: (order.get(f.stem, 999), f.name) if folder == "stickers" else f.name)
            for f in files:
                if f.suffix.lower() in exts:
                    out.append({"id": f"{folder}/{f.name}", "name": f.stem, "kind": kind,
                                "pack": {"originals": "Waver Originals", "stickers": "Waver stickers"}.get(folder, "My assets"),
                                "gif": f.suffix.lower() == ".gif", "size": f.stat().st_size})
        return out

    def path(self, asset_id):
        folder, _, name = asset_id.partition("/")
        if folder not in ("originals", "sounds", "images", "stickers") or "/" in name or "\\" in name or name.startswith("."):
            raise KeyError("Unknown asset")
        p = self.root / folder / name
        if not p.is_file():
            raise KeyError("Asset not found")
        return p

    def import_files(self, paths):
        added = []
        for p in map(Path, paths):
            ext = p.suffix.lower()
            folder = "sounds" if ext in SOUND_EXT else "images" if ext in IMAGE_EXT else None
            if not folder or not p.is_file():
                continue
            target = unique_path(self.root / folder / f"{safe_name(p.stem, 'asset')}{ext}")
            shutil.copy2(p, target)
            added.append(f"{folder}/{target.name}")
        return added

    def delete(self, asset_id):
        p = self.path(asset_id)
        if asset_id.startswith(("originals/", "stickers/")):
            raise PermissionError("Built-in sounds and stickers can't be deleted")
        p.unlink()
