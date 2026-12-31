"""The capture engine: the rolling capture buffer, recordings, bookmarks and screenshots.

Capture runs whenever a screen or window target is available; there is no user-facing "replay buffer" to
enable. A clip simply copies the newest N seconds out of the rolling buffer.

One FFmpeg process per video source (so a closed game window can't stop screen recording).
Each process gets every audio track as a separate input, timed against the same wall clock,
and writes 1-second .ts pieces into a rolling buffer.

* Clips glue the newest pieces into an MP4 (one audio track per source).
* Recordings append every new piece to an open .ts file (crash-safe: a .ts that was cut off
  is still playable, and is recovered on the next start), then become an MP4 when stopped.
* Nothing is announced as saved until the output file has been probed and verified.
"""

import collections
import json
import logging
import math
import re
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


class VideoSpec:
    def __init__(self, kind, label, index=None, exe=None, title=None):
        self.kind, self.label, self.index, self.exe, self.title = kind, label, index, exe, title
        self.id = f"screen-{index}" if kind == "screen" else f"window-{safe_name(exe, 'app')}"


ENCODER_FAILURE = re.compile(r"OpenEncodeSession|nvenc|NVENC|Cannot load nvcuda|No capable devices found|"
                             r"amf|AMF|qsv|QSV|MFX|Error while opening encoder|Could not open encoder|InitializeEncoder", re.S)


# CPU (x264/x265) presets from best-looking to lightest. Waver steps down one at a time when the processor
# can't keep up early in a session, instead of quietly saving clips that come out short.
CPU_PRESETS = ["veryfast", "superfast", "ultrafast"]
CPU_ENCODERS = {"libx264", "libx265"}

NO_GPU_CAPTURE = re.compile(r"D3D11VA device|DXGI.*fail|fail.*DXGI|DuplicateOutput|Failed to create.*D3D11", re.I)


def explain_ffmpeg_error(text, encoder=""):
    """Turn FFmpeg's log into one sentence a player can act on."""
    t = text or ""
    if NO_GPU_CAPTURE.search(t):
        return ("Windows wouldn't let Waver use the graphics card to capture the screen. Update your graphics driver. "
                "Screen capture doesn't work over Remote Desktop or in most virtual machines.")
    if "E_ACCESSDENIED" in t or "Access is denied" in t or "0x80070005" in t:
        return "Windows blocked capture for a moment (lock screen, a UAC prompt or protected content). Waver keeps retrying."
    if ENCODER_FAILURE.search(t):
        names = {"nvenc": "NVIDIA", "amf": "AMD", "qsv": "Intel"}
        return f"The {names.get(encoder, '')} video encoder wouldn't start. Update your graphics driver; Waver uses another encoder meanwhile."
    if "No space left" in t:
        return "The drive with Waver's temporary files is full. Free some space."
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    useful = [l for l in lines if re.search(r"fail|could not|cannot|invalid|not found|denied", l, re.I)
              and "Error opening input files" not in l and "Unknown error occurred" not in l]
    line = (useful or lines or ["FFmpeg stopped"])[0]
    return re.sub(r"^\[[^\]]*\]\s*", "", line)[:200]


