"""Audio tracks: where sound comes from, and how it's fed into FFmpeg in sync with the video.

Each AudioSource captures continuously and hands chunks to any number of TrackSinks.
A TrackSink streams one source into one FFmpeg process over a local socket, filling
silence-gaps so the sound stays lined up with the video's wall clock.
"""

import array
import logging
import queue
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import win32
from .util import IS_WIN, no_window

log = logging.getLogger("audio")

try:
    import pyaudiowpatch as pyaudio
except ImportError:
    pyaudio = None

DISCORD_EXES = ["Discord.exe", "DiscordPTB.exe", "DiscordCanary.exe"]
FFMPEG = None   # set by the app once FFmpeg is found: mics only Windows' DirectShow list has are recorded through it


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
        self.fallback = False
        if self.device_name:
            mics = [d for d in (pa.get_device_info_by_index(i) for i in range(pa.get_device_count()))
                    if d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")]
            for d in mics:
                if d["name"] == self.device_name:
                    return d
            # Windows renumbers a mic that's plugged into another port ("Microphone (2- USB Mic)" -> "(3- USB Mic)")
            for d in mics:
                if mic_key(d["name"]) == mic_key(self.device_name):
                    return d
            self.fallback = True   # the chosen mic isn't here: record the default, and say so (never silently)
            self.detail = f"{self.device_name} isn't connected, so Waver is recording the Windows default mic"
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
        self.state = "ok"
        if not getattr(self, "fallback", False):
            self.detail = ""
        try:
            while not self._stop.wait(0.5):
                if not stream.is_active():
                    raise OSError("Audio device stopped (unplugged?)")
        finally:
            stream.stop_stream()
            stream.close()


def mic_key(name):
    """A mic's name without the port number Windows puts in it: "Microphone (2- USB Mic)" -> "microphone (usb mic)"."""
    import re
    return re.sub(r"\(\d+-\s*", "(", name or "").strip().lower()


class MicTest:
    """Discord-style "Let's check": record a few seconds from one mic (live level while you talk), then play it back.
    Uses the same capture as recording (DeviceSource on Windows, the preview tone elsewhere), so what you hear is what
    Waver records."""
    LONGEST = 10.0

    def __init__(self, device_name, out_path):
        if IS_WIN:
            self.src = mic_source("mictest", "Mic test", device_name)
        else:
            from .demo import ToneSource
            self.src = ToneSource("mictest", "Mic test (preview tone)", 880)
        self.out, self.device_name = Path(out_path), device_name
        self.q = self.src.subscribe()
        self.data, self.peak, self.started = bytearray(), 0.0, time.time()
        self.t0 = time.perf_counter()
        self.src.start()

    def _put(self, at, chunk):
        """Place audio where it was heard: a source that sends nothing during silence (or skips) leaves a gap that is
        filled with silence, as the recording's tracks do, so the playback runs at the real speed."""
        frame = self.src.channels * 2
        limit = int(self.LONGEST * self.src.rate) * frame
        start = max(0, int((at - self.t0) * self.src.rate) * frame - len(chunk))
        start -= start % frame
        if start > len(self.data) + self.src.rate // 20 * frame:   # more than 50 ms of gap
            self.data += bytes(min(start, limit) - len(self.data))
        if len(self.data) < limit:
            self.data += chunk[: limit - len(self.data)]

    def _drain(self):
        while True:
            try:
                item = self.q.get_nowait()
            except queue.Empty:
                return
            at, chunk = item if isinstance(item, tuple) else (time.perf_counter(), item)
            self._put(at, chunk)

    def level(self):
        self._drain()
        v = self.src.meter()
        self.peak = max(self.peak, v)
        return {"level": round(v, 4), "seconds": round(len(self.data) / (self.src.rate * self.src.channels * 2), 1),
                "state": self.src.state, "detail": self.src.detail, "full": time.time() - self.started >= self.LONGEST}

    def stop(self):
        time.sleep(0.15)
        self._drain()
        self._put(time.perf_counter(), b"")   # silence up to the moment Stop was pressed
        self.src.stop()
        self.src.unsubscribe(self.q)
        import wave
        self.out.parent.mkdir(parents=True, exist_ok=True)
        seconds = len(self.data) / (self.src.rate * self.src.channels * 2)
        if self.data:
            with wave.open(str(self.out), "wb") as w:
                w.setnchannels(self.src.channels); w.setsampwidth(2); w.setframerate(self.src.rate)
                w.writeframes(bytes(self.data))
        dev = getattr(self.src, "device", None)
        return {"ok": bool(self.data), "seconds": round(seconds, 1), "peak": round(self.peak, 4),
                "device": dev["name"] if isinstance(dev, dict) else self.src.name,
                "fallback": bool(getattr(self.src, "fallback", False)), "state": self.src.state, "detail": self.src.detail}


def wasapi_microphones():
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


def parse_dshow_list(text):
    """FFmpeg's `-list_devices true -f dshow` output -> {mic name: alternative (unique) name}."""
    mics, last = {}, None
    for line in text.splitlines():
        m = re.search(r'"([^"]+)" \(audio\)', line)
        if m:
            last = m.group(1)
            mics.setdefault(last, last)
            continue
        m = re.search(r'Alternative name "([^"]+)"', line)
        if m and last:
            mics[last] = m.group(1)
            last = None
        elif '"' in line:
            last = None
    return mics


def dshow_microphones():
    """Every mic Windows' DirectShow list has (what many apps list), via FFmpeg. {} if it can't be read."""
    if not (IS_WIN and FFMPEG):
        return {}
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                           capture_output=True, timeout=10, **no_window())
        return parse_dshow_list(r.stderr.decode("utf-8", errors="replace"))
    except Exception as e:
        log.info("couldn't list DirectShow mics: %s", e)
        return {}


