"""Fifty ocean sounds (drops, bubbles, waves, underwater, sonar, ripples, sea life, tide chimes).

Built with the same engine as clip_sounds.py, plus a few water-specific voices:
- bubble(): a sine whose pitch rises as it decays, the way a real air bubble's resonance does.
- drop(): a soft low "plop" followed by the rising "plink" of the surface closing.
- swell(): pink noise through a filter that opens and closes with the wave, with sparse foam fizz on the tail.
- wobble tones: struck tones whose pitch ripples and settles, like a chime heard through water.
Most of them move in stereo, and the deep ones use the long dark "deep" room.
"""

import math
import random

from .clip_sounds import (GLASS, KALIMBA, RATE, TAU, VIBES, _attack, _n, bandpass, epiano, fm_bell, lowpass, modal,
                          noise, note, pluck, shape, swish, tone)


class Stereo:
    """A stereo dry bus with equal-power panning (-1 left .. 1 right)."""

    def __init__(self):
        self.l, self.r = [], []

    def add(self, sig, at=0.0, gain=1.0, pan=0.0):
        sig = fade_out(list(sig), min(0.15, len(sig) * 0.3 / RATE))
        i0 = int(RATE * at)
        need = i0 + len(sig)
        if need > len(self.l):
            self.l.extend([0.0] * (need - len(self.l)))
            self.r.extend([0.0] * (need - len(self.r)))
        a = (pan + 1) * math.pi / 4
        gl, gr = math.cos(a) * gain, math.sin(a) * gain
        for i, v in enumerate(sig):
            self.l[i0 + i] += v * gl
            self.r[i0 + i] += v * gr
        return self

    @property
    def s(self):
        return (self.l, self.r)


# ---------------------------------------------------------------- water voices
def fade_out(sig, seconds):
    """Raised-cosine fade over the last `seconds`, so a voice never stops with a click."""
    k = min(len(sig), max(1, int(RATE * seconds)))
    n = len(sig)
    for j in range(k):
        sig[n - k + j] *= 0.5 + 0.5 * math.cos(math.pi * (j + 1) / k)
    return sig


def bubble(f0, dur=0.07, rise=0.6, decay=0.025):
    """Pitch climbs by `rise` (fraction) over the bubble's life."""
    n, out, ph = _n(dur), [], 0.0
    env, k = 1.0, math.exp(-1.0 / (decay * RATE))
    for i in range(n):
        ph += TAU * f0 * (1 + rise * i / n) / RATE
        out.append(math.sin(ph) * env)
        env *= k
    return fade_out(_attack(out, 0.0012), max(0.008, dur * 0.35))


def drop(f0=900, plop=180, gain_plop=0.5):
    """Plop + plink."""
    out = [v * gain_plop for v in tone(plop, 0.05, decay=0.012, attack=0.001, to=plop * 0.7)]
    plink = bubble(f0, 0.12, rise=0.9, decay=0.04)
    start = _n(0.012)
    out.extend([0.0] * max(0, start + len(plink) - len(out)))
    for i, v in enumerate(plink):
        out[start + i] += v
    return out


def swell(dur=0.9, lo=250, hi=1800, peak=0.45, seed=3, foam=0.0):
    """A wave: filtered noise that rises to a crest at `peak` (fraction of dur) and falls away."""
    n = _n(dur)
    sig = noise(dur, seed, pink=True)
    env = []
    for i in range(n):
        x = i / n
        e = (x / peak) ** 1.6 if x < peak else math.exp(-(x - peak) / (1 - peak) * 3.2)
        env.append(e)
    filt = bandpass(sig, lambda t: lo + (hi - lo) * max(0.0, 1 - abs(t / dur - peak) / max(peak, 1 - peak)), q=0.7)
    out = [v * e * 2.2 for v, e in zip(filt, env)]
    if foam:
        rnd = random.Random(seed + 100)
        hiss = bandpass(noise(dur, seed + 7), 3800, q=1.2)
        for i in range(n):
            x = i / n
            if x > peak * 0.8 and rnd.random() < 0.006:  # sparse fizz on the falling side
                for j in range(min(140, n - i)):
                    out[i + j] += hiss[(i + j) % n] * foam * 0.6 * math.exp(-j / 40) * (1 - x)
    return lowpass(out, 2600)  # keep the wash soft, not hissy


