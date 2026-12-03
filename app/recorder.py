"""The replay buffer: records every chosen screen/window non-stop and saves the last N seconds.

One FFmpeg process per video source (so a closed game window can't stop screen recording).
Each process gets every audio track as a separate input, timed against the same wall clock,
and writes 1-second .ts pieces in a rolling buffer. Saving glues the newest pieces into an MP4
with one audio track per source (Game & PC, Discord, Mic, ...).
"""

import logging
import math
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import audio, ffmpeg_tools, win32
from .settings import QUALITY_MBPS
from .util import IS_WIN, no_window, run, safe_name, unique_path

log = logging.getLogger("recorder")

SEGMENT_SECONDS = 1
BROWSERS = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "opera.exe": "Opera",
            "opera_gx.exe": "Opera GX", "brave.exe": "Brave"}
KNOWN_GAMES = {"robloxplayerbeta.exe": "Roblox", "robloxstudiobeta.exe": "Roblox Studio",
               "javaw.exe": "Minecraft", "minecraft.windows.exe": "Minecraft",
               "fortniteclient-win64-shipping.exe": "Fortnite", "valorant-win64-shipping.exe": "Valorant",
               "cs2.exe": "Counter-Strike 2", "r5apex.exe": "Apex Legends", "r5apex_dx12.exe": "Apex Legends",
               "rocketleague.exe": "Rocket League", "overwatch.exe": "Overwatch", "gta5.exe": "GTA V",
               "gta5_enhanced.exe": "GTA V", "league of legends.exe": "League of Legends"}


def app_label(title, exe):
    """A nice folder/clip name for whatever was on screen."""
    e = (exe or "").lower()
    if e in KNOWN_GAMES:
        return KNOWN_GAMES[e]
    if e in BROWSERS:
        return BROWSERS[e]
    if e == "explorer.exe" or not title:
        return "Desktop"
    if title.lower().startswith("lunar client"):
        return "Minecraft"
    return safe_name(title, "Desktop", 40)


class VideoSpec:
    def __init__(self, kind, label, index=None, exe=None, title=None):
        self.kind, self.label, self.index, self.exe, self.title = kind, label, index, exe, title
        self.id = f"screen-{index}" if kind == "screen" else f"window-{safe_name(exe, 'app')}"


