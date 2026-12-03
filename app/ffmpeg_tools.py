"""Finding FFmpeg, what it can do on this PC, and small helpers around it."""

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from .util import APP_DIR, IS_WIN, run

log = logging.getLogger("ffmpeg")

ENCODERS = {
    "nvenc": {"label": "NVIDIA (NVENC)", "codec": ["-c:v", "h264_nvenc", "-preset", "p4", "-forced-idr", "1"]},
    "amf": {"label": "AMD (AMF)", "codec": ["-c:v", "h264_amf"]},
    "qsv": {"label": "Intel (Quick Sync)", "codec": ["-c:v", "h264_qsv"]},
    "x264": {"label": "CPU (x264)", "codec": ["-c:v", "libx264", "-preset", "veryfast"]},
}
_ENCODER_NAMES = {"nvenc": "h264_nvenc", "amf": "h264_amf", "qsv": "h264_qsv", "x264": "libx264"}


def find_ffmpeg():
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    candidates = [APP_DIR / "ffmpeg" / "bin" / exe, APP_DIR / "ffmpeg" / exe]
    found = shutil.which("ffmpeg")
    if found:
        candidates.insert(0, Path(found))
    if IS_WIN:
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates.append(local / "Microsoft" / "WinGet" / "Links" / exe)
        candidates += sorted((local / "Microsoft" / "WinGet" / "Packages").glob(f"Gyan.FFmpeg*/*/bin/{exe}"),
                             reverse=True)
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
        self.has_ddagrab = self.has_gfxcapture = False
        self.encoders_built = set()
        self.working = {}       # encoder id -> "direct" (GPU frames) / "download" (via CPU)
        if not self.path:
            return
        probe = Path(self.path).with_name("ffprobe.exe" if IS_WIN else "ffprobe")
        self.probe_path = str(probe) if probe.exists() else shutil.which("ffprobe")
        try:
            out = run([self.path, "-hide_banner", "-version"], timeout=10).stdout.decode(errors="ignore")
            m = re.search(r"ffmpeg version (\S+)", out)
            self.version = m.group(1) if m else "?"
            filters = run([self.path, "-hide_banner", "-filters"], timeout=10).stdout.decode(errors="ignore")
            self.has_ddagrab = " ddagrab " in filters
            self.has_gfxcapture = " gfxcapture " in filters
            enc = run([self.path, "-hide_banner", "-encoders"], timeout=10).stdout.decode(errors="ignore")
            self.encoders_built = {k for k, name in _ENCODER_NAMES.items() if f" {name} " in enc}
        except Exception:
            log.exception("couldn't query FFmpeg")

    @property
    def ok(self):
        return bool(self.path)

    def info(self):
        return {"found": self.ok, "path": self.path, "version": self.version,
                "screens": self.has_ddagrab or not IS_WIN, "windows": self.has_gfxcapture or not IS_WIN,
                "encoders": [{"id": k, "label": ENCODERS[k]["label"], "mode": v} for k, v in self.working.items()]}

    # ------------------------------------------------------------ encoders
    def detect_encoders(self, cache: dict = None):
        """Try each encoder with a real screen capture to see which ones work on this PC."""
        if cache and cache.get("ffmpeg") == self.path and cache.get("version") == self.version:
            self.working = cache["working"]
            return self.working
        working = {}
        if not IS_WIN:
            working["x264"] = "download"
        else:
            src = ["-f", "lavfi", "-i", "ddagrab=output_idx=0:framerate=30"]
            for key in ["nvenc", "amf", "qsv", "x264"]:
                if key not in self.encoders_built:
                    continue
                modes = ["direct", "download"] if key == "nvenc" else ["download"]
                for mode in modes:
                    vf = [] if mode == "direct" else ["-vf", "hwdownload,format=bgra,format=nv12"]
                    cmd = [self.path, "-hide_banner", "-loglevel", "error", *src, *vf,
                           *ENCODERS[key]["codec"], "-b:v", "10M", "-frames:v", "20", "-f", "null", "-"]
                    try:
                        if run(cmd, timeout=25).returncode == 0:
                            working[key] = mode
                            break
                    except subprocess.TimeoutExpired:
                        pass
        self.working = working
        log.info("working encoders: %s", working)
        return working

    def pick_encoder(self, preference="auto"):
        if preference in self.working:
            return preference, self.working[preference]
        for key in ["nvenc", "amf", "qsv", "x264"]:
            if key in self.working:
                return key, self.working[key]
        return "x264", "download"

    # ------------------------------------------------------------- helpers
    def grab_frame(self, lavfi_source, out_path, height=270, hw=True, timeout=12):
        """Save one frame of a capture source as a JPEG. Returns the source's (width, height) or None."""
        vf = ("hwdownload,format=bgra," if hw else "") + f"scale=-2:{height}"
        cmd = [self.path, "-hide_banner", "-loglevel", "info", "-y", "-f", "lavfi", "-i", lavfi_source,
               "-frames:v", "1", "-vf", vf, "-q:v", "4", str(out_path)]
        try:
            r = run(cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        err = r.stderr.decode(errors="ignore")
        if r.returncode != 0 or not Path(out_path).exists():
            log.info("grab failed for %s: %s", lavfi_source, err[-300:])
            return None
        m = re.search(r"Input #0.*?Video: .*?(\d{2,5})x(\d{2,5})", err, re.S)
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    def probe(self, path):
        """Duration, size, fps and audio tracks of a video file."""
        tool = self.probe_path
        if not tool:
            return {}
        r = run([tool, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                timeout=20)
        data = json.loads(r.stdout or b"{}")
        out = {"duration": float(data.get("format", {}).get("duration") or 0), "audio": []}
        for s in data.get("streams", []):
            if s.get("codec_type") == "video" and "width" not in out:
                out["width"], out["height"] = s.get("width"), s.get("height")
                num, _, den = (s.get("avg_frame_rate") or "0/1").partition("/")
                try:
                    out["fps"] = round(float(num) / float(den or 1), 2)
                except (ValueError, ZeroDivisionError):
                    out["fps"] = 0
            elif s.get("codec_type") == "audio":
                tags = s.get("tags", {})
                out["audio"].append({"index": len(out["audio"]),
                                     "title": tags.get("title") or tags.get("handler_name") or ""})
        return out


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