def wobble(f, modes, dur=1.2, rate=6.0, depth=0.012, settle=0.35, attack=0.003):
    """Struck tone whose pitch ripples and settles."""
    n = _n(dur)
    out = [0.0] * n
    for ratio, amp, dec in modes:
        fr = f * ratio
        if fr >= 12000:
            continue
        env, k, ph = amp, math.exp(-1.0 / (dec * RATE)), 0.0
        for i in range(n):
            t = i / RATE
            ph += TAU * fr * (1 + depth * math.exp(-t / settle) * math.sin(TAU * rate * t)) / RATE
            out[i] += math.sin(ph) * env
            env *= k
            if env < 1e-5:
                break
    return fade_out(_attack(out, attack), 0.25)


def sonar(f=1250, dur=1.0, decay=0.28):
    return fade_out(tone(f, dur, decay=decay, attack=0.004, to=f * 0.985, curve=0.6), 0.15)


def glide(points, dur, vibrato=0.0, partials=((1, 1.0),), attack=0.05, release=0.2):
    """A sung tone through a list of frequencies (whale / siren)."""
    n, out, ph = _n(dur), [], 0.0
    segs = len(points) - 1
    for i in range(n):
        x = i / n * segs
        j = min(int(x), segs - 1)
        fr = points[j] + (points[j + 1] - points[j]) * (0.5 - 0.5 * math.cos(math.pi * (x - j)))
        if vibrato:
            fr *= 1 + vibrato * math.sin(TAU * 5 * i / RATE)
        ph += TAU * fr / RATE
        t = i / RATE
        env = min(1.0, t / attack) * min(1.0, (dur - t) / release)
        out.append(sum(a * math.sin(ph * r) for r, a in partials) * env)
    return out


def chorus(sig_fn, f, detune=0.004):
    """Two slightly detuned copies, one each side."""
    st = Stereo()
    st.add(sig_fn(f * (1 - detune)), pan=-0.7, gain=0.7)
    st.add(sig_fn(f * (1 + detune)), pan=0.7, gain=0.7)
    return st


# ---------------------------------------------------------------- the fifty
O = {}


def sound(sid, name, family):
    def deco(fn):
        def made():
            dry, *rest = fn()
            tail = lambda x: fade_out(list(x), min(0.25, len(x) * 0.3 / RATE))
            dry = (tail(dry[0]), tail(dry[1])) if isinstance(dry, tuple) else tail(dry)
            return (dry, *rest)
        O[sid] = (name, family, made)
        return fn
    return deco


# Drops
@sound("single-drop", "Single Drop", "Drops")
def _single_drop():
    return drop(950), 0.25


@sound("drop-pair", "Drop Pair", "Drops")
def _drop_pair():
    st = Stereo()
    st.add(drop(820), pan=-0.4)
    st.add(drop(1100, plop=220), at=0.13, pan=0.4, gain=0.85)
    return st.s, 0.25


@sound("cave-drip", "Cave Drip", "Drops")
def _cave_drip():
    return drop(780, plop=160, gain_plop=0.35), 0.45, "deep"


@sound("drip-plink", "Drip Plink", "Drops")
def _drip_plink():
    return bubble(1500, 0.1, rise=1.0, decay=0.03), 0.3


@sound("rain-tap", "Rain Tap", "Drops")
def _rain_tap():
    rnd = random.Random(8)
    st = Stereo()
    for k in range(5):
        st.add(drop(rnd.uniform(800, 1500), plop=rnd.uniform(160, 260), gain_plop=0.3), at=k * 0.055 + rnd.uniform(0, 0.03),
               pan=rnd.uniform(-0.8, 0.8), gain=rnd.uniform(0.45, 0.75))
    return st.s, 0.25


@sound("drop-scale", "Drop Scale", "Drops")
def _drop_scale():
    st = Stereo()
    for k, nm in enumerate(["E5", "A5", "C#6"]):
        st.add(bubble(note(nm), 0.12, rise=0.25, decay=0.05), at=k * 0.09, pan=-0.5 + 0.5 * k, gain=0.8)
    return st.s, 0.3