class SourceRunner:
    """Keeps one FFmpeg recording one screen/window alive, restarting it if it stops."""

    def __init__(self, rec, spec):
        self.rec, self.spec = rec, spec
        self.dir = rec.buffer_dir / spec.id
        self.state, self.detail = "starting", ""
        self.started_at = None
        self.proc = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name=f"rec-{spec.id}")

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        p = self.proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()

    def join(self, timeout=6):
        self._thread.join(timeout)

    @property
    def seg_list(self):
        return self.dir / "segments.csv"

    def _source(self):
        """(lavfi source, frames-are-on-GPU, scale height for CPU) or None if not available now."""
        s, fps = self.rec.settings, self.rec.settings["fps"]
        res = s["resolution"]
        target_h = None if res == "native" else int(res)
        if not IS_WIN:  # preview mode on Mac/Linux: test pictures instead of real capture
            pattern = "testsrc2" if self.spec.kind == "screen" else "smptehdbars"
            return f"{pattern}=size=1280x720:rate={fps},realtime", False, target_h
        if self.spec.kind == "screen":
            return ffmpeg_tools.screen_source(self.spec.index, fps), True, target_h
        win = win32.find_window(self.spec.exe, self.spec.title)
        if not win or win["minimized"] or win["width"] < 16:
            return None
        w, h = ffmpeg_tools.scaled_size(win["width"], win["height"], target_h)
        return ffmpeg_tools.window_source(win["hwnd"], fps, w, h), True, None

    def _command(self, source, hw, cpu_scale_h, sinks, t0):
        s, ff = self.rec.settings, self.rec.ff
        fps = s["fps"]
        enc, mode = ff.pick_encoder(s["encoder"])
        mbps = max(2, round(QUALITY_MBPS[s["quality"]] * (fps / 60) ** 0.6))
        filters = []
        if hw and (mode != "direct" or cpu_scale_h):
            filters.append("hwdownload,format=bgra")
        if cpu_scale_h:
            filters.append(f"scale=-2:'min({cpu_scale_h},ih)':flags=bilinear")
        if filters or not hw:
            filters.append("format=nv12")
        cmd = [ff.path, "-hide_banner", "-loglevel", "warning", "-nostdin", "-copyts",
               # video and audio both measured from the same moment t0, so they line up
               "-use_wallclock_as_timestamps", "1", "-itsoffset", f"{-t0:.6f}", "-f", "lavfi", "-i", source]
        for sink in sinks:
            cmd += sink.ffmpeg_input()
        cmd += ["-map", "0:v"]
        for i in range(len(sinks)):
            cmd += ["-map", f"{i + 1}:a"]
        if filters:
            cmd += ["-vf", ",".join(filters)]
        cmd += ffmpeg_tools.ENCODERS[enc]["codec"]
        cmd += ["-b:v", f"{mbps}M", "-maxrate", f"{mbps * 3 // 2}M", "-bufsize", f"{mbps * 2}M",
                "-fps_mode", "cfr", "-r", str(fps),
                "-g", str(fps * SEGMENT_SECONDS),
                "-force_key_frames", f"expr:gte(t,n_forced*{SEGMENT_SECONDS})"]
        if sinks:
            cmd += ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000"]
        wrap = math.ceil(s["clip_seconds"] / SEGMENT_SECONDS) + 12
        cmd += ["-f", "segment", "-segment_time", str(SEGMENT_SECONDS), "-segment_format", "mpegts",
                "-segment_wrap", str(wrap), "-segment_list", str(self.seg_list),
                "-segment_list_type", "csv", str(self.dir / "seg%03d.ts")]
        return cmd

    def _loop(self):
        backoff = 2
        while not self._stop.is_set():
            try:
                found = self._source()
            except Exception as e:
                log.exception("source %s", self.spec.id)
                found = None
                self.detail = str(e)
            if not found:
                self.state = "waiting"
                self.detail = f"Waiting for {self.spec.label} to be open"
                self._stop.wait(3)
                continue
            source, hw, scale_h = found
            shutil.rmtree(self.dir, ignore_errors=True)
            self.dir.mkdir(parents=True, exist_ok=True)
            t0, p0 = time.time(), time.perf_counter()
            sinks = [audio.TrackSink(a, p0) for a in self.rec.audio_sources]
            cmd = self._command(source, hw, scale_h, sinks, t0)
            log.info("starting %s: %s", self.spec.id, " ".join(cmd))
            logf = open(self.dir / "ffmpeg.log", "wb")
            try:
                self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=logf, **no_window())
                self.started_at = time.time()
                self.state, self.detail = "recording", ""
                while self.proc.poll() is None and not self._stop.wait(0.5):
                    if time.time() - self.started_at > 20:
                        backoff = 2
            finally:
                for sink in sinks:
                    sink.close()
                logf.close()
            if self._stop.is_set():
                break
            self.started_at = None
            tail = (self.dir / "ffmpeg.log").read_text(errors="ignore").strip().splitlines()[-3:]
            log.warning("%s stopped (%s): %s", self.spec.id, self.proc.returncode, " | ".join(tail))
            self.state = "error"
            self.detail = tail[-1] if tail else "FFmpeg stopped"
            if self.spec.kind == "window":
                self.detail = f"{self.spec.label} closed - waiting for it"
            self._stop.wait(backoff)
            backoff = min(backoff * 2, 30)

    def buffered_seconds(self):
        if self.state != "recording" or not self.started_at:
            return 0
        return min(time.time() - self.started_at, self.rec.settings["clip_seconds"])

    def _read_list(self):
        try:
            with open(self.seg_list, "rb") as f:
                size = f.seek(0, 2)
                f.seek(max(0, size - 32768))
                lines = f.read().decode("utf-8", "ignore").splitlines()
        except FileNotFoundError:
            return 0, []
        if size > 32768:
            lines = lines[1:]
        return size, [ln.split(",")[0] for ln in lines if ln.count(",") == 2 and ln.endswith(tuple("0123456789"))]

    def snapshot(self, seconds, out_ts):
        """Copy the newest `seconds` of recording into one .ts file. False if nothing to save."""
        if self.state != "recording":
            return False
        size, names = self._read_list()
        deadline = time.time() + SEGMENT_SECONDS * 2.5 + 1
        while time.time() < deadline:  # include the piece being recorded right now
            time.sleep(0.05)
            new_size, new_names = self._read_list()
            if new_size > size:
                names = new_names
                break
        names = names[-math.ceil(seconds / SEGMENT_SECONDS):]
        if not names:
            return False
        with open(out_ts, "wb") as dst:
            for name in names:
                try:
                    with open(self.dir / name, "rb") as src:
                        shutil.copyfileobj(src, dst)
                except FileNotFoundError:
                    pass
        return out_ts.stat().st_size > 0


