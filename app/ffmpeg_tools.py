"""Finding FFmpeg, what it can do on this PC, and small helpers around it."""

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from .util import APP_DIR, FROZEN, IS_WIN, run

log = logging.getLogger("ffmpeg")

VENDORS = {
    "nvenc": {"label": "NVIDIA (NVENC)", "h264": "h264_nvenc", "hevc": "hevc_nvenc", "av1": "av1_nvenc",
              "args": ["-preset", "p4", "-forced-idr", "1"]},
    "amf": {"label": "AMD (AMF)", "h264": "h264_amf", "hevc": "hevc_amf", "av1": "av1_amf", "args": []},
    "qsv": {"label": "Intel (Quick Sync)", "h264": "h264_qsv", "hevc": "hevc_qsv", "av1": "av1_qsv", "args": []},
    "x264": {"label": "CPU (software)", "h264": "libx264", "hevc": "libx265", "av1": "libsvtav1",
             "args_h264": ["-preset", "veryfast"], "args_hevc": ["-preset", "veryfast"], "args_av1": ["-preset", "10"]},
}
ORDER = ["nvenc", "amf", "qsv", "x264"]


def codec_args(vendor, codec="h264"):
    v = VENDORS[vendor]
    return ["-c:v", v[codec], *v.get(f"args_{codec}", v.get("args", []))]


def find_ffmpeg():
    """Waver's own FFmpeg, shipped inside the install folder. Users never install or configure it.

    Running from source (a developer copy), a ffmpeg folder in the checkout or one on PATH is used instead.
    """
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    candidates = [APP_DIR / "ffmpeg" / "bin" / exe, APP_DIR / "ffmpeg" / exe]
    if not FROZEN:
        found = shutil.which("ffmpeg")
        if found:
            candidates.append(Path(found))
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


