"""Fifty original "clip saved" sounds, synthesised for Waver (no samples, nothing to license).

How they're made, and why they sound like instruments rather than beeps:
- Modal synthesis: each tone is a set of partials, and every partial has its own decay (the high ones die
  first), like a struck bar, bell or tine. Plucks use Karplus-Strong with a softened exciter. "Game" square
  tones are built from band-limited odd harmonics, so nothing aliases or buzzes.
- Soft attacks (2 to 6 ms) and a gentle high cut keep them from being piercing.
- Every sound goes through a stereo convolution reverb (a synthesised room impulse response, run by the
  bundled FFmpeg), then a low cut, and is levelled to the same loudness with a -3 dBFS peak ceiling.
Rendering is deterministic: the same id always gives the same sound.
"""

import array
import math
import random
import subprocess
import tempfile
from pathlib import Path

RATE = 44100
TAU = 2 * math.pi
NYQ_SAFE = 12000.0  # partials above this are dropped: they only add fizz


def _n(sec):
    return max(1, int(RATE * sec))


def note(name):
    """'A5' -> Hz."""
    names = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "G#": -1, "A": 0, "A#": 1, "B": 2}
    return 440.0 * 2 ** ((names[name[:-1]] + (int(name[-1]) - 4) * 12) / 12)


class Mix:
    """A mono dry bus that grows as voices are added."""

    def __init__(self):
        self.s = []

    def add(self, sig, at=0.0, gain=1.0):
        i0 = int(RATE * at)
        if i0 + len(sig) > len(self.s):
            self.s.extend([0.0] * (i0 + len(sig) - len(self.s)))
        s = self.s
        for i, v in enumerate(sig):
            s[i0 + i] += v * gain
        return self


def _attack(sig, sec):
    n = _n(sec)
    for i in range(min(n, len(sig))):
        sig[i] *= 0.5 - 0.5 * math.cos(math.pi * i / n)  # raised cosine: no click
    return sig


# ---------------------------------------------------------------- voices
def modal(f, modes, dur=None, attack=0.003, bend=0.0, bend_time=0.03):
    """Struck tone. modes = [(ratio, amplitude, decay seconds)]. `bend` starts the pitch that many semitones off."""
    dur = dur or max(d for _, _, d in modes) * 5
    n = _n(dur)
    out = [0.0] * n
    for ratio, amp, dec in modes:
        fr = f * ratio
        if fr >= NYQ_SAFE:
            continue
        env, k = amp, math.exp(-1.0 / (dec * RATE))
        ph = 0.0
        for i in range(n):
            b = 2 ** (bend * math.exp(-i / (bend_time * RATE)) / 12) if bend else 1.0
            ph += TAU * fr * b / RATE
            out[i] += math.sin(ph) * env
            env *= k
            if env < 1e-5:
                break
    return _attack(out, attack)


MARIMBA = [(1.0, 1.0, 0.32), (3.93, 0.32, 0.05), (9.24, 0.08, 0.015)]
VIBES = [(1.0, 1.0, 0.9), (4.0, 0.25, 0.12), (10.0, 0.05, 0.03)]
GLASS = [(1.0, 1.0, 0.7), (2.32, 0.45, 0.32), (4.25, 0.22, 0.14), (6.63, 0.1, 0.06)]
KALIMBA = [(1.0, 1.0, 0.45), (5.9, 0.16, 0.05), (2.0, 0.08, 0.2)]
WOOD = [(1.0, 1.0, 0.06), (2.57, 0.5, 0.025), (4.21, 0.2, 0.012)]
MUSICBOX = [(1.0, 1.0, 0.5), (3.0, 0.18, 0.08), (5.4, 0.07, 0.03)]
STEELPAN = [(1.0, 1.0, 0.35), (2.0, 0.5, 0.18), (3.0, 0.25, 0.08), (4.0, 0.08, 0.04)]
BELL = [(0.5, 0.35, 0.9), (1.0, 1.0, 0.8), (1.19, 0.4, 0.5), (1.5, 0.3, 0.4), (2.0, 0.35, 0.3), (2.74, 0.15, 0.15)]