@sound("leaf-drip", "Leaf Drip", "Drops")
def _leaf_drip():
    st = Stereo()
    st.add(drop(1250, plop=300, gain_plop=0.25), pan=0.3)
    st.add(bubble(1900, 0.06, rise=0.6, decay=0.02), at=0.21, pan=-0.3, gain=0.45)
    return st.s, 0.28


@sound("deep-drop", "Deep Drop", "Drops")
def _deep_drop():
    return drop(520, plop=110, gain_plop=0.7), 0.35, "deep"


# Bubbles
@sound("bubble-rise", "Bubble Rise", "Bubbles")
def _bubble_rise():
    st = Stereo()
    for k in range(6):
        st.add(bubble(520 * 1.17 ** k, 0.06, rise=0.5, decay=0.022), at=k * 0.05, pan=-0.6 + 0.24 * k, gain=0.7)
    return st.s, 0.22


@sound("bubble-burst", "Bubble Burst", "Bubbles")
def _bubble_burst():
    rnd = random.Random(21)
    st = Stereo()
    for _ in range(10):
        st.add(bubble(rnd.uniform(600, 1800), rnd.uniform(0.03, 0.06), rise=rnd.uniform(0.3, 0.8), decay=0.015),
               at=rnd.uniform(0, 0.18), pan=rnd.uniform(-0.9, 0.9), gain=rnd.uniform(0.3, 0.6))
    return st.s, 0.2


@sound("little-bubble", "Little Bubble", "Bubbles")
def _little_bubble():
    return bubble(1300, 0.05, rise=0.7, decay=0.018), 0.2


@sound("big-bubble", "Big Bubble", "Bubbles")
def _big_bubble():
    return bubble(330, 0.14, rise=0.45, decay=0.05), 0.25


@sound("bubble-chime", "Bubble Chime", "Bubbles")
def _bubble_chime():
    st = Stereo()
    st.add(bubble(700, 0.07, rise=0.6), pan=-0.3)
    st.add(modal(note("E6"), GLASS, dur=1.2), at=0.06, pan=0.25, gain=0.5)
    return st.s, 0.3


@sound("fizz", "Fizz", "Bubbles")
def _fizz():
    rnd = random.Random(33)
    st = Stereo()
    for _ in range(22):
        st.add(bubble(rnd.uniform(1800, 3200), 0.02, rise=0.6, decay=0.006), at=rnd.uniform(0, 0.35),
               pan=rnd.uniform(-1, 1), gain=rnd.uniform(0.15, 0.35))
    return st.s, 0.2


@sound("bubble-chord", "Bubble Chord", "Bubbles")
def _bubble_chord():
    st = Stereo()
    for k, nm in enumerate(["A5", "C#6", "E6"]):
        st.add(bubble(note(nm), 0.1, rise=0.2, decay=0.045), at=k * 0.025, pan=(k - 1) * 0.6, gain=0.6)
    return st.s, 0.3


@sound("bubble-trail", "Bubble Trail", "Bubbles")
def _bubble_trail():
    rnd = random.Random(44)
    st = Stereo()
    for k in range(8):
        st.add(bubble(rnd.uniform(700, 1200) * (1 + k * 0.05), 0.05, rise=0.6, decay=0.02), at=k * 0.04,
               pan=-0.9 + k * 0.25, gain=0.55)
    return st.s, 0.25


# Waves
@sound("small-wave", "Small Wave", "Waves")
def _small_wave():
    return swell(0.7, 250, 1600, peak=0.4, seed=4, foam=0.4), 0.2


@sound("wave-swell", "Wave Swell", "Waves")
def _wave_swell():
    st = Stereo()
    st.add(swell(1.0, 200, 1900, peak=0.5, seed=5), pan=-0.4)
    st.add(swell(1.0, 220, 1700, peak=0.52, seed=6), pan=0.4)
    return st.s, 0.25


