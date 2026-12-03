"""Exporting an edit: cut/trim pieces, per-track volume and muted ranges, text, vertical crop.

The editor UI sends a project like:
{
  "clip_id": "...",
  "segments": [[0, 4.2], [6.1, 20]],          # parts to keep, in clip time
  "tracks": [{"index": 0, "volume": 1.0, "muted": false, "mutes": [[2, 3.5]]}, ...],
  "texts": [{"text": "GG", "start": 1, "end": 3, "pos": "bottom", "size": 8, "font": "bold"}],
  "export": {"resolution": "1080", "quality": "high", "fps": "source", "aspect": "original",
             "crop_x": 0.5, "audio": "mix", "title": "My edit"}
}
"""

import logging
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from . import ffmpeg_tools
from .util import IS_WIN, no_window, safe_name, unique_path

log = logging.getLogger("editor")

EXPORT_MBPS = {"low": 6, "medium": 12, "high": 20, "max": 40}
FONTS = {
    "bold": ["C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "impact": ["C:/Windows/Fonts/impact.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "clean": ["C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}


def _ranges_expr(ranges):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)


def to_output_time(t, segments):
    """Where clip time t lands in the exported video (after cut pieces are removed)."""
    out = 0.0
    for a, b in segments:
        if t < a:
            return out
        if t <= b:
            return out + (t - a)
        out += b - a
    return out


def build(ff, src, info, project, workdir, encoder):
    """Return (ffmpeg command, output duration in seconds)."""
    dur = float(info.get("duration") or 0)
    segs = []
    for a, b in project.get("segments") or [[0, dur]]:
        a, b = max(0.0, float(a)), min(dur, float(b))
        if b - a >= 0.05:
            segs.append((a, b))
    segs.sort()
    if not segs:
        raise ValueError("Nothing left to export - every part is cut out")
    out_dur = sum(b - a for a, b in segs)
    n = len(segs)
    ex = project.get("export", {})
    g = []  # filter graph lines

    # ----- video pieces
    if n == 1:
        g.append(f"[0:v]trim=start={segs[0][0]:.3f}:end={segs[0][1]:.3f},setpts=PTS-STARTPTS[v0]")
    else:
        g.append(f"[0:v]split={n}" + "".join(f"[vs{i}]" for i in range(n)))
        for i, (a, b) in enumerate(segs):
            g.append(f"[vs{i}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]")

    # ----- audio tracks: volume, muted ranges, then the same pieces
    n_audio = len(info.get("audio", []))
    settings = {t["index"]: t for t in project.get("tracks", [])}
    active = []
    for k in range(n_audio):
        t = settings.get(k, {})
        vol = float(t.get("volume", 1.0))
        if t.get("muted") or vol <= 0.001:
            continue
        chain = f"[0:a:{k}]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={dur:.3f}"
        if abs(vol - 1) > 0.001:
            chain += f",volume={vol:.3f}"
        mutes = [(float(a), float(b)) for a, b in t.get("mutes", []) if float(b) > float(a)]
        if mutes:
            chain += f",volume=0:enable='{_ranges_expr(mutes)}'"
        if n == 1:
            g.append(f"{chain},atrim=start={segs[0][0]:.3f}:end={segs[0][1]:.3f},asetpts=PTS-STARTPTS[a{k}_0]")
        else:
            g.append(chain + f",asplit={n}" + "".join(f"[as{k}_{i}]" for i in range(n)))
            for i, (a, b) in enumerate(segs):
                g.append(f"[as{k}_{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{k}_{i}]")
        active.append(k)

    # ----- join the pieces
    m = len(active)
    joined = "".join(f"[v{i}]" + "".join(f"[a{k}_{i}]" for k in active) for i in range(n))
    g.append(f"{joined}concat=n={n}:v=1:a={m}[vcat]" + "".join(f"[ac{k}]" for k in active))

    # ----- picture: vertical crop, size, fps, text
    w, h = int(info.get("width") or 1920), int(info.get("height") or 1080)
    post = []
    res = str(ex.get("resolution", "source"))
    target_h = int(res) if res.isdigit() else None
    if ex.get("aspect") == "vertical":
        cx = min(max(float(ex.get("crop_x", 0.5)), 0), 1)
        cw = int(h * 9 / 16) // 2 * 2
        post.append(f"crop={cw}:{h // 2 * 2}:{int((w - cw) * cx)}:0")
        w, h = cw, h // 2 * 2
        if target_h:  # vertical "1080" means 1080x1920
            th = int(target_h * 16 / 9) // 2 * 2
            post.append(f"scale={target_h // 2 * 2}:{th}:flags=lanczos")
            w, h = target_h // 2 * 2, th
    elif target_h and target_h < h:
        nw = int(w * target_h / h) // 2 * 2
        post.append(f"scale={nw}:{target_h}:flags=lanczos")
        w, h = nw, target_h
    fps = str(ex.get("fps", "source"))
    if fps.isdigit():
        post.append(f"fps={fps}")
    for i, t in enumerate(project.get("texts", [])):
        text = str(t.get("text", "")).strip()
        if not text:
            continue
        (workdir / f"text{i}.txt").write_text(text, encoding="utf-8")
        font = next((f for f in FONTS.get(t.get("font"), FONTS["bold"]) if Path(f).exists()), None)
        if font:
            shutil.copy(font, workdir / f"font{i}.ttf")
        size = int(min(w, h) * float(t.get("size", 8)) / 100)
        longest = max(len(line) for line in text.splitlines())
        size = max(8, min(size, int(0.92 * w / (0.58 * max(longest, 1)))))  # shrink to fit the width
        y = {"top": "h*0.07", "center": "(h-text_h)/2", "bottom": "h*0.88-text_h"}.get(t.get("pos"), "h*0.88-text_h")
        a, b = to_output_time(float(t.get("start", 0)), segs), to_output_time(float(t.get("end", out_dur)), segs)
        color = str(t.get("color", "white")).lstrip("#")
        color = f"0x{color}" if len(color) == 6 else "white"
        post.append(
            (f"drawtext=fontfile=font{i}.ttf:" if font else "drawtext=")
            + f"textfile=text{i}.txt:expansion=none:fontsize={size}:fontcolor={color}"
            + f":borderw={max(2, size // 14)}:bordercolor=black@0.85:x=(w-text_w)/2:y={y}"
            + f":enable='between(t,{a:.3f},{b:.3f})'")
    post.append("format=nv12")
    g.append("[vcat]" + ",".join(post) + "[vout]")

    # ----- audio out: one mixed track (best for sharing) or keep tracks separate
    maps = ["-map", "[vout]"]
    meta = []
    names = project.get("track_names") or []
    if m and ex.get("audio", "mix") == "mix":
        if m == 1:
            maps += ["-map", f"[ac{active[0]}]"]
        else:
            g.append("".join(f"[ac{k}]" for k in active) + f"amix=inputs={m}:normalize=0:duration=longest[aout]")
            maps += ["-map", "[aout]"]
    else:
        for j, k in enumerate(active):
            maps += ["-map", f"[ac{k}]"]
            if k < len(names):
                meta += [f"-metadata:s:a:{j}", f"title={names[k]}"]

    (workdir / "graph.txt").write_text(";\n".join(g), encoding="utf-8")  # kept for debugging
    mbps = EXPORT_MBPS.get(ex.get("quality", "high"), 20)
    cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-filter_complex", ";".join(g), *maps,
           *ffmpeg_tools.ENCODERS[encoder]["codec"], "-b:v", f"{mbps}M", "-maxrate", f"{mbps * 3 // 2}M",
           "-bufsize", f"{mbps * 2}M", "-c:a", "aac", "-b:a", "192k", *meta,
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats"]
    return cmd, out_dur


class Exporter:
    def __init__(self, app):
        self.app = app
        self.jobs = {}

    def start(self, project):
        lib, ff = self.app.library, self.app.ff
        eid = project["clip_id"]
        entry = lib.get(eid)
        src = lib.path(eid)
        info = ff.probe(src)
        job = {"id": uuid.uuid4().hex[:8], "clip_id": eid, "progress": 0.0, "state": "running",
               "error": None, "entry": None}
        self.jobs[job["id"]] = job
        threading.Thread(target=self._run, args=(job, project, src, info, entry), daemon=True).start()
        return dict(job)

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if job and job.get("proc") and job["proc"].poll() is None:
            job["state"] = "cancelled"
            job["proc"].terminate()

    def _encoder_for_files(self):
        # Exports read from a file, so any working encoder can take normal (CPU) frames.
        key, _ = self.app.ff.pick_encoder(self.app.settings["encoder"])
        return key

    def _run(self, job, project, src, info, entry):
        workdir = Path(tempfile.mkdtemp(prefix="clipper_export_"))
        title = (project.get("export", {}).get("title") or f"{entry['title']} edit").strip()
        out = unique_path(src.parent / f"{safe_name(title)}.mp4")
        try:
            encoder = self._encoder_for_files()
            for attempt in (encoder, "x264"):
                cmd, out_dur = build(self.app.ff, src, info, project, workdir, attempt)
                log.info("export: %s", " ".join(cmd + [str(out)]))
                proc = subprocess.Popen(cmd + [str(out)], cwd=workdir, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, **no_window())
                job["proc"] = proc
                errors = []
                threading.Thread(target=lambda: errors.append(proc.stderr.read()), daemon=True).start()
                for line in proc.stdout:
                    line = line.decode(errors="ignore").strip()
                    if line.startswith("out_time_us=") and line[12:].lstrip("-").isdigit():
                        job["progress"] = min(0.99, max(0.0, int(line[12:]) / 1e6 / max(out_dur, 0.01)))
                        self.app.emit("export", self._public(job))
                proc.wait()
                if job["state"] == "cancelled":
                    out.unlink(missing_ok=True)
                    break
                if proc.returncode == 0:
                    job["entry"] = self.app.library.add(out, title=title, game=entry["game"], kind="edit",
                                                        parent=entry["id"], tracks=["Mixed audio"]
                                                        if project.get("export", {}).get("audio", "mix") == "mix"
                                                        else [t for t in entry.get("tracks", [])])
                    job["state"], job["progress"] = "done", 1.0
                    break
                err = b"".join(e or b"" for e in errors).decode(errors="ignore").strip()
                log.error("export with %s failed: %s", attempt, err[-2000:])
                if attempt == "x264" or encoder == "x264":
                    job["state"], job["error"] = "error", err.splitlines()[-1] if err else "Export failed"
                    break
                job["progress"] = 0.0  # GPU encoder refused; retry on the CPU
        except Exception as e:
            log.exception("export")
            job["state"], job["error"] = "error", str(e)
        finally:
            job.pop("proc", None)
            shutil.rmtree(workdir, ignore_errors=True)
            self.app.emit("export", self._public(job))

    @staticmethod
    def _public(job):
        return {k: v for k, v in job.items() if k != "proc"}