def epiano(f, dur=0.9, decay=0.45, index=1.1, idx_decay=0.12, tine=0.12):
    """FM electric piano: a 1:1 modulator whose depth fades fast, plus a short high tine."""
    n, out = _n(dur), []
    env, k = 1.0, math.exp(-1.0 / (decay * RATE))
    ienv, ik = index, math.exp(-1.0 / (idx_decay * RATE))
    tenv, tk = tine, math.exp(-1.0 / (0.02 * RATE))
    w, wt = TAU * f / RATE, TAU * f * 7.0 / RATE
    for i in range(n):
        v = math.sin(w * i + ienv * math.sin(w * i)) * env
        if f * 7 < NYQ_SAFE:
            v += math.sin(wt * i) * tenv
        out.append(v)
        env *= k
        ienv *= ik
        tenv *= tk
    return _attack(out, 0.003)


def fm_bell(f, dur=1.2, ratio=3.5, index=0.9, decay=0.6, idx_decay=0.25):
    n, out = _n(dur), []
    env, k = 1.0, math.exp(-1.0 / (decay * RATE))
    ienv, ik = index, math.exp(-1.0 / (idx_decay * RATE))
    w, wm = TAU * f / RATE, TAU * f * ratio / RATE
    for i in range(n):
        out.append(math.sin(w * i + ienv * math.sin(wm * i)) * env)
        env *= k
        ienv *= ik
    return _attack(out, 0.004)


def soft_square(f, dur=0.2, decay=0.08, attack=0.003, top=4500.0):
    """Clean 'game' square: odd harmonics only up to `top` Hz, 1/k amplitudes."""
    n = _n(dur)
    out = [0.0] * n
    env, env_k = 1.0, math.exp(-1.0 / (decay * RATE))
    harmonics = [h for h in range(1, 40, 2) if f * h < top]
    w = TAU * f / RATE
    for i in range(n):
        out[i] = sum(math.sin(w * i * h) / h for h in harmonics) * 0.7 * env
        env *= env_k
    return _attack(out, attack)


def tone(f, dur=0.4, decay=0.15, attack=0.004, to=None, curve=1.0, tri=0.0, vibrato=0.0):
    """Sine (optionally with a little 3rd harmonic for warmth) with an optional glide."""
    n, out = _n(dur), []
    env, k = 1.0, math.exp(-1.0 / (decay * RATE))
    ph = 0.0
    for i in range(n):
        fr = f if to is None else f + (to - f) * ((i / n) ** curve)
        if vibrato:
            fr *= 1 + vibrato * math.sin(TAU * 5.5 * i / RATE)
        ph += TAU * fr / RATE
        out.append((math.sin(ph) - tri * math.sin(3 * ph) / 9) * env)
        env *= k
    return _attack(out, attack)


def pluck(f, dur=0.9, damp=0.996, tone_hz=3000, seed=1):
    """Karplus-Strong with a low-passed exciter: a nylon-ish pluck instead of a harsh one."""
    rnd = random.Random(seed)
    period = max(2, int(RATE / f))
    y, a = 0.0, 1 - math.exp(-TAU * tone_hz / RATE)
    line = []
    for _ in range(period):
        y += a * (rnd.uniform(-1, 1) - y)
        line.append(y)
    out = []
    for i in range(_n(dur)):
        j = i % period
        v = line[j]
        line[j] = damp * 0.5 * (v + line[(j + 1) % period])
        out.append(v)
    return _attack(out, 0.001)


def noise(dur, seed=7, pink=False):
    rnd = random.Random(seed)
    out, b0, b1, b2 = [], 0.0, 0.0, 0.0
    for _ in range(_n(dur)):
        w = rnd.uniform(-1, 1)
        if pink:  # Paul Kellet's economy pink filter
            b0 = 0.99765 * b0 + w * 0.0990460
            b1 = 0.96300 * b1 + w * 0.2965164
            b2 = 0.57000 * b2 + w * 1.0526913
            w = (b0 + b1 + b2 + w * 0.1848) * 0.25
        out.append(w)
    return out