class Recorder:
    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.ff = app.ff
        self.buffer_dir = Path(tempfile.gettempdir()) / "clipper_buffer"
        self.runners = []
        self.audio_sources = []
        self._lock = threading.Lock()
        self._saving = threading.Lock()
        self._again = False

    @property
    def running(self):
        return bool(self.runners)

    def video_specs(self):
        specs = []
        for i in self.settings["screens"]:
            specs.append(VideoSpec("screen", f"Screen {i + 1}", index=i))
        for w in self.settings["windows"]:
            specs.append(VideoSpec("window", app_label(w["title"], w["exe"]), exe=w["exe"], title=w["title"]))
        return specs

    def start(self):
        with self._lock:
            if self.runners or not self.ff.ok:
                return
            if IS_WIN:
                self.audio_sources = audio.build_sources(self.settings)
            else:
                from .demo import demo_sources
                self.audio_sources = demo_sources(self.settings)
            for a in self.audio_sources:
                a.start()
            self.runners = [SourceRunner(self, spec) for spec in self.video_specs()]
            for r in self.runners:
                r.start()
            log.info("recording %d sources, %d audio tracks", len(self.runners), len(self.audio_sources))
        self.app.emit("status", self.status())

    def stop(self):
        with self._lock:
            runners, self.runners = self.runners, []
            sources, self.audio_sources = self.audio_sources, []
            for r in runners:
                r.stop()
            for r in runners:
                r.join()
            for a in sources:
                a.stop()
        shutil.rmtree(self.buffer_dir, ignore_errors=True)
        self.app.emit("status", self.status())

    def restart(self):
        was_running = self.running
        self.stop()
        if was_running:
            self.start()

    def status(self):
        return {
            "recording": self.running,
            "saving": self._saving.locked(),
            "clip_seconds": self.settings["clip_seconds"],
            "sources": [{"id": r.spec.id, "kind": r.spec.kind, "label": r.spec.label, "state": r.state,
                         "detail": r.detail, "buffered": round(r.buffered_seconds(), 1)} for r in self.runners],
            "tracks": [a.info() for a in self.audio_sources],
        }

    def save_clip(self):
        """Save the last N seconds of every source. Returns the new library entries."""
        if not self.running:
            return []
        if not self._saving.acquire(blocking=False):
            self._again = True  # pressed again while saving: save another clip right after
            return []
        try:
            return self._save()
        finally:
            self._saving.release()
            if self._again:
                self._again = False
                threading.Thread(target=self.save_clip, daemon=True).start()

    def _save(self):
        title, exe = win32.foreground_app() if IS_WIN else ("Demo Game", "demo.exe")
        game = app_label(title, exe)
        seconds = self.settings["clip_seconds"]
        group = uuid.uuid4().hex[:10] if len(self.runners) > 1 else None
        stamp = datetime.now()
        self.app.emit("saving", {"game": game})

        snaps = {}

        def take(runner):
            ts = self.buffer_dir / f"snap-{runner.spec.id}-{uuid.uuid4().hex[:6]}.ts"
            if runner.snapshot(seconds, ts):
                snaps[runner] = ts

        threads = [threading.Thread(target=take, args=(r,)) for r in list(self.runners)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)

        tracks = [a.name for a in self.audio_sources]
        entries = []
        for runner, ts in snaps.items():
            folder = Path(self.settings["clips_dir"]) / safe_name(game, "Clips")
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{safe_name(game)} {stamp:%Y-%m-%d %H-%M-%S}"
            if len(self.runners) > 1:
                name += f" - {safe_name(runner.spec.label)}"
            out = unique_path(folder / f"{name}.mp4")
            # Look through the whole buffer for stream details (a quiet track can start late).
            base = [self.ff.path, "-hide_banner", "-loglevel", "error", "-y",
                    "-analyzeduration", "60M", "-probesize", "400M", "-i", str(ts)]
            tail = ["-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart",
                    "-metadata", f"title={game}"]
            for i, t in enumerate(tracks):
                tail += [f"-metadata:s:a:{i}", f"title={t}", f"-metadata:s:a:{i}", f"handler_name={t}"]
            r = run(base + ["-map", "0"] + tail + [str(out)], timeout=90)
            if r.returncode != 0:
                # Never lose the clip: fall back to re-encoding the sound if copying it failed.
                log.warning("remux failed (%s); re-encoding audio", r.stderr.decode(errors="ignore").strip())
                r = run(base + ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                                "-ar", "48000"] + tail[2:] + [str(out)], timeout=180)
            ts.unlink(missing_ok=True)
            if r.returncode != 0:
                log.error("saving clip failed: %s", r.stderr.decode(errors="ignore"))
                out.unlink(missing_ok=True)
                continue
            entries.append(self.app.library.add(out, title=f"{game} {stamp:%H:%M}", game=game,
                                                source=runner.spec.label, tracks=tracks, group=group))
        if entries and self.settings["clip_sound"]:
            win32.beep()
        log.info("saved %d clip(s) for %s", len(entries), game)
        self.app.emit("clip_saved", {"entries": entries, "game": game})
        return entries