def list_microphones():
    """Every mic: Windows audio (WASAPI) first, then any only DirectShow lists (some USB, Bluetooth and virtual mics)."""
    names = wasapi_microphones()
    keys = {mic_key(n) for n in names}
    extra = [n for n in dshow_microphones() if mic_key(n) not in keys and not any(k.startswith(mic_key(n)) for k in keys)]
    log.info("microphones: wasapi %s, directshow only %s", names, extra)
    return names + extra


class DshowSource(AudioSource):
    """A mic recorded through FFmpeg's DirectShow input (for a mic Windows audio (WASAPI) didn't list)."""

    def __init__(self, track_id, name, device_name, alt):
        super().__init__(track_id, name)
        self.device_name, self.alt = device_name, alt
        self.device = {"name": device_name}

    def run(self):
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "dshow", "-audio_buffer_size", "20",
               "-i", f"audio={self.alt}", "-f", "s16le", "-ac", "2", "-ar", "48000", "pipe:1"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **no_window())
        try:
            self.state, self.detail = "ok", ""
            while not self._stop.is_set():
                data = p.stdout.read(3840)   # 20 ms
                if not data:
                    err = p.stderr.read().decode(errors="replace").strip().splitlines()
                    raise OSError(err[-1] if err else "The mic stopped (unplugged?)")
                self.publish(data)
        finally:
            p.kill()


def mic_source(track_id, name, device_name):
    """The chosen mic: through Windows audio when it's there, else through DirectShow if that lists it."""
    src = DeviceSource(track_id, name, device_name)
    if device_name and getattr(src, "fallback", False):
        mics = dshow_microphones()
        hit = next((n for n in mics if n == device_name or mic_key(n) == mic_key(device_name)), None)
        if hit:
            try:
                src._pa.terminate()
            except Exception:
                pass
            log.info("recording mic %s through DirectShow", hit)
            return DshowSource(track_id, name, hit, mics[hit])
    return src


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
        tracks.append(mic_source("mic", "Mic", settings["mic_device"]))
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