@sound("shore-wash", "Shore Wash", "Waves")
def _shore_wash():
    st = Stereo()
    st.add(swell(1.1, 300, 2400, peak=0.3, seed=7, foam=0.9), pan=-0.3)
    st.add(swell(1.1, 320, 2200, peak=0.32, seed=8, foam=0.9), pan=0.3)
    return st.s, 0.22


@sound("surf-hit", "Surf Hit", "Waves")
def _surf_hit():
    st = Stereo()
    st.add(swell(0.6, 400, 3200, peak=0.2, seed=9, foam=0.6))
    st.add(tone(110, 0.3, decay=0.08, attack=0.004, to=70), gain=0.35)
    return st.s, 0.22


@sound("wave-ding", "Wave Ding", "Waves")
def _wave_ding():
    st = Stereo()
    st.add(swell(0.6, 250, 1800, peak=0.55, seed=10), gain=0.8)
    st.add(modal(note("A5"), VIBES, dur=1.2), at=0.3, pan=0.15, gain=0.55)
    return st.s, 0.3


@sound("tide-pull", "Tide Pull", "Waves")
def _tide_pull():
    return swell(0.75, 200, 2200, peak=0.88, seed=11), 0.3


@sound("crest", "Crest", "Waves")
def _crest():
    st = Stereo()
    st.add(lowpass(swish(0.3, 400, 2400, seed=12), 2800), gain=0.7)
    rnd = random.Random(12)
    for k in range(5):
        st.add(bubble(rnd.uniform(1800, 2600), 0.04, rise=0.5, decay=0.012), at=0.26 + k * 0.03, pan=rnd.uniform(-0.8, 0.8), gain=0.3)
    return st.s, 0.25


@sound("gentle-lap", "Gentle Lap", "Waves")
def _gentle_lap():
    st = Stereo()
    st.add(swell(0.45, 200, 1200, peak=0.4, seed=13), pan=-0.3)
    st.add(swell(0.45, 220, 1300, peak=0.4, seed=14), at=0.32, pan=0.3, gain=0.8)
    return st.s, 0.22


# Underwater
@sound("submerge", "Submerge", "Underwater")
def _submerge():
    st = Stereo()
    st.add(lowpass(swish(0.35, 2400, 300, seed=15), 1500), gain=0.8)
    rnd = random.Random(15)
    for k in range(6):
        st.add(bubble(rnd.uniform(300, 600), 0.08, rise=0.5, decay=0.03), at=0.2 + k * 0.05, pan=rnd.uniform(-0.7, 0.7), gain=0.5)
    return (lowpass(st.l, 1400), lowpass(st.r, 1400)), 0.35, "deep"


@sound("deep-ping", "Deep Ping", "Underwater")
def _deep_ping():
    return lowpass(sonar(900, 1.2, 0.35), 1300), 0.4, "deep"


@sound("muffled-chime", "Muffled Chime", "Underwater")
def _muffled_chime():
    return lowpass(wobble(note("E5"), VIBES, 1.4, rate=4.5, depth=0.008, settle=0.6), 1200), 0.35, "deep"


@sound("pressure", "Pressure", "Underwater")
def _pressure():
    st = Stereo()
    st.add(shape(lowpass(noise(0.9, 16, pink=True), 300), 0.3, 0.2), gain=1.6)
    st.add(tone(note("A3"), 0.9, decay=0.35, attack=0.12), gain=0.35)
    st.add(lowpass(modal(note("E5"), VIBES, dur=1.0), 1200), at=0.25, gain=0.35)
    return st.s, 0.35, "deep"


@sound("underwater-pop", "Underwater Pop", "Underwater")
def _underwater_pop():
    return lowpass(bubble(420, 0.12, rise=0.5, decay=0.04), 1000), 0.3, "deep"


@sound("diver-bubbles", "Diver Bubbles", "Underwater")
def _diver_bubbles():
    rnd = random.Random(17)
    st = Stereo()
    for _ in range(9):
        st.add(bubble(rnd.uniform(180, 420), rnd.uniform(0.06, 0.12), rise=0.5, decay=0.03), at=rnd.uniform(0, 0.3),
               pan=rnd.uniform(-0.6, 0.6), gain=rnd.uniform(0.4, 0.7))
    return (lowpass(st.l, 1100), lowpass(st.r, 1100)), 0.3, "deep"