def shape(sig, attack, decay):
    """Attack ramp then exponential decay."""
    a, k, env = _n(attack), math.exp(-1.0 / (decay * RATE)), 1.0
    out = []
    for i, v in enumerate(sig):
        g = (0.5 - 0.5 * math.cos(math.pi * i / a)) if i < a else 1.0
        out.append(v * g * env)
        if i >= a:
            env *= k
    return out


def bandpass(sig, center, q=1.0):
    """RBJ band-pass; center may be a function of time."""
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    b0 = b2 = a1 = a2 = 0.0
    for i, x in enumerate(sig):
        if i % 32 == 0:
            fc = center(i / RATE) if callable(center) else center
            fc = min(max(fc, 40.0), 16000.0)
            w0 = TAU * fc / RATE
            al = math.sin(w0) / (2 * q)
            a0 = 1 + al
            b0, b2, a1, a2 = al / a0, -al / a0, -2 * math.cos(w0) / a0, (1 - al) / a0
        y = b0 * x + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out.append(y)
    return out


def lowpass(sig, fc):
    out, y = [], 0.0
    a = 1 - math.exp(-TAU * fc / RATE)
    for x in sig:
        y += a * (x - y)
        out.append(y)
    return out


def click(seed=3, center=3000, decay=0.004, q=0.8):
    return shape(bandpass(noise(0.03, seed), center, q), 0.0005, decay)


def thump(f0=150, f1=60, dur=0.25, decay=0.08):
    return tone(f0, dur, decay=decay, attack=0.002, to=f1, curve=0.35)


def pop(f0=320, f1=900, dur=0.09, decay=0.035):
    return tone(f0, dur, decay=decay, attack=0.0015, to=f1, curve=0.4)


def swish(dur=0.22, lo=700, hi=4200, seed=11):
    return shape(bandpass(noise(dur, seed, pink=True), lambda t: lo * (hi / lo) ** (t / dur), q=1.1), dur * 0.55, dur * 0.18)


def chord(fs, voice, strum=0.025):
    m = Mix()
    for k, f in enumerate(fs):
        m.add(voice(f), at=k * strum, gain=1 / len(fs) ** 0.5)
    return m.s


# ---------------------------------------------------------------- the fifty: each returns (dry mono samples, reverb amount)
R = {}


def sound(sid, name, family):
    def deco(fn):
        R[sid] = (name, family, fn)
        return fn
    return deco


@sound("tide", "Tide", "Waver")
def _tide():
    m = Mix()
    m.add(swish(0.28, 500, 2600, seed=5), gain=0.35)
    m.add(modal(note("E5"), VIBES, dur=1.0), at=0.12, gain=0.55)
    m.add(modal(note("B5"), VIBES, dur=1.0), at=0.2, gain=0.5)
    m.add(pop(500, 1100, 0.08, 0.03), at=0.12, gain=0.25)
    return m.s, 0.32


@sound("tide-low", "Tide Low", "Waver")
def _tide_low():
    m = Mix()
    m.add(swish(0.3, 300, 1600, seed=6), gain=0.3)
    m.add(modal(note("A4"), VIBES, dur=1.1), at=0.13, gain=0.6)
    m.add(modal(note("E5"), VIBES, dur=1.1), at=0.21, gain=0.5)
    return m.s, 0.35


@sound("marimba-tap", "Marimba Tap", "Mallets")
def _marimba_tap():
    return modal(note("A5"), MARIMBA, dur=0.8), 0.2


@sound("marimba-double", "Marimba Double", "Mallets")
def _marimba_double():
    m = Mix()
    m.add(modal(note("E5"), MARIMBA, dur=0.7), gain=0.8)
    m.add(modal(note("A5"), MARIMBA, dur=0.8), at=0.09)
    return m.s, 0.22


@sound("marimba-rise", "Marimba Rise", "Mallets")
def _marimba_rise():
    m = Mix()
    for k, nm in enumerate(["C#5", "E5", "A5"]):
        m.add(modal(note(nm), MARIMBA, dur=0.7), at=k * 0.07, gain=0.75 + 0.1 * k)
    return m.s, 0.22