class SourceRunner:
    """Keeps one FFmpeg recording one screen/window alive, restarting it if it stops."""

    def __init__(self, rec, spec):
        self.rec, self.spec = rec, spec
        # Every FFmpeg run of this source writes into its own folder (root/g00001, g00002, ...). A restart (a
        # glitch, a game switching to full screen, a settings change) starts a new folder instead of wiping the
        # buffer, and a clip can reach back into earlier runs that have the same picture and audio format.
        self.root = rec.buffer_dir / spec.id
        self.generation = max((g for g, _ in self._generations()), default=0)
        self.dir = self.root / f"g{self.generation:05d}"
        self.signature = None
        self.prior = 0.0  # seconds of usable footage from earlier runs still on disk
        self.state, self.detail = "starting", ""
        self.started_at = None
        self.proc = None
        self.health = {}
        self.encoder = ""
        self.gpu_failures = 0
        self.cpu_step = None
        self.slow_reports = 0
        self.behind, self._behind_since, self._behind_restart_at = 0.0, None, 0.0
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
            rect = self.rec.compat_rect(self.spec.index)
            if rect:  # Desktop Duplication can't reach the GPU on this PC: GDI capture instead
                return ffmpeg_tools.gdi_source(rect, fps), False, target_h
            return ffmpeg_tools.screen_source(self.spec.index, fps), True, target_h
        win = win32.find_window(self.spec.exe, self.spec.title)
        if not win or win["minimized"] or win["width"] < 16:
            return None
        w, h = ffmpeg_tools.scaled_size(win["width"], win["height"], target_h)
        return ffmpeg_tools.window_source(win["hwnd"], fps, w, h), True, None

    def _command(self, source, hw, cpu_scale_h, sinks, t0):
        s, ff = self.rec.settings, self.rec.ff
        fps, codec = s["fps"], s["codec"]
        enc, mode = ff.pick_encoder(s["encoder"], codec, avoid=self.rec.failed_encoders)
        self.encoder = enc
        mbps = s["bitrate"] or max(2, round(QUALITY_MBPS[s["quality"]] * (fps / 60) ** 0.6))
        if codec != "h264" and not s["bitrate"]:
            mbps = max(2, round(mbps * 0.7))  # HEVC/AV1 look the same at lower bitrates
        filters, resize = [], None
        size = self.rec.screen_size(self.spec.index) if hw and self.spec.kind == "screen" else None
        if cpu_scale_h and size and size[1] <= cpu_scale_h:
            cpu_scale_h = None  # the screen is already that size or smaller: nothing to resize
        if hw and mode == "direct" and cpu_scale_h and size and ff.gpu_scale:
            w, h = ffmpeg_tools.scaled_size(size[0], size[1], cpu_scale_h)
            filters.append(f"scale_d3d11=width={w}:height={h}:format=nv12")  # resized on the GPU, never leaves it
            resize = "gpu"
        else:
            if hw and (mode != "direct" or cpu_scale_h):
                filters.append("hwdownload,format=bgra")
            if cpu_scale_h:
                filters.append(f"scale=-2:'min({cpu_scale_h},ih)':flags=bilinear")
                resize = "cpu"
            if filters or not hw:
                filters.append("format=nv12")
        cmd = [ff.path, "-hide_banner", "-loglevel", "warning", "-nostdin", "-copyts",
               "-stats_period", "1", "-progress", "pipe:1",
               # video and audio both measured from the same moment t0, so they line up
               "-use_wallclock_as_timestamps", "1", "-itsoffset", f"{-t0:.6f}", *ffmpeg_tools.input_args(source)]
        for sink in sinks:
            cmd += sink.ffmpeg_input()
        cmd += ["-map", "0:v"]
        for i in range(len(sinks)):
            cmd += ["-map", f"{i + 1}:a"]
        if filters:
            cmd += ["-vf", ",".join(filters)]
        args = ffmpeg_tools.codec_args(enc, codec)
        self.cpu_step = None
        if args[1] in CPU_ENCODERS and "-preset" in args:
            self.cpu_step = self.rec.cpu_step
            args[args.index("-preset") + 1] = CPU_PRESETS[self.cpu_step]
        cmd += args
        cmd += ["-b:v", f"{mbps}M", "-maxrate", f"{mbps * 3 // 2}M", "-bufsize", f"{mbps * 2}M",
                "-fps_mode", "cfr", "-r", str(fps),
                "-g", str(fps * SEGMENT_SECONDS),
                "-force_key_frames", f"expr:gte(t,n_forced*{SEGMENT_SECONDS})"]
        if sinks:
            cmd += ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000"]
        # No -segment_wrap: pieces get increasing numbers and Waver deletes old ones itself (_trim_buffer), so the
        # buffer can grow when the clip length goes up without restarting FFmpeg and losing what's recorded.
        cmd += ["-f", "segment", "-segment_time", str(SEGMENT_SECONDS), "-segment_format", "mpegts",
                "-segment_list", str(self.seg_list), "-segment_list_type", "csv", str(self.dir / "seg%06d.ts")]
        self.health = {"encoder": ffmpeg_tools.VENDORS[enc]["label"], "codec": codec, "bitrate_target": mbps,
                       "fps_target": fps, "fps": 0.0, "speed": 0.0, "drop": 0, "dup": 0, "kbps": 0.0, "warnings": [],
                       "preset": CPU_PRESETS[self.cpu_step] if self.cpu_step is not None else None,
                       # "cpu" with a GPU encoder means every frame is copied to the processor to be resized
                       "resize": resize, "gpu_encoder": mode == "direct" or enc != "x264"}
        self.slow_reports = 0
        return cmd

    def _read_progress(self, proc):
        """FFmpeg's own -progress numbers: real FPS, encoder speed, dropped frames.

        FFmpeg's `speed` is averaged since the process started, so start-up lag drags it down for a long time.
        Encoder speed here is measured over the last few seconds instead: output time gained / wall time passed.
        """
        last_drop, slow = 0, 0
        marks = collections.deque(maxlen=6)
        for raw in proc.stdout:
            line = raw.decode(errors="ignore").strip()
            key, _, val = line.partition("=")
            h = self.health
            try:
                if key == "frame":
                    n = int(val)
                    if n > h.get("frames", 0):  # FFmpeg prints progress every second even when no frame came out
                        h["frame_at"] = time.time()
                    h["frames"] = n
                elif key == "fps":
                    h["fps"] = float(val)
                elif key == "out_time_us" and val.lstrip("-").isdigit():
                    marks.append((time.time(), int(val) / 1e6))
                    if len(marks) >= 3 and marks[-1][0] - marks[0][0] >= 2:
                        h["speed"] = round((marks[-1][1] - marks[0][1]) / (marks[-1][0] - marks[0][0]), 3)
                elif key == "speed" and val.endswith("x") and len(marks) < 3:
                    h["speed"] = float(val[:-1] or 0)  # FFmpeg's own average until there's a window to measure
                elif key == "drop_frames":
                    h["drop"] = int(val)
                elif key == "dup_frames":
                    h["dup"] = int(val)
                elif key == "bitrate" and val.endswith("kbits/s"):
                    h["kbps"] = float(val[:-7])
                elif key == "progress":
                    warnings = []
                    if self.started_at and time.time() - self.started_at > 6:
                        self.slow_reports = self.slow_reports + 1 if h["speed"] and h["speed"] < 0.88 else 0
                    if self.started_at and time.time() - self.started_at > 8:
                        slow = slow + 1 if h["speed"] and h["speed"] < 0.92 else 0
                        if slow >= 4:
                            warnings.append("The encoder can't keep up. Lower the resolution or FPS, or pick a GPU encoder.")
                        if h["drop"] > last_drop + 5:
                            warnings.append("Frames are being dropped. Lower the resolution or FPS, or pick a GPU encoder.")
                    last_drop = h["drop"]
                    h["warnings"] = warnings
            except ValueError:
                pass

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
            self.generation += 1
            self.dir = self.root / f"g{self.generation:05d}"
            self.dir.mkdir(parents=True, exist_ok=True)
            t0, p0 = time.time(), time.perf_counter()
            sinks = [audio.TrackSink(a, p0) for a in self.rec.audio_sources]
            cmd = self._command(source, hw, scale_h, sinks, t0)
            self.signature = self._signature(source, cmd)
            (self.dir / "run.json").write_text(json.dumps({"signature": self.signature, "t0": t0}))
            self._forget_incompatible()
            log.info("starting %s: %s", self.spec.id, " ".join(cmd))
            logf = open(self.dir / "ffmpeg.log", "wb")
            try:
                self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                             stderr=logf, **no_window())
                threading.Thread(target=self._read_progress, args=(self.proc,), daemon=True).start()
                launched = time.time()
                self.state, self.detail = "starting", "Waiting for the first frames"
                stall, retune = None, False
                trimmed = time.time()
                tick = time.time()
                while self.proc.poll() is None and not self._stop.wait(0.5):
                    h = self.health
                    gap, tick = time.time() - tick, time.time()
                    if gap > 5 and self.state == "recording":
                        # The PC slept (or everything froze): FFmpeg's wall-clock timestamps just jumped, and it would
                        # spend minutes encoding filler frames of the old picture. Start a fresh run straight away.
                        stall = f"Capture paused for {gap:.0f} seconds (PC asleep?)"
                    if self.state == "starting":
                        if h.get("frames", 0) > 0:  # only "recording" once real frames come out of the encoder
                            self.started_at = time.time()
                            self.state, self.detail = "recording", ""
                        elif time.time() - launched > 15:
                            stall = "No picture arrived from the capture in 15 seconds"
                    elif time.time() - h.get("frame_at", time.time()) > 10:
                        stall = "The capture stopped delivering frames"
                    elif self._behind_too_long() and time.time() - self._behind_restart_at > 300:
                        # at most once every 5 minutes: on a PC that's simply overloaded, restarting again and again
                        # would lose more footage than falling behind does (clips then log how short they came out)
                        self._behind_restart_at = time.time()
                        stall = f"The recording fell {self.behind:.0f} seconds behind real time"
                    if stall:
                        log.warning("%s: %s; restarting it", self.spec.id, stall)
                        self.proc.terminate()
                        try:  # reap it (and free the capture device) before the loop starts a new FFmpeg, as the retune path does
                            self.proc.wait(5)
                        except subprocess.TimeoutExpired:
                            self.proc.kill()
                        break
                    if self._should_lighten():
                        retune = True
                        log.warning("%s: CPU encoder at %.2fx with preset %s; restarting with %s", self.spec.id,
                                    h.get("speed") or 0, CPU_PRESETS[self.cpu_step], CPU_PRESETS[self.rec.cpu_step])
                        self.proc.terminate()
                        try:
                            self.proc.wait(5)
                        except subprocess.TimeoutExpired:
                            self.proc.kill()
                        break
                    if self.started_at and time.time() - self.started_at > 20:
                        backoff = 2
                    if time.time() - trimmed > 5:
                        trimmed = time.time()
                        self._trim_buffer()
            finally:
                for sink in sinks:
                    sink.close()
                logf.close()
            rec = self.rec.recording
            if rec:  # a recording is taking from this run: let it have the run's last pieces before a new run starts
                rec.drain(self)
            if self._stop.is_set():
                break
            self.started_at = None
            if retune:  # not a failure: start again straight away with the lighter preset
                backoff = 2
                continue
            text = (self.dir / "ffmpeg.log").read_text(errors="ignore")
            tail = text.strip().splitlines()[-3:]
            log.warning("%s stopped (%s): %s", self.spec.id, self.proc.returncode, " | ".join(tail) or stall)
            self.state = "error"
            self.detail = stall or explain_ffmpeg_error(text, self.encoder)
            if self.spec.kind == "screen" and not stall and NO_GPU_CAPTURE.search(text):
                self.gpu_failures += 1
                if self.gpu_failures >= 2:
                    self.rec.use_compat_capture(self.spec, self.detail)
            if not stall and ENCODER_FAILURE.search(text) and self.encoder != "x264":
                self.rec.encoder_failed(self.encoder, self.detail)
            if self.spec.kind == "window":
                self.detail = f"{self.spec.label} closed - waiting for it"
            self.rec.app.emit("health", {"source": self.spec.label, "text": f"Recording of {self.spec.label} stopped: "
                                         f"{self.detail}. Restarting it."})
            self._stop.wait(backoff)
            backoff = min(backoff * 2, 30)

    # ------------------------------------------------------------- runs ("generations")
    def _generations(self):
        """[(number, folder)] of this source's FFmpeg runs, oldest first."""
        out = []
        try:
            for p in self.root.iterdir():
                if p.is_dir() and p.name[:1] == "g" and p.name[1:].isdigit():
                    out.append((int(p.name[1:]), p))
        except OSError:
            pass
        return sorted(out)

    def _signature(self, source, cmd):
        """What has to match for two runs to be joined without re-encoding: picture size and format, encoder,
        frame rate and the audio tracks. Bitrate may differ."""
        out = cmd[cmd.index("-map"):]
        skip = {"-b:v", "-maxrate", "-bufsize", "-segment_list"}
        kept = [a for i, a in enumerate(out) if a not in skip and (i == 0 or out[i - 1] not in skip)]
        kept = [a for a in kept if not a.endswith(".ts") and not a.endswith(".csv")]
        return json.dumps({"source": source if isinstance(source, str) else " ".join(source),
                           "out": kept, "tracks": [a.name for a in self.rec.audio_sources]}, sort_keys=True)

    @staticmethod
    def _run_signature(folder):
        try:
            return json.loads((folder / "run.json").read_text())["signature"]
        except (OSError, ValueError, KeyError):
            return None

    def _forget_incompatible(self):
        """Earlier runs in another format (resolution, encoder, tracks changed) can't be joined: delete them."""
        for _, folder in self._generations():
            if folder != self.dir and (self._run_signature(folder) != self.signature or not self._finished(folder)):
                shutil.rmtree(folder, ignore_errors=True)  # other format, or a run that never got going
        self.prior = self._prior_seconds()

    def _prior_seconds(self):
        """Recent seconds from earlier runs (only footage a clip could still use, not what's left from before a sleep)."""
        s = self.rec.settings
        horizon = time.time() - max(s["clip_seconds"], s["clip_long_seconds"]) - s["post_roll"]
        n = 0
        for _, folder in self._generations():
            if folder != self.dir:
                n += sum(1 for _, _, end in self._timed(folder) if end >= horizon)
        return n * SEGMENT_SECONDS

    @staticmethod
    def _run_t0(folder):
        try:
            return float(json.loads((folder / "run.json").read_text())["t0"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @classmethod
    def _timed(cls, folder):
        """[(name, wall-clock start, wall-clock end)] of finished pieces still on disk, oldest first.
        FFmpeg's list gives each piece's start/end on the run's own clock, which counts from t0 (run.json)."""
        t0 = cls._run_t0(folder)
        try:
            lines = (folder / "segments.csv").read_text(errors="ignore").splitlines()
        except OSError:
            return []
        out = []
        for ln in lines:
            parts = ln.split(",")
            if len(parts) != 3 or t0 is None:
                continue
            try:
                a, b = t0 + float(parts[1]), t0 + float(parts[2])
            except ValueError:
                continue
            if (folder / parts[0]).exists():
                out.append((parts[0], a, b))
        return out

    def newest_end(self):
        """Wall-clock moment the newest finished piece of the running capture ends at, or None.
        Reads only the end of FFmpeg's list (it is polled twice a second and grows all session)."""
        if self.state != "recording":
            return None
        t0 = self._run_t0(self.dir)
        try:
            with open(self.seg_list, "rb") as f:
                f.seek(max(0, f.seek(0, 2) - 512))
                lines = f.read().decode("utf-8", "ignore").splitlines()
        except OSError:
            return None
        for ln in reversed(lines):
            parts = ln.split(",")
            if len(parts) == 3 and t0 is not None:
                try:
                    return t0 + float(parts[2])
                except ValueError:
                    continue
        return None

    def _behind_too_long(self):
        """True when finished pieces have trailed real time by more than 10 s for 20 s straight (an encoder or capture
        backlog). A clip saved then would miss the last seconds, so the capture is restarted (that drops the backlog)."""
        if not self.started_at or time.time() - self.started_at < 30:
            return False
        end = self.newest_end()
        self.behind = time.time() - end if end else 0.0
        if self.behind <= 10:
            self._behind_since = None
            return False
        self._behind_since = self._behind_since or time.time()
        return time.time() - self._behind_since > 20

    @staticmethod
    def _finished(folder):
        """Pieces FFmpeg finished in a run folder, oldest first (only ones still on disk)."""
        try:
            lines = (folder / "segments.csv").read_text(errors="ignore").splitlines()
        except OSError:
            return []
        names = [ln.split(",")[0] for ln in lines if ln.count(",") == 2 and ln[-1:].isdigit()]
        return [n for n in names if (folder / n).exists()]

    def keep_seconds(self):
        """How much recording to keep on disk: the longest clip plus the after-key seconds, with room to spare."""
        s = self.rec.settings
        return max(s["clip_seconds"], s["clip_long_seconds"]) + s["post_roll"] + 20

    def _trim_buffer(self):
        """Delete the oldest pieces (across runs) beyond what the longest clip needs, oldest first."""
        keep = math.ceil(self.keep_seconds() / SEGMENT_SECONDS) + 2
        gens = self._generations()
        pieces = []
        for _, folder in gens:
            try:  # by number: "seg1000000" must not sort before "seg999999" (a run of 11+ days)
                pieces += sorted(folder.glob("seg*.ts"), key=lambda p: int(p.stem[3:]) if p.stem[3:].isdigit() else -1)
            except OSError:
                pass
        horizon = time.time() - self.keep_seconds()
        for _, folder in gens:  # earlier runs: footage older than the longest clip is never wanted (a PC that slept)
            if folder != self.dir:
                for name, _, end in self._timed(folder):
                    if end < horizon:
                        (folder / name).unlink(missing_ok=True)
        for old in pieces[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass  # still open somewhere (a recording copying it): next pass gets it
        for _, folder in gens:  # earlier runs with nothing left
            if folder != self.dir and not any(folder.glob("seg*.ts")):
                shutil.rmtree(folder, ignore_errors=True)
        self.prior = self._prior_seconds()

    def _should_lighten(self):
        """Early in a session only, so a buffer the player may want is never thrown away for this."""
        if self.cpu_step is None or self.state != "recording" or not self.started_at:
            return False
        if time.time() - self.started_at > 60 or self.slow_reports < 4:
            return False
        if self.cpu_step < self.rec.cpu_step:  # another source already stepped down: follow it
            return True
        return self.rec.lighten_cpu(self.cpu_step)

    def settled(self):
        """Recording long enough for its numbers to mean something (used by the Recording Doctor)."""
        if self.state != "recording" or not self.started_at or time.time() - self.started_at < 4:
            return False
        if self.cpu_step is None or self.cpu_step >= len(CPU_PRESETS) - 1:
            return True
        return time.time() - self.started_at >= 12

    def buffered_seconds(self):
        """Seconds of this source that a clip could include right now."""
        s = self.rec.settings
        cap = max(s["clip_seconds"], s["clip_long_seconds"]) + s["post_roll"]
        current = time.time() - self.started_at if self.state == "recording" and self.started_at else 0
        return min(cap, self.prior + current)

    def measured_kbps(self):
        """Real bitrate from the newest finished pieces on disk (the segment muxer reports none)."""
        try:
            with open(self.seg_list, "rb") as f:
                size = f.seek(0, 2)
                f.seek(max(0, size - 4096))
                rows = [ln.split(",") for ln in f.read().decode("utf-8", "ignore").splitlines() if ln.count(",") == 2]
            rows = rows[-6:]
            if len(rows) < 2:
                return None
            span = float(rows[-1][2]) - float(rows[0][1])
            total = sum((self.seg_list.parent / r[0]).stat().st_size for r in rows)
            return round(total * 8 / 1000 / span) if span > 0.5 else None
        except (OSError, ValueError, IndexError):
            return None

    def read_list(self):
        """(file size, [finished pieces oldest→newest]) - FFmpeg appends a line per finished piece."""
        try:
            with open(self.seg_list, "rb") as f:
                size = f.seek(0, 2)
                f.seek(max(0, size - 262144))
                lines = f.read().decode("utf-8", "ignore").splitlines()
        except FileNotFoundError:
            return 0, []
        if size > 262144:
            lines = lines[1:]
        return size, [ln.split(",")[0] for ln in lines if ln.count(",") == 2 and ln[-1:].isdigit()]

    def wait_until(self, moment, longest=8.0):
        """Wait (up to `longest` s past the usual piece length) until a finished piece reaches `moment` (wall clock).
        Returns how many seconds short the buffer still is (0 when it caught up)."""
        deadline = time.time() + SEGMENT_SECONDS * 2.5 + 1 + longest
        while self.state == "recording" and time.time() < deadline:
            end = self.newest_end()
            if end is not None and end >= moment - 0.05:
                return 0.0
            time.sleep(0.05)
        end = self.newest_end()
        return max(0.0, moment - end) if end else float(SEGMENT_SECONDS)

    def snapshot(self, seconds, out_ts, until=None):
        """Copy the recording of the `seconds` up to the moment `until` (wall clock, default now) into one .ts file.
        False if nothing from that window is on disk.

        Pieces are picked by the wall-clock time they were captured, not by count: a capture that has fallen
        behind, or footage left over from before a restart or a sleep, can't pass for the last N seconds. Earlier
        FFmpeg runs of the same format are still used when they're inside the window, so a restart doesn't cost
        the player their clip.
        """
        until = until or time.time()
        short = self.wait_until(until) if self.state == "recording" else 0.0
        if short > 1.5:
            log.warning("%s: clip saved %.1f s short of the key press (capture behind real time)", self.spec.id, short)
        start = until - seconds - SEGMENT_SECONDS * 0.5
        current = self.dir if self.state == "recording" else None
        gens = self._generations()
        # Between a restart and the new run starting there's no current format yet: use the newest run's.
        ref = self.signature or next((self._run_signature(f) for _, f in reversed(gens) if self._finished(f)), None)
        parts = []
        for _, folder in gens:
            if folder != current and self._run_signature(folder) != ref:
                continue
            take = [n for n, a, b in self._timed(folder) if b > start and a < until + SEGMENT_SECONDS]
            if take:
                parts.append((folder, take))
        if not parts:
            return False
        if len(parts) == 1:
            self._join_bytes(parts[0][0], parts[0][1], out_ts)
            return out_ts.exists() and out_ts.stat().st_size > 0
        # Several runs: each run's pieces join byte for byte, then FFmpeg's concat joins the runs and lines up
        # their timestamps (each run counts time from its own start).
        tmp = []
        try:
            for i, (folder, take) in enumerate(parts):
                p = out_ts.with_name(f"{out_ts.stem}-run{i}.ts")
                self._join_bytes(folder, take, p)
                tmp.append(p)
            lst = out_ts.with_name(f"{out_ts.stem}-runs.txt")
            lst.write_text("".join("file '%s'\n" % str(p).replace("'", "'\\''") for p in tmp), encoding="utf-8")
            tmp.append(lst)
            r = run([self.rec.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                     "-i", str(lst), "-map", "0", "-c", "copy", "-f", "mpegts", str(out_ts)], timeout=600)
            if r.returncode != 0 or not out_ts.exists() or out_ts.stat().st_size == 0:
                log.warning("%s: joining runs failed (%s); saving the newest run only", self.spec.id,
                            r.stderr.decode(errors="ignore").strip()[-300:])
                self._join_bytes(parts[-1][0], parts[-1][1], out_ts)
            else:
                log.info("%s: clip joined across %d capture runs", self.spec.id, len(parts))
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        return out_ts.exists() and out_ts.stat().st_size > 0

    @staticmethod
    def _join_bytes(folder, names, out):
        with open(out, "wb") as dst:
            for name in names:
                try:
                    with open(folder / name, "rb") as src:
                        shutil.copyfileobj(src, dst)
                except FileNotFoundError:
                    pass


class Recording:
    """A manual or automatic session recording of every source, written piece by piece."""

    def __init__(self, rec, reason, game, include_seconds, runners=None, cold=()):
        self.rec = rec
        self.cold = set(cold)   # captures started just now for this recording: nothing before the press to include
        self.runners = list(runners) if runners is not None else None   # what this recording records (None: every source)
        self.extra = []     # captures started just for this recording (a screen or app that isn't normally captured)
        self.id = uuid.uuid4().hex[:10]
        self.reason, self.game = reason, game
        self.started = time.time()
        self.preroll = include_seconds
        self.markers = []
        self.parts = {}     # runner -> {"path", "fh", "dir", "gen", "offset", "part", "last"}
        self.closed = {}    # runner -> [earlier parts' paths] (FFmpeg restarted mid-recording; never dropped)
        self._lock = threading.RLock()
        self.dir = rec.app.library.meta / "recording"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._stop = threading.Event()
        self.tracks = [a.name for a in rec.audio_sources]
        for runner in self.sources():
            self._open(runner, include=True)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="recording")
        self._thread.start()

    def elapsed(self):
        return time.time() - self.started + self.preroll

    def sources(self):
        return list(self.runners) if self.runners is not None else list(self.rec.runners)

    def lead_in(self, runner):
        """Seconds before the press this source's video starts with (0 for a capture started just for this recording)."""
        return 0 if runner in self.cold else self.preroll

    def markers_for(self, runner):
        """Marker times in this source's own video (sources can start with different lead-ins)."""
        shift = self.preroll - self.lead_in(runner)
        return [{**m, "t": round(max(0.0, m["t"] - shift), 2)} for m in self.markers]

    def _meta(self, runner, part):
        return {"id": self.id, "game": self.game, "source": runner.spec.label, "started": self.started,
                "preroll": self.lead_in(runner), "markers": self.markers_for(runner), "tracks": self.tracks, "part": part,
                "reason": self.reason, "multi": len(self.sources()) > 1}

    @staticmethod
    def _new_lines(folder, offset):
        """Finished pieces listed after byte `offset` in FFmpeg's append-only list → (names, new offset)."""
        try:
            with open(folder / "segments.csv", "rb") as f:
                f.seek(offset)
                data = f.read()
        except FileNotFoundError:
            return [], offset
        end = data.rfind(b"\n") + 1  # only whole lines
        names = [ln.split(",")[0] for ln in data[:end].decode("utf-8", "ignore").splitlines() if ln.count(",") == 2]
        return names, offset + end

    def _copy(self, st, names):
        for name in names:
            st["last"] = name
            try:
                with open(st["dir"] / name, "rb") as src:
                    shutil.copyfileobj(src, st["fh"])
            except FileNotFoundError:
                pass
        if names:
            st["fh"].flush()

    def _open(self, runner, include):
        old = self.parts.get(runner)
        part = old["part"] + 1 if old else 1
        path = self.dir / f"{self.id}-{safe_name(runner.spec.id)}-{part}.ts"
        folder = runner.dir
        names, offset = self._new_lines(folder, 0)
        st = {"path": path, "fh": open(path, "ab"), "dir": folder, "gen": runner.generation, "offset": offset,
              "part": part, "last": names[-1] if names else None}   # "last": newest piece taken or skipped
        path.with_suffix(".json").write_text(json.dumps(self._meta(runner, part)))
        self.parts[runner] = st
        lead = self.lead_in(runner)
        if include and lead > 0:  # start with what's already in the rolling buffer
            self._copy(st, names[-math.ceil(lead / SEGMENT_SECONDS):])
        elif old is not None:  # a new part after FFmpeg restarted: keep everything it has recorded so far
            self._copy(st, names)

    def drain(self, runner, partial=True):
        """Take every piece the run this part reads from has written, including (partial=True) a last piece FFmpeg
        never listed because it was ended hard (TerminateProcess on Windows doesn't let it finish the list)."""
        with self._lock:
            st = self.parts.get(runner)
            if st is None:
                return
            names, st["offset"] = self._new_lines(st["dir"], st["offset"])
            self._copy(st, names)
            if partial:
                try:
                    rest = sorted(p.name for p in st["dir"].glob("seg*.ts"))
                except OSError:
                    rest = []
                self._copy(st, [n for n in rest if st["last"] is None or n > st["last"]])

    def _pump(self, runner):
        with self._lock:
            st = self.parts.get(runner)
            if st is None:
                self._open(runner, include=False)
                st = self.parts[runner]
            if runner.generation != st["gen"]:  # FFmpeg restarted: timestamps restart too, so start a new part
                self.drain(runner, partial=False)   # usually already done by SourceRunner before the new run started
                size = st["fh"].tell()
                st["fh"].close()
                if size:
                    self.closed.setdefault(runner, []).append(st["path"])   # keep it: it's the start of the recording
                else:
                    st["path"].unlink(missing_ok=True)
                    st["path"].with_suffix(".json").unlink(missing_ok=True)
                self._open(runner, include=False)
                return
            names, st["offset"] = self._new_lines(st["dir"], st["offset"])
            self._copy(st, names)

    def _loop(self):
        while not self._stop.wait(0.4):
            for runner in self.sources():
                try:   # also while a restarted capture is still "starting": its first pieces are already on disk
                    self._pump(runner)
                except Exception:
                    log.exception("recording pump")

    def add_marker(self, label="Bookmark"):
        t = round(self.elapsed(), 2)
        self.markers.append({"t": t, "label": label})
        for runner, st in self.parts.items():
            st["path"].with_suffix(".json").write_text(json.dumps(self._meta(runner, st["part"])))
        return t

    def stop(self):
        pressed = time.time()
        self._stop.set()
        self._thread.join(3)
        # FFmpeg finishes pieces a little after they're captured: wait for the ones that reach the Stop press
        for runner in self.sources():
            if runner.state == "recording" and runner in self.parts:
                runner.wait_until(pressed, longest=4.0)
        for runner in self.sources():
            try:
                self._pump(runner)
            except Exception:
                log.exception("final pump")
        files = []   # per source: every part, oldest first
        for runner, st in self.parts.items():
            st["fh"].close()
            files.append((runner, self.closed.get(runner, []) + [st["path"]]))
        return files


class Recorder:
    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.ff = app.ff
        # Each capture session gets its own folder under buffer_base (buffer_base/<session_id>/<source>/g*/). A fresh
        # start opens a brand-new session folder and never reads the previous one, so a clip can never pull in footage
        # from an earlier session or a crash's leftovers - even if deleting the old folder fails (a .ts still held open
        # by a just-killed FFmpeg or antivirus on Windows). See _reset_buffer / _purge_old_sessions.
        self.buffer_base = Path(tempfile.gettempdir()) / "waver_buffer"
        self.session_id = None
        self.buffer_dir = self.buffer_base      # replaced with the per-session folder on the first start()
        self.runners = []
        self.audio_sources = []
        self.recording = None
        self._lock = threading.Lock()
        self._saving = threading.Lock()
        self._queue = []
        self.failed_encoders = set()   # encoders that wouldn't start this session; skipped until settings change
        self.compat_screens = set()    # screen indexes recorded with GDI because Desktop Duplication can't work here
        self.cpu_step = 0              # index into CPU_PRESETS, shared by every source
        self._cpu_key = None
        self._cpu_lock = threading.Lock()
        self._save_now = threading.Event()   # "Save now" during a clip that's still recording its remaining seconds
        self.filling = None                  # {"until", "seconds", "kind"} while a clip records its remaining seconds

    def lighten_cpu(self, from_step):
        """One source found the CPU encoder too slow at `from_step`: step every source down once."""
        with self._cpu_lock:
            if from_step != self.cpu_step or self.cpu_step >= len(CPU_PRESETS) - 1:
                return from_step < self.cpu_step
            self.cpu_step += 1
        log.info("CPU encoding stepped down to %s", CPU_PRESETS[self.cpu_step])
        return True

    def screen_size(self, index):
        """(width, height) of a screen as Waver last measured it, or None."""
        for sc in self.app.screens or []:
            if sc["index"] == index and sc.get("width"):
                return sc["width"], sc["height"]
        return None

    def compat_rect(self, index):
        if index not in self.compat_screens:
            return None
        rects = win32.monitor_rects()
        return rects[index] if index < len(rects) else None

    def use_compat_capture(self, spec, detail):
        if spec.index in self.compat_screens or not win32.monitor_rects():
            return
        self.compat_screens.add(spec.index)
        for sc in self.app.screens or []:
            if sc["index"] == spec.index:
                sc["compat"] = True
        log.warning("%s: Desktop Duplication unavailable (%s); using GDI capture", spec.label, detail)
        self.app.notify("warning", f"{spec.label}: slower capture", "Update your graphics driver to fix this.")

    def encoder_failed(self, enc, detail):
        """A GPU encoder wouldn't start: record with the next working one and tell the user (never silently)."""
        if enc in self.failed_encoders:
            return
        self.failed_encoders.add(enc)
        nxt, _ = self.ff.pick_encoder(self.settings["encoder"], self.settings["codec"], avoid=self.failed_encoders)
        names = {k: v["label"] for k, v in ffmpeg_tools.VENDORS.items()}
        log.warning("encoder %s failed (%s); switching to %s", enc, detail, nxt)
        self.app.notify("warning", f"Switched to {names.get(nxt, nxt)}",
                        f"{names.get(enc, enc)} wouldn't start, so Waver is recording with {names.get(nxt, nxt)} for now. "
                        "Test my recording in Capture setup shows details.")

    @property
    def running(self):
        return bool(self.runners)

    def video_specs(self):
        specs = []
        screens = self.settings["screens"]
        if self.settings["clip_every_screen"]:   # the default: every monitor, so a clip always has each screen to pick from
            found = [s["index"] for s in (getattr(self.app, "screens", None) or [])]
            screens = found or screens
        for i in screens:
            specs.append(VideoSpec("screen", f"Screen {i + 1}", index=i))
        for w in self.settings["windows"]:
            from .games import GameDetector
            name = GameDetector(self.settings, None).classify({"exe": w["exe"], "title": w["title"]})[0]
            specs.append(VideoSpec("window", name or w["exe"], exe=w["exe"], title=w["title"]))
        return specs

    def _reset_buffer(self):
        """Open a brand-new, empty buffer folder for a fresh capture session.

        Correctness, not housekeeping: by capturing into a folder that didn't exist a moment ago, nothing recorded
        before this instant - a previous session, or temp segments a crash left behind - can be reached by a clip,
        because SourceRunner only ever reads under self.buffer_dir. Old folders are deleted too, but that's just to
        reclaim space: if one can't be removed (a file still open on Windows), it is simply never read.
        """
        self.session_id = f"{int(time.time())}-{uuid.uuid4().hex[:8]}"
        self.buffer_dir = self.buffer_base / self.session_id
        self.buffer_dir.mkdir(parents=True, exist_ok=True)
        self._purge_old_sessions()

    def _purge_old_sessions(self):
        """Delete buffer folders left by other sessions (best effort; never touches the current one)."""
        try:
            entries = list(self.buffer_base.iterdir())
        except OSError:
            return
        for p in entries:
            if p.name != self.session_id:
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)

    def start(self, keep_buffer=False):
        with self._lock:
            if self.runners or not self.ff.ok:
                return
            # A fresh start moves capture into a new session folder so no earlier footage can be read into a clip.
            # keep_buffer (a settings change, restart) stays in the same folder so same-format runs still join.
            if not keep_buffer or not self.session_id:
                self._reset_buffer()
            self.failed_encoders = set()
            key = (self.settings["encoder"], self.settings["codec"], self.settings["resolution"], self.settings["fps"],
                   len(self.video_specs()))
            if key != self._cpu_key:  # new settings: try the best-looking preset again
                self._cpu_key, self.cpu_step = key, 0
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

    def stop(self, keep_buffer=False):
        # A clip save holds self._saving for its whole snapshot+remux, not only the "fill" phase. Always wait it out
        # before tearing down runners or deleting the buffer, or we'd delete segment files the save is still reading
        # and lose the clip. _save_now hurries along a clip that's still recording its remaining seconds, if any.
        self._save_now.set()
        if self._saving.acquire(timeout=40):
            self._saving.release()
        if self.recording:
            self.stop_recording()
        with self._lock:
            runners, self.runners = self.runners, []
            sources, self.audio_sources = self.audio_sources, []
            for r in runners:
                r.stop()
            for r in runners:
                r.join()
            for a in sources:
                a.stop()
        if not keep_buffer:
            shutil.rmtree(self.buffer_dir, ignore_errors=True)
            self.session_id = None  # the next start opens a brand-new session folder
        self.app.emit("status", self.status())

    def restart(self):
        """Apply new capture settings. Footage already recorded stays usable if the format didn't change."""
        was_running = self.running
        self.stop(keep_buffer=True)
        if was_running:
            self.start(keep_buffer=True)

    def status(self):
        rec = self.recording
        return {
            "recording": self.running,
            "saving": self._saving.locked(),
            "clip_seconds": self.settings["clip_seconds"],
            "clip_long_seconds": self.settings["clip_long_seconds"],
            "post_roll": self.settings["post_roll"],
            "clip_fill": self.settings["clip_fill"],
            "filling": {**self.filling, "left": round(max(0, self.filling["until"] - time.time()), 1)} if self.filling else None,
            "session": {"id": rec.id, "elapsed": round(rec.elapsed(), 1), "game": rec.game, "reason": rec.reason,
                        "markers": len(rec.markers)} if rec else None,
            "sources": [{"id": r.spec.id, "kind": r.spec.kind, "label": r.spec.label, "state": r.state,
                         "detail": r.detail, "buffered": round(r.buffered_seconds(), 1),
                         "health": {**r.health, "kbps": r.health.get("kbps") or (r.measured_kbps() if r.state == "recording" else None)}}
                        for r in self.runners],
            "tracks": [a.info() for a in self.audio_sources],
        }

    # ------------------------------------------------------------------ remux helpers
    def _finish(self, ts, out, title, tracks):
        """TS → MP4 (copy), with a re-encode fallback, then verify. Returns True only if the file is good."""
        base = [self.ff.path, "-hide_banner", "-loglevel", "error", "-y",
                "-analyzeduration", "60M", "-probesize", "400M", "-i", str(ts)]
        tail = ["-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", "-metadata", f"title={title}"]
        for i, t in enumerate(tracks):
            tail += [f"-metadata:s:a:{i}", f"title={t}", f"-metadata:s:a:{i}", f"handler_name={t}"]
        r = run(base + ["-map", "0"] + tail + [str(out)], timeout=3600)
        if r.returncode != 0 or not self.ff.verify(out):
            log.warning("remux failed (%s); re-encoding audio", r.stderr.decode(errors="ignore").strip()[-400:])
            r = run(base + ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
                    + tail[2:] + [str(out)], timeout=7200)
        if r.returncode != 0 or not self.ff.verify(out):
            log.error("saving %s failed: %s", out.name, r.stderr.decode(errors="ignore")[-600:])
            out.unlink(missing_ok=True)
            return False
        return True

    def _out_path(self, game, stamp, suffix):
        folder = Path(self.settings["clips_dir"]) / safe_name(game, "Clips")
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{safe_name(game)} {stamp:%Y-%m-%d %H-%M-%S}" + (f" - {safe_name(suffix)}" if suffix else "")
        return unique_path(folder / f"{name}.mp4")

    # ------------------------------------------------------------------------- clips
    def focused_source(self, runners=None):
        """The id of the capture showing what the player is looking at: the focused app's own window capture if
        there is one, else the screen the focused window is on. Marked "primary" so the library shows that one."""
        runners = list(runners if runners is not None else self.runners)
        if len(runners) < 2:
            return runners[0].spec.id if runners else None
        try:
            _, exe = win32.foreground_app()
            win = next((r for r in runners if r.spec.kind == "window" and exe and (r.spec.exe or "").lower() == exe.lower()), None)
            if win:
                return win.spec.id
            i = self.app.focused_screen()
            scr = next((r for r in runners if r.spec.kind == "screen" and r.spec.index == i), None)
            return (scr or runners[0]).spec.id
        except Exception:
            log.exception("focused source")
            return runners[0].spec.id

    def save_clip(self, kind="clip"):
        """Save the last N seconds of every source. Returns the new library entries."""
        if not self.running:
            self.app.notify("error", "Recording is paused", "Start recording to save clips.")
            return []
        if not self._saving.acquire(blocking=False):
            self._queue.append(kind)  # pressed again while saving: save another clip right after
            return []
        try:
            return self._save(kind)
        finally:
            self._saving.release()
            if self._queue:
                threading.Thread(target=self.save_clip, args=(self._queue.pop(0),), daemon=True).start()

    def save_now(self):
        """Stop recording the rest of a clip and save what's there."""
        self._save_now.set()
        return self.filling is not None

    def _save(self, kind):
        focus = self.focused_source()   # at the key press, before the post-roll: what you were looking at
        game = self.app.games.label_for_clip()
        seconds = self.settings["clip_long_seconds"] if kind == "clip_long" else self.settings["clip_seconds"]
        post = self.settings["post_roll"]
        stamp = datetime.now()
        live = [r for r in self.runners if r.state == "recording"]
        if not live and any(r.state in ("starting", "error") for r in self.runners):
            # Capture is restarting (woke from sleep, display change, stall): wait for it rather than save old footage
            end = time.time() + 15
            while time.time() < end and not live:
                time.sleep(0.2)
                live = [r for r in self.runners if r.state == "recording"]
        have = min((r.buffered_seconds() for r in live), default=0)
        # Less recorded than the clip length (Waver just started, or capture restarted)? Keep recording until the
        # clip is as long as asked, unless the player turned that off.
        fill = max(0.0, seconds - have) if self.settings["clip_fill"] and live else 0.0
        wait = post + fill
        self._save_now.clear()
        self.filling = {"until": time.time() + wait, "seconds": seconds + post, "kind": kind} if fill > 0.5 else None
        self.app.emit("saving", {"game": game, "post_roll": post, "seconds": seconds, "have": round(have, 1),
                                 "fill": round(fill, 1), "wait": round(wait, 1)})
        self.app.emit("status", self.status())
        if wait:
            self._save_now.wait(wait)
        cut_short = self._save_now.is_set()
        self.filling = None
        self.app.emit("status", self.status())
        if cut_short:
            log.info("clip saved early on request")
        group = uuid.uuid4().hex[:10] if len(self.runners) > 1 else None
        snaps = {}
        until = time.time()  # the clip ends now: at the key press, plus any after-key or fill seconds just waited

        def take(runner):
            ts = self.buffer_dir / f"snap-{runner.spec.id}-{uuid.uuid4().hex[:6]}.ts"
            if runner.snapshot(seconds + post, ts, until=until):
                snaps[runner] = ts

        threads = [threading.Thread(target=take, args=(r,)) for r in list(self.runners)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(15)
        tracks = [a.name for a in self.audio_sources]
        entries, failed = [], []
        outs = {r: self._out_path(game, stamp, r.spec.label if len(self.runners) > 1 else "") for r in snaps}
        done = {}

        def finish(runner):   # every screen at once: one after another made a 3-monitor clip take 3x as long
            done[runner] = self._finish(snaps[runner], outs[runner], game, tracks)
            snaps[runner].unlink(missing_ok=True)

        threads = [threading.Thread(target=finish, args=(r,)) for r in snaps]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for runner in snaps:
            if not done.get(runner):
                failed.append(runner.spec.label)
                continue
            entries.append(self.app.library.add(outs[runner], title=f"{game} {stamp:%H:%M}", game=game,
                                                source=runner.spec.label, tracks=tracks, group=group, kind="clip",
                                                primary=bool(group) and runner.spec.id == focus))
        entries.sort(key=lambda e: not e.get("primary"))   # entries[0] (toast, notification, clip card) = the focused one
        if self.recording:
            self.recording.add_marker("Clip saved")
        if entries:
            self.app.sounds.play("clip")
            self.app.emit("clip_saved", {"entries": entries, "game": game, "failed": failed})
        if failed or not entries:
            # Only chime "error" when nothing saved. On partial success the clip chime already played, and a second
            # async sound would cancel it (winsound SND_ASYNC has one slot) - the failure still shows as a notification.
            if not entries:
                self.app.sounds.play("error")
            self.app.notify("error", "Couldn't save the clip" if not entries else "Part of the clip failed",
                            "The recording just started - try again in a second." if not snaps
                            else f"Problem with: {', '.join(failed) or 'every source'}. Details are in the log.")
        self.last_save_at = time.time()
        log.info("saved %d clip(s) for %s (%d failed)", len(entries), game, len(failed))
        return entries

    # -------------------------------------------------------------------- recordings
    def _pick_runners(self, picks):
        """The captures a recording takes from: the ones already running for its picks, plus a capture started just for
        this recording for any screen or app that isn't normally captured (it stops when the recording does)."""
        chosen, extra = [], []
        for p in picks or []:
            if p.get("kind") == "screen":
                spec = VideoSpec("screen", f"Screen {int(p['index']) + 1}", index=int(p["index"]))
            elif p.get("kind") == "window" and p.get("exe"):
                from .games import GameDetector
                name = GameDetector(self.settings, None).classify({"exe": p["exe"], "title": p.get("title", "")})[0]
                spec = VideoSpec("window", name or p["exe"], exe=p["exe"], title=p.get("title", ""))
            else:
                continue
            # exe names differ in case between Windows' process list and saved picks ("discord.exe" vs "Discord.exe")
            r = next((r for r in list(self.runners) + extra if r.spec.id.lower() == spec.id.lower()), None)
            if r is None:
                r = SourceRunner(self, spec)
                r.start()
                extra.append(r)
            if r not in chosen:
                chosen.append(r)
        return chosen, extra

    def start_recording(self, reason="manual", game=None, picks=None):
        """picks: the screens/app windows to record ([{"kind": "screen", "index"} | {"kind": "window", "exe", "title"}]).
        None for a manual recording means what you picked last time (the Record hotkey can't show a picker over a game);
        nothing picked ever, or an automatic session recording, records every source."""
        if self.recording or not self.running:
            return None
        game = game or self.app.games.label_for_clip()
        if picks is None and reason == "manual":
            picks = self.settings["record_picks"]
        chosen, extra = self._pick_runners(picks) if picks else (None, [])
        if picks and not chosen:
            chosen, extra = None, []
        include = max(self.settings["clip_seconds"], self.settings["clip_long_seconds"]) \
            if self.settings["record_include_buffer"] else 0
        # A capture started just for this recording (an app that isn't normally captured) has nothing from before the
        # press; it starts at 0 while the sources already being captured keep their lead-in (markers are shifted per
        # source, see Recording.markers_for).
        warm = [r for r in (chosen or self.runners) if r not in extra]
        include = min(include, max((r.buffered_seconds() for r in warm), default=0))
        self.recording = Recording(self, reason, game, include, runners=chosen, cold=extra)
        self.recording.extra = extra
        # the video the library shows for this recording: your first pick, or (everything recorded) the screen you're on
        self.recording.primary = chosen[0].spec.label if chosen else next(
            (r.spec.label for r in self.runners if r.spec.id == self.focused_source()), None)
        self.app.sounds.play("record_start")
        self.app.emit("status", self.status())
        log.info("recording started (%s, %s)", reason, game)
        return self.recording.id

    def stop_recording(self):
        rec, self.recording = self.recording, None
        if not rec:
            return None
        files = rec.stop()
        for r in rec.extra:   # captures started just for this recording
            r.stop()
        for r in rec.extra:
            r.join()
            shutil.rmtree(r.root, ignore_errors=True)
        self.app.sounds.play("record_stop")
        self.app.emit("status", self.status())
        threading.Thread(target=self._finish_recording, args=(rec, files), daemon=True).start()
        return rec.id

    def _finish_recording(self, rec, files):
        self.app.emit("recording_saving", {"game": rec.game})
        entries = []
        # every screen/window of one recording belongs together, like a clip's: the editor's "Showing" switcher uses this
        group = uuid.uuid4().hex[:12] if sum(len(p) for _, p in files) > 1 else None
        title = f"{rec.game} {'session' if rec.reason == 'session' else 'recording'}"
        for runner, parts in files:
            for p in parts:
                if p.exists() and p.stat().st_size < 1000:   # a run that ended before it recorded anything
                    p.unlink(missing_ok=True)
                    p.with_suffix(".json").unlink(missing_ok=True)
            parts = [p for p in parts if p.exists()]
            if len(parts) > 1:  # capture restarted during the recording: join the runs into one video when they match
                joined = self._join_parts(parts)
                if joined:
                    for p in parts[1:]:
                        p.unlink(missing_ok=True)
                        p.with_suffix(".json").unlink(missing_ok=True)
                    parts = [joined]
            for ts in parts:   # parts that can't be joined (a different picture size) are each saved, never dropped
                entry = self._finish_ts(ts, rec.game, datetime.fromtimestamp(rec.started), rec.markers_for(runner),
                                        rec.tracks, title=title, group=group,
                                        primary_source=getattr(rec, "primary", None) if group else None)
                if entry:
                    entries.append(entry)
        entries.sort(key=lambda e: not e.get("primary"))
        if entries:
            self.app.emit("recording_saved", {"entries": entries, "game": rec.game})
        else:
            self.app.notify("error", "Recording couldn't be saved", "Its pieces are kept for recovery. See the log.")

    def _join_parts(self, parts):
        """Join a recording's parts (one per FFmpeg run) into the first part's file. None if they don't match."""
        def shape(p):
            i = self.ff.probe(p)
            return (i.get("width"), i.get("height"), i.get("codec"), len(i.get("audio") or []))
        if len({shape(p) for p in parts}) != 1:
            return None
        out = parts[0].with_name(parts[0].stem + "-joined.ts")
        lst = parts[0].with_name(parts[0].stem + "-parts.txt")
        lst.write_text("".join("file '%s'\n" % str(p).replace("'", "'\\''") for p in parts), encoding="utf-8")
        r = run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                 "-map", "0", "-c", "copy", "-f", "mpegts", str(out)], timeout=3600)
        lst.unlink(missing_ok=True)
        if r.returncode != 0 or not out.exists() or out.stat().st_size == 0:
            log.warning("joining recording parts failed: %s", r.stderr.decode(errors="ignore").strip()[-300:])
            out.unlink(missing_ok=True)
            return None
        out.replace(parts[0])
        return parts[0]

    def _finish_ts(self, ts, game, stamp, markers, tracks, title, group=None, primary_source=None):
        if not ts.exists() or ts.stat().st_size < 1000:
            ts.unlink(missing_ok=True)
            ts.with_suffix(".json").unlink(missing_ok=True)
            return None
        meta = {}
        try:
            meta = json.loads(ts.with_suffix(".json").read_text())
        except (OSError, ValueError):
            pass
        suffix = "Recording" + (f" - {meta['source']}" if meta.get("multi") else "")
        out = self._out_path(game, stamp, suffix)
        if not self._finish(ts, out, game, tracks):
            return None
        ts.unlink(missing_ok=True)
        ts.with_suffix(".json").unlink(missing_ok=True)
        return self.app.library.add(out, title=f"{title} {stamp:%H:%M}", game=game, source=meta.get("source", ""),
                                    tracks=tracks, kind="recording", markers=markers, group=group,
                                    primary=bool(primary_source) and meta.get("source") == primary_source)

    def recover(self):
        """Turn recordings left behind by a crash or power cut back into videos."""
        folder = self.app.library.meta / "recording"
        if not folder.exists():
            return []
        out = []
        pieces = sorted(folder.glob("*.ts"))
        rids = [p.name.split("-")[0] for p in pieces]   # <recording id>-<source>-<n>.ts: the same id = the same recording
        for ts in pieces:
            rid = ts.name.split("-")[0]
            try:
                meta = json.loads(ts.with_suffix(".json").read_text())
            except (OSError, ValueError):
                meta = {}
            game = meta.get("game") or "Recovered"
            stamp = datetime.fromtimestamp(meta.get("started") or ts.stat().st_mtime)
            entry = self._finish_ts(ts, game, stamp, meta.get("markers", []), meta.get("tracks", []),
                                    title=f"Recovered {game} recording", group=f"rec-{rid}" if rids.count(rid) > 1 else None)
            if entry:
                out.append(entry)
        if out:
            log.info("recovered %d recording(s)", len(out))
            self.app.notify("info", f"Recovered {len(out)} recording{'s' if len(out) > 1 else ''}",
                            "Waver closed while recording last time. The footage is in your library.")
        return out

    def add_bookmark(self):
        if not self.recording:
            self.app.notify("info", "Bookmarks mark moments in a recording",
                            "Start a recording (or turn on automatic session recording) to drop bookmarks.")
            self.app.sounds.play("error")
            return None
        t = self.recording.add_marker("Bookmark")
        self.app.sounds.play("bookmark")
        self.app.emit("bookmark", {"t": t, "count": len(self.recording.markers)})
        return t

    # ------------------------------------------------------------------- screenshots
    def screenshot(self):
        game = self.app.games.label_for_clip()
        stamp = datetime.now()
        fmt = self.settings["screenshot_format"]
        folder = Path(self.settings["clips_dir"]) / "Screenshots" / safe_name(game, "Desktop")
        folder.mkdir(parents=True, exist_ok=True)
        specs = [r.spec for r in self.runners] or [VideoSpec("screen", "Screen 1", index=0)]
        entries = []
        for spec in specs:
            if IS_WIN and spec.kind == "window":
                win = win32.find_window(spec.exe, spec.title)
                if not win or not self.ff.has_gfxcapture:
                    continue
                src = f"gfxcapture=hwnd={win['hwnd']}:max_framerate=10:width=-2:height=-2"
            elif IS_WIN:
                rect = self.compat_rect(spec.index)
                src = ffmpeg_tools.gdi_source(rect, 10) if rect else ffmpeg_tools.screen_source(spec.index, 10)
            else:
                src = "testsrc2=size=1920x1080:rate=10"
            name = f"{safe_name(game)} {stamp:%Y-%m-%d %H-%M-%S}" + (f" - {spec.label}" if len(specs) > 1 else "")
            out = unique_path(folder / f"{name}.{fmt}")
            hw = IS_WIN and isinstance(src, str)  # GDI frames are already in system memory
            if self.ff.grab_frame(src, out, height=0, hw=hw) and out.stat().st_size > 0:
                entries.append(self.app.library.add(out, title=f"{game} {stamp:%H:%M:%S}", game=game,
                                                    source=spec.label, kind="screenshot"))
        if entries:
            self.app.sounds.play("screenshot")
            if self.recording:
                self.recording.add_marker("Screenshot")
            self.app.emit("screenshot", {"entries": entries})
        else:
            self.app.sounds.play("error")
            self.app.notify("error", "Screenshot failed", "Couldn't capture the screen. Details are in the log.")
        return entries