@sound("abyss", "Abyss", "Underwater")
def _abyss():
    return lowpass(fm_bell(note("A3"), 1.6, ratio=1.41, index=1.2, decay=0.7, idx_decay=0.3), 1500), 0.45, "deep"


# Sonar
@sound("sonar-ping", "Sonar Ping", "Sonar")
def _sonar_ping():
    return sonar(1250), 0.4, "deep"


@sound("sonar-double", "Sonar Double", "Sonar")
def _sonar_double():
    st = Stereo()
    st.add(sonar(1250, 0.8, 0.2), pan=-0.3)
    st.add(sonar(1250, 0.8, 0.2), at=0.16, pan=0.3, gain=0.6)
    return st.s, 0.35, "deep"


@sound("sonar-echo", "Sonar Echo", "Sonar")
def _sonar_echo():
    st = Stereo()
    for k in range(4):
        st.add(sonar(1180, 0.5, 0.1), at=k * 0.14, pan=(-0.6 if k % 2 else 0.6) * (k > 0), gain=0.85 * 0.5 ** k)
    return st.s, 0.3, "deep"


@sound("sonar-sweep", "Sonar Sweep", "Sonar")
def _sonar_sweep():
    return tone(800, 0.6, decay=0.2, attack=0.01, to=1500, curve=0.6), 0.35, "deep"


@sound("echo-locate", "Echo Locate", "Sonar")
def _echo_locate():
    st = Stereo()
    for k in range(4):
        st.add(tone(2400, 0.015, decay=0.004, attack=0.0008), at=k * 0.035, gain=0.4, pan=0.4)
    st.add(sonar(1350, 0.8, 0.22), at=0.16, pan=-0.2)
    return st.s, 0.35, "deep"


# Ripples
@sound("ripple-chime", "Ripple Chime", "Ripples")
def _ripple_chime():
    return chorus(lambda f: wobble(f, VIBES, 1.3, rate=6, depth=0.015, settle=0.4), note("A5")).s, 0.3


@sound("ripple-glass", "Ripple Glass", "Ripples")
def _ripple_glass():
    return chorus(lambda f: wobble(f, GLASS, 1.3, rate=7, depth=0.01, settle=0.3), note("E6")).s, 0.3


@sound("ripple-rise", "Ripple Rise", "Ripples")
def _ripple_rise():
    st = Stereo()
    for k, nm in enumerate(["E5", "A5", "C#6"]):
        st.add(wobble(note(nm), VIBES, 1.0, rate=6, depth=0.012, settle=0.3), at=k * 0.08, pan=-0.5 + 0.5 * k, gain=0.6)
    return st.s, 0.3


@sound("water-glass", "Water Glass", "Ripples")
def _water_glass():
    st = Stereo()
    st.add(wobble(note("D6"), GLASS, 1.4, rate=3.5, depth=0.02, settle=0.5))
    st.add(lowpass(swish(0.25, 300, 900, seed=19), 1200), at=0.05, gain=0.25)
    return st.s, 0.3


@sound("ripple-keys", "Ripple Keys", "Ripples")
def _ripple_keys():
    return chorus(lambda f: epiano(f, 1.1, index=0.9), note("A5"), detune=0.006).s, 0.3


@sound("liquid-pluck", "Liquid Pluck", "Ripples")
def _liquid_pluck():
    p = pluck(note("A4"), 0.9, damp=0.996, tone_hz=3000, seed=23)
    return bandpass(p, lambda t: 500 + 1800 * math.exp(-t / 0.15), q=1.4), 0.3


# Sea life
@sound("whale-call", "Whale Call", "Sea life")
def _whale_call():
    sig = glide([280, 420, 380, 300], 1.1, vibrato=0.006, partials=((1, 1.0), (2, 0.25), (3, 0.08)), attack=0.12, release=0.35)
    return lowpass(sig, 1400), 0.45, "deep"