@sound("vibes", "Vibes", "Mallets")
def _vibes():
    sig = modal(note("C#6"), VIBES, dur=1.3)
    return [v * (1 - 0.18 * (0.5 + 0.5 * math.sin(TAU * 5.2 * i / RATE))) for i, v in enumerate(sig)], 0.3


@sound("vibes-fifth", "Vibes Fifth", "Mallets")
def _vibes_fifth():
    m = Mix()
    m.add(modal(note("D5"), VIBES, dur=1.3), gain=0.7)
    m.add(modal(note("A5"), VIBES, dur=1.3), at=0.06, gain=0.7)
    return m.s, 0.3


@sound("kalimba", "Kalimba", "Mallets")
def _kalimba():
    m = Mix()
    m.add(modal(note("D6"), KALIMBA, dur=1.0))
    m.add(click(9, 1800, 0.003), gain=0.12)
    return m.s, 0.25


@sound("kalimba-pair", "Kalimba Pair", "Mallets")
def _kalimba_pair():
    m = Mix()
    m.add(modal(note("A5"), KALIMBA, dur=1.0), gain=0.8)
    m.add(modal(note("D6"), KALIMBA, dur=1.0), at=0.1)
    return m.s, 0.25


@sound("steel-pan", "Steel Pan", "Mallets")
def _steel_pan():
    return modal(note("G5"), STEELPAN, dur=0.9, bend=-0.6, bend_time=0.02), 0.22


@sound("music-box", "Music Box", "Mallets")
def _music_box():
    m = Mix()
    m.add(modal(note("E6"), MUSICBOX, dur=1.0), gain=0.7)
    m.add(modal(note("B6"), MUSICBOX, dur=1.0), at=0.12, gain=0.55)
    return m.s, 0.3


@sound("wood-tap", "Wood Tap", "Mallets")
def _wood_tap():
    m = Mix()
    m.add(modal(620, WOOD, dur=0.3, attack=0.0008))
    m.add(click(4, 2500, 0.002), gain=0.15)
    return m.s, 0.14


@sound("glass", "Glass", "Bells")
def _glass():
    return modal(note("E6"), GLASS, dur=1.4, attack=0.002), 0.3


@sound("glass-pair", "Glass Pair", "Bells")
def _glass_pair():
    m = Mix()
    m.add(modal(note("B5"), GLASS, dur=1.4), gain=0.7)
    m.add(modal(note("E6"), GLASS, dur=1.4), at=0.09, gain=0.7)
    return m.s, 0.3


@sound("soft-bell", "Soft Bell", "Bells")
def _soft_bell():
    return modal(note("A5"), BELL, dur=1.8, attack=0.004), 0.35


@sound("bell-keys", "Bell Keys", "Bells")
def _bell_keys():
    return fm_bell(note("D6"), 1.3, ratio=3.5, index=0.7, decay=0.55), 0.3


@sound("wind-chime", "Wind Chime", "Bells")
def _wind_chime():
    rnd = random.Random(42)
    m = Mix()
    for k, nm in enumerate(["E6", "G#6", "B6", "C#7"]):
        m.add(modal(note(nm), GLASS, dur=1.0, attack=0.002), at=k * 0.055 + rnd.uniform(0, 0.02), gain=0.45)
    return m.s, 0.4


@sound("gentle-ding", "Gentle Ding", "Bells")
def _gentle_ding():
    return modal(note("D6"), [(1.0, 1.0, 0.7), (2.0, 0.12, 0.2), (3.0, 0.04, 0.08)], dur=1.5, attack=0.005), 0.4


@sound("soft-keys", "Soft Keys", "Keys")
def _soft_keys():
    return epiano(note("A5"), 1.0), 0.25


@sound("keys-chord", "Keys Chord", "Keys")
def _keys_chord():
    return chord([note("E5"), note("A5"), note("C#6")], lambda f: epiano(f, 1.1), strum=0.02), 0.28


