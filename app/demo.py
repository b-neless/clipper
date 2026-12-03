"""Stand-ins used only when running on Mac/Linux (for development/preview of the app):
test-tone audio tracks instead of real Windows capture."""

import math
import struct
import time

from .audio import AudioSource


class ToneSource(AudioSource):
    def __init__(self, track_id, name, freq, gap=None):
        super().__init__(track_id, name)
        self.freq, self.gap = freq, gap

    def run(self):
        self.state = "ok"
        n, chunk = 0, 960
        start = time.perf_counter()
        while not self._stop.is_set():
            target = start + (n + chunk) / self.rate
            time.sleep(max(0.0, target - time.perf_counter()))
            t = n / self.rate
            # short beeps every second so waveforms look like real sound
            on = (t % 1.0) < 0.35 and not (self.gap and self.gap[0] <= t % 20 < self.gap[1])
            if on:
                frames = b"".join(struct.pack("<hh", s, s) for s in (
                    int(9000 * math.sin(2 * math.pi * self.freq * (n + i) / self.rate)) for i in range(chunk)))
                self.publish(frames)
            n += chunk


def demo_sources(settings):
    out = []
    if settings["audio_game"]:
        out.append(ToneSource("game", "Game & PC", 440))
    if settings["audio_discord"]:
        out.append(ToneSource("discord", "Discord", 660, gap=(5, 12)))
    if settings["audio_mic"]:
        out.append(ToneSource("mic", "Mic", 880, gap=(0, 8)))
    return out
