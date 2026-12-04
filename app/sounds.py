"""Waver's interface sounds - synthesised here, so they're original and need no licences.

Each pack is generated as small WAV files into %APPDATA%\\Waver\\sounds\\<pack>, with the
volume baked in. Windows plays them with PlaySound (asynchronous, no extra libraries).
"""

import logging
import math
import random
import struct
import threading
import wave
from pathlib import Path

from . import clip_sounds
from .util import IS_WIN, data_dir

log = logging.getLogger("sounds")

RATE = 44100
EVENTS = ["clip", "screenshot", "bookmark", "record_start", "record_stop", "export", "error"]


def _env(t, attack, decay):
    return min(1.0, t / attack) * math.exp(-t / decay) if t >= 0 else 0.0


def _tone(freq, dur, attack=0.004, decay=0.12, shape="sine", glide=0.0, start=0.0):
    def f(t):
        tt = t - start
        if tt < 0 or tt > dur:
            return 0.0
        fr = freq * (1 + glide * tt / dur)
        ph = 2 * math.pi * fr * tt
        if shape == "square":
            v = 1.0 if math.sin(ph) >= 0 else -1.0
            v *= 0.45
        elif shape == "tri":
            v = 2 / math.pi * math.asin(math.sin(ph))
        else:
            v = math.sin(ph) + 0.18 * math.sin(2 * ph)
        return v * _env(tt, attack, decay)
    return f


def _noise(dur, decay=0.03, start=0.0, seed=7):
    rnd = random.Random(seed)
    table = [rnd.uniform(-1, 1) for _ in range(int(RATE * dur) + 2)]

    def f(t):
        tt = t - start
        if tt < 0 or tt > dur:
            return 0.0
        return table[int(tt * RATE)] * _env(tt, 0.001, decay)
    return f


def _design(pack, event):
    """List of generator functions + total length for one sound."""
    S = "square" if pack == "retro" else "sine"
    if pack == "minimal":
        f = {"clip": [_tone(1320, 0.08, decay=0.03)], "screenshot": [_noise(0.06, 0.012)],
             "bookmark": [_tone(990, 0.06, decay=0.025)], "record_start": [_tone(880, 0.07, decay=0.03)],
             "record_stop": [_tone(660, 0.07, decay=0.03)], "export": [_tone(1175, 0.08, decay=0.035)],
             "error": [_tone(330, 0.12, decay=0.05)]}[event]
        return f, 0.2
    soft = pack == "soft"
    d = 0.2 if soft else 0.14
    designs = {
        # signature: a short rising "wave" - two notes a fifth apart with a gentle upward glide
        "clip": [_tone(784, 0.35, decay=d, shape=S, glide=0.03), _tone(1175, 0.45, decay=d * 1.3, shape=S, glide=0.02, start=0.07),
                 _tone(1568, 0.3, decay=0.08, shape=S, start=0.14)],
        "screenshot": [_noise(0.08, 0.02), _noise(0.06, 0.015, start=0.07, seed=3)],
        "bookmark": [_tone(1046, 0.2, decay=0.06, shape=S), _tone(1318, 0.2, decay=0.06, shape=S, start=0.06)],
        "record_start": [_tone(523, 0.25, decay=d, shape=S, glide=0.5)],
        "record_stop": [_tone(784, 0.25, decay=d, shape=S, glide=-0.35)],
        "export": [_tone(659, 0.4, decay=d * 1.4, shape=S), _tone(830, 0.4, decay=d * 1.4, shape=S, start=0.05),
                   _tone(988, 0.5, decay=d * 1.6, shape=S, start=0.1)],
        "error": [_tone(311, 0.18, decay=0.07, shape=S), _tone(233, 0.25, decay=0.09, shape=S, start=0.12)],
    }
    return designs[event], 0.75 if event in ("clip", "export") else 0.45


def _render(path, gens, length, volume):
    n = int(RATE * length)
    raw = [sum(g(i / RATE) for g in gens) for i in range(n)]
    peak = max(1e-6, max(abs(x) for x in raw))
    fade = int(RATE * 0.01)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        frames = bytearray()
        for i, x in enumerate(raw):
            g = min(1.0, (n - i) / fade)
            frames += struct.pack("<h", int(32767 * 0.9 * volume * g * x / peak))
        w.writeframes(bytes(frames))


def _write(path, stereo, volume):
    left, right = stereo
    clip = lambda v: int(32767 * volume * max(-1.0, min(1.0, v)))
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(clip_sounds.RATE)
        w.writeframes(b"".join(struct.pack("<hh", clip(a), clip(b)) for a, b in zip(left, right)))
    tmp.replace(path)


class Sounds:
    def __init__(self, settings):
        self.settings = settings
        self.ffmpeg = None  # set once FFmpeg is found: clip sounds use it for their room reverb
        self._lock = threading.Lock()

    def folder(self, pack=None, volume=None):
        s = self.settings["sounds"]
        pack = pack or s["pack"]
        vol = s["volume"] if volume is None else volume
        return data_dir() / "sounds" / f"{pack}-{int(round(vol * 100))}"

    def clip_file(self, sound_id):
        """One of the 50 clip sounds, rendered at the current volume."""
        vol = self.settings["sounds"]["volume"]
        folder = data_dir() / "sounds" / f"clip2-{int(round(vol * 100))}"
        path = folder / f"{sound_id}.wav"
        if not path.exists():
            with self._lock:
                if not path.exists():
                    folder.mkdir(parents=True, exist_ok=True)
                    _write(path, clip_sounds.render(sound_id, self.ffmpeg), vol)
        return path

    def file(self, event, pack=None):
        custom = data_dir() / "sounds" / "custom" / f"{event}.wav"
        if custom.exists() and pack is None:
            return custom
        chosen = self.settings["sounds"].get("clip_sound")
        if event == "clip" and pack is None and chosen in clip_sounds.BY_ID:
            return self.clip_file(chosen)
        folder = self.folder(pack)
        path = folder / f"{event}.wav"
        if not path.exists():
            with self._lock:
                if not path.exists():
                    folder.mkdir(parents=True, exist_ok=True)
                    gens, length = _design(pack or self.settings["sounds"]["pack"], event)
                    _render(path, gens, length, self.settings["sounds"]["volume"])
        return path

    def play(self, event):
        s = self.settings["sounds"]
        key = "record" if event.startswith("record") else event
        if not s["enabled"] or not s["events"].get(key, True):
            return
        threading.Thread(target=self._play, args=(event,), daemon=True).start()

    def _play(self, event):
        try:
            path = self.file(event)
            if not IS_WIN:
                return
            import winsound
            if not Path(path).exists():
                log.warning("sound %s: file missing at %s", event, path)
                return
            # SND_FILENAME plays a PCM wav; SND_NODEFAULT means no system beep if it can't. Logged (not silent) so a
            # clip with no sound on a real PC leaves a trace to chase instead of failing invisibly.
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            log.exception("playing sound %s", event)