@sound("keys-rise", "Keys Rise", "Keys")
def _keys_rise():
    m = Mix()
    for k, nm in enumerate(["C#5", "E5", "A5"]):
        m.add(epiano(note(nm), 0.9), at=k * 0.075, gain=0.7)
    return m.s, 0.28


@sound("soft-pluck", "Soft Pluck", "Strings")
def _soft_pluck():
    return lowpass(pluck(note("A5"), 1.0, damp=0.995, tone_hz=1600, seed=2), 3500), 0.25


@sound("pluck-duo", "Pluck Duo", "Strings")
def _pluck_duo():
    m = Mix()
    m.add(pluck(note("E5"), 1.0, tone_hz=2200, seed=3), gain=0.75)
    m.add(pluck(note("B5"), 1.0, tone_hz=2200, seed=5), at=0.06, gain=0.75)
    return m.s, 0.25


@sound("harp-up", "Harp Up", "Strings")
def _harp_up():
    m = Mix()
    for k, nm in enumerate(["A4", "C#5", "E5", "A5", "C#6"]):
        m.add(pluck(note(nm), 0.9, damp=0.997, tone_hz=2800, seed=10 + k), at=k * 0.045, gain=0.55)
    return m.s, 0.3


@sound("bright-pluck", "Bright Pluck", "Strings")
def _bright_pluck():
    return lowpass(pluck(note("D6"), 0.8, damp=0.994, tone_hz=3500, seed=7), 6000), 0.22


@sound("pop", "Pop", "Pops")
def _pop():
    return pop(330, 880), 0.15


@sound("bubble", "Bubble", "Pops")
def _bubble():
    return pop(650, 1300, 0.08, 0.03), 0.18


@sound("double-pop", "Double Pop", "Pops")
def _double_pop():
    m = Mix()
    m.add(pop(330, 760))
    m.add(pop(440, 1050), at=0.085)
    return m.s, 0.15


@sound("droplet", "Droplet", "Pops")
def _droplet():
    m = Mix()
    m.add(tone(1400, 0.06, decay=0.02, attack=0.0008, to=700, curve=0.5), gain=0.6)
    m.add(pop(700, 1250, 0.12, 0.045), at=0.025)
    return m.s, 0.25


@sound("two-tone", "Two Tone", "Tones")
def _two_tone():
    m = Mix()
    m.add(tone(note("A5"), 0.5, decay=0.12, tri=0.6), gain=0.8)
    m.add(tone(note("E6"), 0.7, decay=0.2, tri=0.6), at=0.09, gain=0.8)
    return m.s, 0.28


@sound("three-tone", "Three Tone", "Tones")
def _three_tone():
    m = Mix()
    for k, nm in enumerate(["E5", "A5", "C#6"]):
        m.add(tone(note(nm), 0.6, decay=0.13 + 0.05 * k, tri=0.6), at=k * 0.08, gain=0.7)
    return m.s, 0.28


@sound("octave", "Octave", "Tones")
def _octave():
    m = Mix()
    m.add(tone(note("A5"), 1.0, decay=0.35, attack=0.006), gain=0.7)
    m.add(tone(note("A6"), 0.8, decay=0.2, attack=0.006), gain=0.25)
    return m.s, 0.35


@sound("glide-up", "Glide Up", "Tones")
def _glide_up():
    return tone(note("A5"), 0.5, decay=0.14, attack=0.006, to=note("A6"), curve=0.5, tri=0.4), 0.3


@sound("soft-confirm", "Soft Confirm", "Tones")
def _soft_confirm():
    m = Mix()
    m.add(tone(note("D6"), 0.35, decay=0.08, tri=0.5), gain=0.6)
    m.add(tone(note("A6"), 0.6, decay=0.18, tri=0.5), at=0.07, gain=0.5)
    return m.s, 0.3


@sound("air-swish", "Air Swish", "Motion")
def _air_swish():
    return swish(0.22, 700, 3400, seed=13), 0.25


@sound("whoosh-in", "Whoosh In", "Motion")
def _whoosh_in():
    m = Mix()
    m.add(swish(0.32, 300, 2500, seed=14), gain=0.9)
    m.add(thump(120, 70, 0.25, 0.07), at=0.27, gain=0.5)
    return m.s, 0.25