class FFmpeg:
    """What this PC's FFmpeg can do. `path` is None if FFmpeg isn't installed."""

    def __init__(self):
        self.path = find_ffmpeg()
        self.probe_path = None
        self.version = ""
        self.has_ddagrab = self.has_gfxcapture = self.has_scale_d3d11 = False
        self.gpu_scale = False      # resizing captured frames on the graphics card works on this PC (tested)
        self.built = set()          # encoder names compiled into this FFmpeg
        self.working = {}           # codec -> {vendor: "direct" | "download"}
        if not self.path:
            return
        probe = Path(self.path).with_name("ffprobe.exe" if IS_WIN else "ffprobe")
        self.probe_path = str(probe) if probe.exists() else (None if FROZEN else shutil.which("ffprobe"))
        try:
            out = run([self.path, "-hide_banner", "-version"], timeout=10).stdout.decode(errors="ignore")
            m = re.search(r"ffmpeg version (\S+)", out)
            self.version = m.group(1) if m else "?"
            filters = run([self.path, "-hide_banner", "-filters"], timeout=10).stdout.decode(errors="ignore")
            self.has_ddagrab = " ddagrab " in filters
            self.has_gfxcapture = " gfxcapture " in filters
            self.has_scale_d3d11 = " scale_d3d11 " in filters
            enc = run([self.path, "-hide_banner", "-encoders"], timeout=10).stdout.decode(errors="ignore")
            self.built = {name for name in re.findall(r"^\s*[VAS][\w.]{5}\s+(\S+)", enc, re.M)}
        except Exception:
            log.exception("couldn't query FFmpeg")

    @property
    def ok(self):
        return bool(self.path)

    def has_encoder(self, name):
        return name in self.built

    def info(self):
        return {"found": self.ok, "path": self.path, "version": self.version,
                "screens": self.has_ddagrab or not IS_WIN, "windows": self.has_gfxcapture or not IS_WIN,
                "gpu_scale": self.gpu_scale,
                "encoders": {codec: [{"id": k, "label": VENDORS[k]["label"], "mode": v} for k, v in vendors.items()]
                             for codec, vendors in self.working.items()},
                "formats": {"webm": self.has_encoder("libvpx-vp9"), "mp3": self.has_encoder("libmp3lame"),
                            "gif": self.has_encoder("gif")},
                "export": self.export_options()}

    def export_options(self):
        """Which containers, video codecs and sound formats this FFmpeg can really write (for the export dialog)."""
        hw = {k for k in (self.working.get("h264") or {}) if k != "x264"}

        def codec_ok(codec):
            if codec == "vp9":
                return self.has_encoder("libvpx-vp9")
            if codec == "prores":
                return self.has_encoder("prores_ks")
            return self.has_encoder(VENDORS["x264"][codec]) or any(self.has_encoder(VENDORS[k][codec]) for k in hw)

        video = {"mp4": ["h264", "hevc", "av1"], "mov": ["h264", "hevc", "prores"], "mkv": ["h264", "hevc", "av1", "vp9"],
                 "webm": ["vp9", "av1"]}
        out = {f: [c for c in cs if codec_ok(c)] for f, cs in video.items()}
        out = {f: cs for f, cs in out.items() if cs}
        if self.has_encoder("gif"):
            out["gif"] = []
        audio = ["m4a", "wav"] + [f for f, enc in (("mp3", "libmp3lame"), ("flac", "flac")) if self.has_encoder(enc)]
        return {"video": out, "audio": audio, "gpu": sorted(hw)}

    # ------------------------------------------------------------ encoders
    def detect_encoders(self, codec="h264", cache=None):
        """Try each encoder for real (20 frames) to see which ones work on this PC."""
        if cache and cache.get("ffmpeg") == self.path and cache.get("version") == self.version \
                and cache.get("method") == 3 and codec in cache.get("working", {}):
            self.working[codec] = cache["working"][codec]
            self.gpu_scale = bool(cache.get("gpu_scale"))
            return self.working[codec]
        found = {}
        # 1. Can each encoder start at all? Test with generated frames, so a capture problem
        #    (no GPU access, locked screen, remote desktop) can't hide a working encoder.
        test = ["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30", "-vf", "format=nv12"]
        for key in (ORDER if IS_WIN else ["x264"]):
            if not self.has_encoder(VENDORS[key][codec]):
                continue
            cmd = [self.path, "-hide_banner", "-loglevel", "error", *test, *codec_args(key, codec),
                   "-b:v", "10M", "-frames:v", "20", "-f", "null", "-"]
            try:
                if run(cmd, timeout=30).returncode == 0:
                    found[key] = "download"
            except subprocess.TimeoutExpired:
                pass
        # 2. NVENC can take captured frames straight from the GPU (no copy). Only possible when capture works.
        if IS_WIN and "nvenc" in found:
            cmd = [self.path, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "ddagrab=output_idx=0:framerate=30",
                   *codec_args("nvenc", codec), "-b:v", "10M", "-frames:v", "20", "-f", "null", "-"]
            try:
                if run(cmd, timeout=30).returncode == 0:
                    found["nvenc"] = "direct"
            except subprocess.TimeoutExpired:
                pass
        # 3. Can the graphics card also resize those frames (a 1440p screen recorded at 1080p)? Otherwise every
        #    frame has to be copied to the processor and back, which makes games stutter.
        if IS_WIN and found.get("nvenc") == "direct" and self.has_scale_d3d11 and codec == "h264":
            cmd = [self.path, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "ddagrab=output_idx=0:framerate=30",
                   "-vf", "scale_d3d11=width=1280:height=720:format=nv12", *codec_args("nvenc", codec),
                   "-b:v", "10M", "-frames:v", "20", "-f", "null", "-"]
            try:
                r = run(cmd, timeout=30)
                self.gpu_scale = r.returncode == 0
                if not self.gpu_scale:
                    log.info("GPU resizing unavailable: %s", r.stderr.decode(errors="ignore").strip()[-300:])
            except subprocess.TimeoutExpired:
                self.gpu_scale = False
            log.info("resize on the graphics card: %s", "works" if self.gpu_scale else "not available")
        self.working[codec] = found
        log.info("working %s encoders: %s", codec, found)
        return found

    def pick_encoder(self, preference="auto", codec="h264", avoid=()):
        working = {k: v for k, v in (self.working.get(codec) or {}).items() if k not in avoid}
        if preference in working:
            return preference, working[preference]
        for key in ORDER:
            if key in working:
                return key, working[key]
        return "x264", "download"

    def file_encoder(self, preference="auto", codec="h264"):
        """An encoder for exports (frames come from a file, so 'download' mode always applies)."""
        key, _ = self.pick_encoder(preference, codec)
        if not self.has_encoder(VENDORS[key][codec]):
            key = "x264"
        return key

    # ------------------------------------------------------------- helpers
    def grab_frame(self, source, out_path, height=270, hw=True, timeout=12):
        """Save one frame of a capture source as an image. Returns the source's (width, height) or None."""
        vf = ("hwdownload,format=bgra," if hw else "") + (f"scale=-2:{height}" if height else "format=rgb24")
        cmd = [self.path, "-hide_banner", "-loglevel", "info", "-y", *input_args(source),
               "-frames:v", "1", "-vf", vf, "-q:v", "3", str(out_path)]
        try:
            r = run(cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        err = r.stderr.decode(errors="ignore")
        if r.returncode != 0 or not Path(out_path).exists():
            log.info("grab failed for %s: %s", source, err[-300:])
            return None
        m = re.search(r"Input #0.*?Video: .*?(\d{2,5})x(\d{2,5})", err, re.S)
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    def probe(self, path):
        """Duration, size, fps, codec and audio tracks of a media file."""
        tool = self.probe_path
        if not tool:
            return {}
        r = run([tool, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                timeout=20)
        data = json.loads(r.stdout or b"{}")
        fmt = data.get("format", {})
        out = {"duration": float(fmt.get("duration") or 0), "audio": [], "size": int(fmt.get("size") or 0),
               "bitrate": int(fmt.get("bit_rate") or 0), "video": False}
        for s in data.get("streams", []):
            if s.get("codec_type") == "video" and not out["video"]:
                out["video"] = True
                out["width"], out["height"] = s.get("width"), s.get("height")
                out["codec"] = s.get("codec_name")
                try:
                    out["start"] = float(s.get("start_time") or 0)
                    out["video_end"] = out["start"] + float(s["duration"]) if s.get("duration") else None
                except (TypeError, ValueError):
                    out["start"], out["video_end"] = 0.0, None
                num, _, den = (s.get("avg_frame_rate") or "0/1").partition("/")
                try:
                    out["fps"] = round(float(num) / float(den or 1), 2)
                except (ValueError, ZeroDivisionError):
                    out["fps"] = 0
            elif s.get("codec_type") == "audio":
                tags = s.get("tags", {})
                try:
                    start = float(s.get("start_time") or 0)
                except (TypeError, ValueError):
                    start = 0.0
                out["audio"].append({"index": len(out["audio"]), "start": start,
                                     "title": tags.get("title") or tags.get("handler_name") or "",
                                     "codec": s.get("codec_name"), "sample_rate": int(s.get("sample_rate") or 0) or None,
                                     "channels": s.get("channels")})
        return out

    def verify(self, path, min_duration=0.2, need_video=True):
        """True only if the file is a readable video with real length - used before saying 'saved'."""
        try:
            info = self.probe(path)
        except Exception:
            return False
        if need_video and not info.get("video"):
            return False
        return info.get("duration", 0) >= min_duration or not need_video


def lavfi(src):
    return ["-f", "lavfi", "-i", src]


def input_args(source):
    """A capture source is either a lavfi string or a ready-made list of FFmpeg input options."""
    return list(source) if isinstance(source, (list, tuple)) else lavfi(source)


def gdi_source(rect, fps):
    """Compatibility capture of one monitor with GDI: slower, but works without GPU access
    (hybrid laptops where Desktop Duplication fails, Remote Desktop, virtual machines)."""
    w, h = rect["w"] // 2 * 2, rect["h"] // 2 * 2
    return ["-f", "gdigrab", "-framerate", str(fps), "-draw_mouse", "1", "-offset_x", str(rect["x"]),
            "-offset_y", str(rect["y"]), "-video_size", f"{w}x{h}", "-i", "desktop"]


def screen_source(index, fps):
    """lavfi source string for a whole monitor (Desktop Duplication)."""
    return f"ddagrab=output_idx={index}:framerate={fps}"


def window_source(hwnd, fps, width=0, height=0):
    """lavfi source string for one app window (Windows.Graphics.Capture, FFmpeg 8.1+)."""
    size = f"width={width}:height={height}:resize_mode=scale_aspect" if width else "width=-2:height=-2"
    return f"gfxcapture=hwnd={hwnd}:max_framerate={fps}:capture_cursor=1:{size}"


def scaled_size(w, h, target_h):
    if not target_h or not h or h <= target_h:
        return 0, 0
    nw = int(w * target_h / h) // 2 * 2
    return nw, int(target_h) // 2 * 2