@sound("dolphin-chirp", "Dolphin Chirp", "Sea life")
def _dolphin_chirp():
    st = Stereo()
    for k, (a, b) in enumerate(((1800, 2900), (2100, 3300), (1900, 3600))):
        st.add(lowpass(tone(a, 0.07, decay=0.05, attack=0.006, to=b, curve=0.7), 5000), at=k * 0.08, pan=0.5 - 0.5 * k, gain=0.5)
    return st.s, 0.3


@sound("shell-hum", "Shell Hum", "Sea life")
def _shell_hum():
    st = Stereo()
    st.add(shape(bandpass(noise(1.0, 29, pink=True), 420, q=9), 0.3, 0.25), gain=5.0, pan=-0.3)
    st.add(shape(bandpass(noise(1.0, 30, pink=True), 840, q=9), 0.3, 0.25), gain=3.0, pan=0.3)
    st.add(tone(420, 1.0, decay=0.4, attack=0.25), gain=0.15)
    return st.s, 0.3


@sound("siren-song", "Siren Song", "Sea life")
def _siren_song():
    return glide([note("E5"), note("A5"), note("G#5")], 0.9, vibrato=0.008, partials=((1, 1.0), (2, 0.12)),
                 attack=0.06, release=0.3), 0.4, "deep"


# Tide (Waver)
@sound("tide-rise-2", "Tide Rise", "Tide")
def _tide_rise_2():
    st = Stereo()
    st.add(swell(0.5, 250, 1800, peak=0.6, seed=31), gain=0.7)
    st.add(wobble(note("E5"), VIBES, 1.1, depth=0.006), at=0.25, pan=-0.35, gain=0.55)
    st.add(wobble(note("B5"), VIBES, 1.1, depth=0.006), at=0.33, pan=0.35, gain=0.5)
    return st.s, 0.3


@sound("moon-tide", "Moon Tide", "Tide")
def _moon_tide():
    st = Stereo()
    st.add(swell(0.6, 200, 1400, peak=0.55, seed=32), gain=0.6)
    st.add(modal(note("C#6"), GLASS, dur=1.4), at=0.3, pan=0.2, gain=0.5)
    st.add(modal(note("F#6"), GLASS, dur=1.4), at=0.38, pan=-0.2, gain=0.35)
    return st.s, 0.35, "deep"


@sound("low-tide", "Low Tide", "Tide")
def _low_tide():
    st = Stereo()
    st.add(swell(0.6, 150, 900, peak=0.5, seed=33), gain=0.8)
    st.add(wobble(note("A4"), VIBES, 1.2, depth=0.008), at=0.28, gain=0.6)
    return st.s, 0.35, "deep"


@sound("riptide", "Riptide", "Tide")
def _riptide():
    st = Stereo()
    st.add(lowpass(swish(0.18, 600, 2800, seed=34), 3000), gain=0.6, pan=-0.4)
    st.add(bubble(900, 0.06, rise=0.7, decay=0.02), at=0.15, pan=0.3, gain=0.5)
    st.add(sonar(1300, 0.7, 0.16), at=0.17, gain=0.55)
    return st.s, 0.3


ORDER = ["single-drop", "drop-pair", "cave-drip", "drip-plink", "rain-tap", "drop-scale", "leaf-drip", "deep-drop",
         "bubble-rise", "bubble-burst", "little-bubble", "big-bubble", "bubble-chime", "fizz", "bubble-chord", "bubble-trail",
         "small-wave", "wave-swell", "shore-wash", "surf-hit", "wave-ding", "tide-pull", "crest", "gentle-lap",
         "submerge", "deep-ping", "muffled-chime", "pressure", "underwater-pop", "diver-bubbles", "abyss",
         "sonar-ping", "sonar-double", "sonar-echo", "sonar-sweep", "echo-locate",
         "ripple-chime", "ripple-glass", "ripple-rise", "water-glass", "ripple-keys", "liquid-pluck",
         "whale-call", "dolphin-chirp", "shell-hum", "siren-song",
         "tide-rise-2", "moon-tide", "low-tide", "riptide"]
SOUNDS = [(f"ocean-{sid}", O[sid][0], O[sid][1], O[sid][2]) for sid in ORDER]