@sound("swish-glass", "Swish Glass", "Motion")
def _swish_glass():
    m = Mix()
    m.add(swish(0.25, 700, 3500, seed=15), gain=0.6)
    m.add(modal(note("E6"), GLASS, dur=1.2), at=0.2, gain=0.6)
    return m.s, 0.32


@sound("riser", "Riser", "Motion")
def _riser():
    m = Mix()
    rise = shape(bandpass(noise(0.4, 16, pink=True), lambda t: 400 * 8 ** (t / 0.4), q=2.0), 0.35, 0.05)
    m.add(rise, gain=0.7)
    m.add(modal(note("A5"), VIBES, dur=1.0), at=0.36, gain=0.6)
    return m.s, 0.3


@sound("shutter", "Shutter", "Camera")
def _shutter():
    m = Mix()
    m.add(click(31, 2600, 0.004, 0.9))
    m.add(thump(260, 160, 0.05, 0.012), gain=0.4)
    m.add(click(32, 1900, 0.006, 0.9), at=0.065, gain=0.8)
    m.add(thump(220, 140, 0.05, 0.012), at=0.065, gain=0.35)
    return lowpass(m.s, 6000), 0.12


@sound("soft-shutter", "Soft Shutter", "Camera")
def _soft_shutter():
    m = Mix()
    m.add(lowpass(click(33, 1800, 0.005, 0.7), 4000))
    m.add(lowpass(click(34, 1400, 0.007, 0.7), 3500), at=0.07, gain=0.8)
    return m.s, 0.15


@sound("snap-ding", "Snap Ding", "Camera")
def _snap_ding():
    m = Mix()
    m.add(click(35, 3000, 0.004), gain=0.8)
    m.add(modal(note("E6"), GLASS, dur=1.2), at=0.05, gain=0.5)
    return m.s, 0.28


@sound("deep-pop", "Deep Pop", "Percussion")
def _deep_pop():
    m = Mix()
    m.add(thump(170, 75, 0.3, 0.09))
    m.add(click(41, 2000, 0.003), gain=0.15)
    return m.s, 0.15


@sound("thock", "Thock", "Percussion")
def _thock():
    m = Mix()
    m.add(shape(bandpass(noise(0.08, 51), 900, 1.4), 0.0008, 0.012))
    m.add(thump(260, 180, 0.08, 0.02), gain=0.5)
    return m.s, 0.12


@sound("tick-tock", "Tick Tock", "Percussion")
def _tick_tock():
    m = Mix()
    m.add(modal(1500, WOOD, dur=0.15, attack=0.0005), gain=0.6)
    m.add(modal(1100, WOOD, dur=0.15, attack=0.0005), at=0.11, gain=0.6)
    return m.s, 0.15


@sound("coin", "Coin", "Game")
def _coin():
    m = Mix()
    m.add(soft_square(note("B5"), 0.07, decay=0.5))
    m.add(soft_square(note("E6"), 0.4, decay=0.12), at=0.07)
    return m.s, 0.18


@sound("level-up", "Level Up", "Game")
def _level_up():
    m = Mix()
    for k, nm in enumerate(["A4", "C#5", "E5", "A5"]):
        m.add(soft_square(note(nm), 0.18 if k < 3 else 0.5, decay=0.06 if k < 3 else 0.16), at=k * 0.065, gain=0.8)
    return m.s, 0.2


@sound("reward", "Reward", "Game")
def _reward():
    m = Mix()
    m.add(chord([note("A5"), note("C#6"), note("E6")], lambda f: modal(f, GLASS, dur=1.3), strum=0.035), gain=0.9)
    m.add(tone(note("A6"), 0.5, decay=0.15, attack=0.01), at=0.12, gain=0.12)
    return m.s, 0.33


@sound("power-chime", "Power Chime", "Game")
def _power_chime():
    m = Mix()
    for k, nm in enumerate(["E5", "A5", "C#6", "E6"]):
        m.add(tone(note(nm), 0.4, decay=0.1, tri=0.8), at=k * 0.05, gain=0.6)
    m.add(modal(note("A6"), GLASS, dur=1.0), at=0.2, gain=0.25)
    return m.s, 0.3


