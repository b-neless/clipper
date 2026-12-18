"""Audio tracks: where sound comes from, and how it's fed into FFmpeg in sync with the video.

Each AudioSource captures continuously and hands chunks to any number of TrackSinks.
A TrackSink streams one source into one FFmpeg process over a local socket, filling
silence-gaps so the sound stays lined up with the video's wall clock.
"""

import array
import logging
import queue
import socket
import threading
import time

from . import win32
from .util import IS_WIN

log = logging.getLogger("audio")

try:
    import pyaudiowpatch as pyaudio
except ImportError:
    pyaudio = None

DISCORD_EXES = ["Discord.exe", "DiscordPTB.exe", "DiscordCanary.exe"]


def process_loopback_supported():
    return IS_WIN and win32.windows_build() >= 19041


class AudioSource:
    rate = 48000
    channels = 2

    def __init__(self, track_id, name):
        self.id, self.name = track_id, name
        self.state, self.detail = "starting", ""
        self.level = 0.0
        self._meter = 0.0  # loudest sample since the meters last looked
        self._subs = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    # -- fan-out
    def subscribe(self):
        q = queue.Queue(maxsize=3000)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, data):
        if not data:
            return
        now = time.perf_counter()
        samples = array.array("h", data[: len(data) // 2 * 2])
        if samples:
            peak = max(max(samples), -min(samples)) / 32768
            self.level = max(peak, self.level * 0.85)
            self._meter = max(self._meter, peak)
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait((now, data))
            except queue.Full:
                pass

    # -- lifecycle
    def start(self):
        self._thread = threading.Thread(target=self._safe_run, daemon=True, name=f"audio-{self.id}")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _safe_run(self):
        while not self._stop.is_set():
            try:
                self.run()
            except Exception as e:
                log.exception("audio track %s failed", self.id)
                self.state, self.detail = "error", str(e)
                self._stop.wait(5)
            else:
                return

    def run(self):
        raise NotImplementedError

    def meter(self):
        """Peak since the last call (0..1 of full scale), for live meters."""
        v, self._meter = self._meter, 0.0
        return v if self.state == "ok" else 0.0

    def info(self):
        self.level *= 0.9 if self.state == "ok" else 0
        return {"id": self.id, "name": self.name, "state": self.state, "detail": self.detail,
                "level": round(self.level, 3)}


class ProcessLoopbackSource(AudioSource):
    """One app's sound (include) or everything except one app (exclude)."""

    def __init__(self, track_id, name, exes, include=True):
        super().__init__(track_id, name)
        self.exes, self.include = exes, include

    def _target(self):
        pid = win32.root_pid(self.exes)
        if pid is None and not self.include:
            import os
            pid = os.getpid()  # "everything except me" = all desktop sound
        return pid

    def run(self):
        from . import wasapi
        while not self._stop.is_set():
            pid = self._target()
            if pid is None:
                self.state, self.detail = "waiting", f"{self.name} isn't running"
                self._stop.wait(3)
                continue
            cap = wasapi.ProcessLoopback(pid, wasapi.INCLUDE if self.include else wasapi.EXCLUDE)
            self.state, self.detail = "ok", ""
            next_check = time.monotonic() + 3
            try:
                while not self._stop.is_set():
                    self.publish(cap.read(100))
                    if time.monotonic() > next_check:
                        next_check = time.monotonic() + 3
                        if self._target() != pid:
                            break  # app restarted/started - re-target
            finally:
                cap.close()


class DeviceSource(AudioSource):
    """A microphone, or the speakers' loopback (fallback when per-app capture isn't available)."""

    def __init__(self, track_id, name, device_name="", loopback=False):
        super().__init__(track_id, name)
        self.device_name, self.loopback = device_name, loopback
        self.device = None
        if pyaudio is None:
            self.state, self.detail = "error", "pyaudiowpatch isn't installed"
            return
        self._pa = pyaudio.PyAudio()
        self.device = self._find_device()
        if self.device:
            self.rate = int(self.device["defaultSampleRate"])
            # Use the device's own channel count (Windows shared mode wants it); FFmpeg downmixes.
            self.channels = max(1, int(self.device["maxInputChannels"]))

    def _find_device(self):
        pa = self._pa
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        if self.loopback:
            speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if speakers.get("isLoopbackDevice"):
                return speakers
            for lb in pa.get_loopback_device_info_generator():
                if speakers["name"] in lb["name"]:
                    return lb
            return None
        if self.device_name:
            for i in range(pa.get_device_count()):
                d = pa.get_device_info_by_index(i)
                if (d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0
                        and not d.get("isLoopbackDevice") and d["name"] == self.device_name):
                    return d
        if wasapi["defaultInputDevice"] < 0:
            return None
        return pa.get_device_info_by_index(wasapi["defaultInputDevice"])

    def run(self):
        if self.device is None:
            if self.state != "error":
                self.state, self.detail = "error", "No device found"
            return

        def on_audio(data, frames, time_info, status):
            self.publish(data)
            return (None, pyaudio.paContinue)

        stream = self._pa.open(format=pyaudio.paInt16, channels=self.channels, rate=self.rate, input=True,
                               input_device_index=self.device["index"], frames_per_buffer=1024,
                               stream_callback=on_audio)
        self.state, self.detail = "ok", ""
        try:
            while not self._stop.wait(0.5):
                if not stream.is_active():
                    raise OSError("Audio device stopped (unplugged?)")
        finally:
            stream.stop_stream()
            stream.close()


def list_microphones():
    if pyaudio is None:
        return []
    pa = pyaudio.PyAudio()
    try:
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        out = []
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                out.append(d["name"])
        return out
    finally:
        pa.terminate()


def build_sources(settings):
    """The audio tracks to record, from the user's settings."""
    tracks = []
    per_app = process_loopback_supported()
    if settings["audio_game"]:
        if per_app:
            tracks.append(ProcessLoopbackSource("game", "Game & PC", DISCORD_EXES, include=False))
        else:
            tracks.append(DeviceSource("game", "Game & PC", loopback=True))
    if settings["audio_discord"] and per_app:
        tracks.append(ProcessLoopbackSource("discord", "Discord", DISCORD_EXES, include=True))
    if settings["audio_mic"]:
        tracks.append(DeviceSource("mic", "Mic", settings["mic_device"]))
    if per_app:
        for app in settings["audio_apps"]:
            tracks.append(ProcessLoopbackSource(f"app:{app['exe']}", app["name"], [app["exe"]], include=True))
    return tracks


class TrackSink:
    """Streams one AudioSource into one FFmpeg input (FFmpeg connects to our socket)."""

    def __init__(self, source, p0):
        self.source, self.p0 = source, p0
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.server.settimeout(0.5)
        self.port = self.server.getsockname()[1]
        self.q = source.subscribe()
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True, name=f"sink-{source.id}").start()

    def ffmpeg_input(self):
        return ["-thread_queue_size", "4096", "-f", "s16le", "-ar", str(self.source.rate),
                "-ac", str(self.source.channels), "-i", f"tcp://127.0.0.1:{self.port}"]

    def _run(self):
        conn = None
        while conn is None and not self._stop.is_set():
            try:
                conn, _ = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
        if conn is None:
            return
        rate, bpf = self.source.rate, 2 * self.source.channels
        written = 0
        try:
            while not self._stop.is_set():
                try:
                    captured_at, data = self.q.get(timeout=0.1)
                except queue.Empty:
                    # Nothing is playing (Windows sends nothing): pad with silence to keep pace.
                    captured_at, data = time.perf_counter() - 0.1, b""
                frames = len(data) // bpf
                missing = int((captured_at - self.p0) * rate) - frames - written
                if missing > rate // 20:                 # > 50 ms behind
                    # Pad in 1-second pieces: after a PC sleep the gap can be an hour (~700 MB per track in one go)
                    second = bytes(rate * bpf)
                    while missing > rate and not self._stop.is_set():
                        conn.sendall(second)
                        written += rate
                        missing -= rate
                    data = bytes(missing * bpf) + data
                elif missing < -rate // 10 and data:     # > 100 ms ahead (clock drift)
                    continue
                if data:
                    conn.sendall(data)
                    written += len(data) // bpf
        except OSError:
            pass  # FFmpeg went away
        finally:
            conn.close()

    def close(self):
        self._stop.set()
        self.source.unsubscribe(self.q)
        try:
            self.server.close()
        except OSError:
            pass