@sound("blip-blip", "Blip Blip", "Sci-fi")
def _blip_blip():
    m = Mix()
    m.add(tone(1320, 0.08, decay=0.025, attack=0.002), gain=0.7)
    m.add(tone(1760, 0.1, decay=0.03, attack=0.002), at=0.075, gain=0.7)
    return m.s, 0.2


@sound("hologram", "Hologram", "Sci-fi")
def _hologram():
    return chord([note("A5"), note("E6")], lambda f: fm_bell(f, 1.2, ratio=2.01, index=0.6, decay=0.5), strum=0.04), 0.4


@sound("cork", "Cork", "Pops")
def _cork():
    m = Mix()
    m.add(pop(180, 420, 0.1, 0.035))
    m.add(click(21, 1200, 0.006, 1.2), gain=0.25)
    return m.s, 0.14


@sound("keys-fifth", "Keys Fifth", "Keys")
def _keys_fifth():
    return chord([note("D5"), note("A5")], lambda f: epiano(f, 1.0, index=0.8), strum=0.0), 0.28


# Display order (and numbering)
ORDER = ["tide", "tide-low", "marimba-tap", "marimba-double", "marimba-rise", "vibes", "vibes-fifth", "kalimba",
         "kalimba-pair", "steel-pan", "music-box", "wood-tap", "glass", "glass-pair", "soft-bell", "bell-keys",
         "wind-chime", "gentle-ding", "soft-keys", "keys-chord", "keys-rise", "keys-fifth", "soft-pluck", "pluck-duo",
         "harp-up", "bright-pluck", "pop", "bubble", "double-pop", "droplet", "cork", "two-tone", "three-tone",
         "octave", "glide-up", "soft-confirm", "air-swish", "whoosh-in", "swish-glass", "riser", "shutter",
         "soft-shutter", "snap-ding", "deep-pop", "thock", "tick-tock", "coin", "level-up", "reward", "power-chime"]
SOUNDS = [(sid, R[sid][0], R[sid][1], R[sid][2]) for sid in ORDER]
BY_ID = {sid: (name, family, fn) for sid, name, family, fn in SOUNDS}


def catalogue():
    return [{"id": sid, "name": name, "family": family} for sid, name, family, _ in SOUNDS]


# ---------------------------------------------------------------- room, levels, output
ROOMS = {"room": dict(seconds=1.1, t60=0.85, seed=1, pre=0.012, bright=0.35),
         "deep": dict(seconds=2.4, t60=1.9, seed=5, pre=0.028, bright=0.22)}  # deep: cave / underwater


def _impulse(seconds=1.1, t60=0.85, seed=1, pre=0.012, bright=0.35):
    """Stereo room impulse response: early reflections, then a decaying tail that darkens as it fades."""
    chans = []
    for ch in range(2):
        rnd = random.Random(seed * 10 + ch)
        n = _n(seconds)
        out = [0.0] * n
        out[0] = 0.0
        for ms, g in ((7, 0.5), (11, 0.35), (17, 0.3), (23, 0.22), (31, 0.18), (43, 0.12)):
            i = int(RATE * (ms + ch * 1.7 + rnd.uniform(-0.8, 0.8)) / 1000)
            out[i] += g * (1 if rnd.random() > 0.5 else -1)
        pre_n, y = _n(pre), 0.0
        for i in range(pre_n, n):
            t = (i - pre_n) / RATE
            fc = 9000 * math.exp(-t / bright) + 1800
            y += (1 - math.exp(-TAU * fc / RATE)) * (rnd.uniform(-1, 1) - y)
            out[i] += y * 0.35 * math.exp(-6.9 * t / t60)
        chans.append(out)
    # Unit energy per channel, so the "wet" amount means the same thing for every sound.
    for ch in chans:
        e = math.sqrt(sum(v * v for v in ch)) or 1.0
        for i in range(len(ch)):
            ch[i] /= e
    return chans


_IR = {}


def _reverb(dry, wet, ffmpeg, room="room"):
    """Stereo convolution reverb through FFmpeg; returns (left, right). Falls back to dry if FFmpeg can't run.

    `dry` is a mono list or a (left, right) pair."""
    stereo = isinstance(dry, tuple)
    pad = [0.0] * _n(ROOMS[room]["seconds"])
    left, right = (list(dry[0]) + pad, list(dry[1]) + pad) if stereo else (list(dry) + pad, list(dry) + pad)
    if not ffmpeg or wet <= 0:
        return left, right
    if room not in _IR:
        _IR[room] = _impulse(**ROOMS[room])
    with tempfile.TemporaryDirectory() as d:
        dp, ip = Path(d) / "dry.f32", Path(d) / "ir.f32"
        src = array.array("f")
        for a, b in zip(left, right):
            src.append(a)
            src.append(b)
        dp.write_bytes(src.tobytes())
        inter = array.array("f")
        for a, b in zip(*_IR[room]):
            inter.append(a)
            inter.append(b)
        ip.write_bytes(inter.tobytes())
        graph = (f"[0:a]asplit=2[d][w];[w][1:a]afir=gtype=none[r];"
                 f"[d][r]amix=inputs=2:weights='1 {wet:.3f}':normalize=0,highpass=f=110,treble=g=-2:f=7000")
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
                                "-i", str(dp), "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", str(ip),
                                "-filter_complex", graph, "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"],
                               capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return left, right
        if r.returncode != 0 or not r.stdout:
            return left, right
        out = array.array("f")
        out.frombytes(r.stdout[: len(r.stdout) // 8 * 8])
        return list(out[0::2]), list(out[1::2])


def _level(left, right, peak_db=-3.0, loud_db=-19.0):
    """Trim the silent tail, fade out, then set loudness (loudest 150 ms) under a peak ceiling."""
    thr = 10 ** (-60 / 20)
    end = len(left)
    while end > 1 and abs(left[end - 1]) < thr and abs(right[end - 1]) < thr:
        end -= 1
    end = min(len(left), end + _n(0.02))
    left, right = left[:end], right[:end]
    f = _n(0.03)
    for i in range(max(0, end - f), end):
        g = (end - i) / f
        left[i] *= g
        right[i] *= g
    peak = max(1e-9, max(abs(v) for v in left), max(abs(v) for v in right))
    win, loud = _n(0.15), 1e-9
    for s in range(0, max(1, end - win), win // 3):
        e = sum(left[i] * left[i] + right[i] * right[i] for i in range(s, min(end, s + win)))
        loud = max(loud, math.sqrt(e / (2 * win)))
    g = min(10 ** (peak_db / 20) / peak, 10 ** (loud_db / 20) / loud)
    return [v * g for v in left], [v * g for v in right]


# Room amount per sound is its recipe's value times this (2.0 unless listed): a touch of space everywhere,
# less on sounds whose own ring already carries them.
WET_SCALE = {"vibes": 1.1, "tide": 1.3, "tide-low": 1.4, "riser": 1.2, "droplet": 1.3, "bubble": 1.4, "pop": 1.6,
             "double-pop": 1.5, "air-swish": 1.5, "wind-chime": 1.5}


def render(sound_id, ffmpeg=None):
    """(left, right) samples in -1..1 for one sound."""
    made = BY_ID[sound_id][2]()
    dry, wet, room = made if len(made) == 3 else (*made, "room")
    wet = min(0.8, wet * WET_SCALE.get(sound_id, 2.0))
    left, right = _reverb(dry if isinstance(dry, tuple) else list(dry), wet, ffmpeg, room)
    return _level(left, right)


def _add_ocean():
    """The ocean set (51-100) lives in ocean_sounds.py and shares this engine."""
    from . import ocean_sounds
    for sid, name, family, fn in ocean_sounds.SOUNDS:
        SOUNDS.append((sid, name, family, fn))
        BY_ID[sid] = (name, family, fn)
        WET_SCALE.setdefault(sid, 1.4)


_add_ocean()
