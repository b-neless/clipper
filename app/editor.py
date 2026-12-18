"""Exports: edits, quick trims and montages, run one at a time from a visible queue.

An edit project (sent by the editor UI) looks like:
{
  "clip_id": "...",
  "segments": [{"a": 0, "b": 4.2, "speed": 1, "tr": {"id": "whip", "dur": 0.4, "params": {...}}},
               {"a": 6.1, "b": 20, "speed": 0.5}],   # clip time; "tr" = transition into the next segment
  "tracks": [{"index": 0, "volume": 1.0, "muted": false, "mutes": [[2, 3.5]]}, ...],
  "texts": [{"text": "GG", "start": 1, "end": 3, "pos": "bottom", "size": 8, "font": "impact", "color": "#fff"}],
  "overlays": [{"asset": "images/x.gif", "start": 1, "end": 4, "x": 0.5, "y": 0.5, "w": 0.3}],
  "sfx": [{"asset": "originals/Whoosh.wav", "start": 2.0, "volume": 1}],
  "export": {"format": "mp4", "codec": "h264", "resolution": "1080", "quality": "high", "fps": "source",
             "aspect": "original", "crop_x": 0.5, "crop_y": 0.5, "audio": "mix", "target_mb": 0,
             "fade_in": 0, "fade_out": 0, "color": {"preset": "none", "brightness": 0, "contrast": 1, "saturation": 1},
             "title": "My edit"}
}
All times are clip times; the server maps them through cuts and speed changes.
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

from . import animations, colour, effects, ffmpeg_tools, keyframes, textrender, transitions  # animations registers its formulas
from .util import no_window, safe_name, unique_path

log = logging.getLogger("editor")

EXPORT_MBPS = {"low": 6, "medium": 12, "high": 20, "max": 40}  # at 1080p; scaled by the picture's area
AUDIO_ONLY = {"mp3", "m4a", "wav", "flac"}
VIDEO_FORMATS = {"mp4": ("h264", "hevc", "av1"), "mov": ("h264", "hevc", "prores"), "mkv": ("h264", "hevc", "av1", "vp9"),
                 "webm": ("vp9", "av1"), "gif": ()}
AUDIO_KBPS = {"mp3": 192, "m4a": 192}


def video_mbps(ex, w, h):
    """The average video bitrate an export aims for: a custom value, or the quality preset scaled to the frame size."""
    if ex.get("quality") == "custom":
        try:
            return min(max(float(ex.get("mbps") or 20), 0.5), 200.0)
        except (TypeError, ValueError):
            return 20.0
    area = min(max((w or 1920) * (h or 1080) / (1920 * 1080), 0.4), 4.0)
    return round(EXPORT_MBPS.get(ex.get("quality", "high"), 20) * area, 1)


def audio_args(ex, fmt):
    """Sample rate and channel options shared by every format that has sound."""
    out = []
    rate = str(ex.get("audio_rate") or "")
    if rate in ("44100", "48000"):
        out += ["-ar", rate]
    if ex.get("channels") == "mono":
        out += ["-ac", "1"]
    return out


def audio_kbps(ex, default):
    try:
        k = int(ex.get("audio_kbps") or 0)
    except (TypeError, ValueError):
        k = 0
    return k if k in (96, 128, 160, 192, 256, 320) else default
FONTS = {
    "bold": ["C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "impact": ["C:/Windows/Fonts/impact.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "clean": ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "serif": ["C:/Windows/Fonts/georgiab.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"],
}
# Frame shapes (width, height). The first three keys are from older projects.
ASPECTS = {"vertical": (9, 16), "square": (1, 1), "portrait": (4, 5),
           "16:9": (16, 9), "4:3": (4, 3), "2.35:1": (2.35, 1), "2:1": (2, 1), "1.85:1": (1.85, 1), "9:16": (9, 16),
           "3:4": (3, 4), "5.8in": (1125, 2436), "1:1": (1, 1), "4:5": (4, 5), "5:4": (5, 4), "3:2": (3, 2), "2:3": (2, 3), "21:9": (21, 9),
           "32:9": (32, 9), "2.39:1": (2.39, 1), "2.40:1": (2.4, 1)}


def _segments(project, dur):
    """[(a, b, speed)] in clip-time order, and the transition (or None) after each one."""
    items = []
    for s in project.get("segments") or [[0, dur]]:
        tr = None
        flip, anim = "", None
        if isinstance(s, dict):
            a, b, sp, tr, flip = s.get("a", 0), s.get("b", dur), s.get("speed", 1), s.get("tr"), str(s.get("flip") or "")
            anim = _clean_anim(s.get("anim"))
        else:
            a, b, sp = s[0], s[1], (s[2] if len(s) > 2 else 1)
        a, b = max(0.0, float(a)), min(dur, float(b))
        sp = min(max(float(sp or 1), 0.25), 4.0)
        if b - a >= 0.05:
            fl = flip_filters(flip)
            if isinstance(s, dict) and s.get("rev"):  # play this part backwards (buffers and reverses after the trim)
                fl = (fl + "," if fl else "") + "reverse"
            items.append(((a, b, sp), tr if isinstance(tr, dict) else None, fl, anim))
    # Keep the editor's given order: it sends segments in output order (keptSegs), which the preview plays in the same
    # order. For an un-reordered project that order is already source-ascending, so this changes nothing; when parts are
    # reordered it is what keeps the export matching the preview. (Do NOT re-sort by source time here.)
    if not items:
        raise ValueError("Nothing left to export - every part is cut out")
    return [x[0] for x in items], [x[1] for x in items], [x[2] for x in items], [x[3] for x in items]


def _clean_anim(an):
    """{'in': {id, dur, params}, 'out': {...}, 'combo': {id, params}} with unknown ids dropped; a combo replaces in/out."""
    if not isinstance(an, dict):
        return None
    out = {}
    for kind in ("in", "out", "combo"):
        x = an.get(kind)
        item = transitions.BY_ID.get(x.get("id")) if isinstance(x, dict) else None
        if item and item.get("kind") == kind:
            dur = item["duration"]
            out[kind] = {"id": item["id"], "params": transitions.clean_params(item["id"], x.get("params") or {}),
                         "dur": min(max(float(x.get("dur") or dur["default"]), dur["min"]), dur["max"])}
    if "combo" in out:
        out = {"combo": out["combo"]}
    return out or None


def flip_filters(flip):
    """'h' mirrors a part, 'v' turns it upside down (both: rotated half a turn). Applied before the frame's crop."""
    return ",".join(f for k, f in (("h", "hflip"), ("v", "vflip")) if k in (flip or ""))


def frame_shape(ex):
    """(width, height) of the frame's shape, or None to keep the clip's own shape."""
    aspect = ex.get("aspect", "original")
    if aspect == "custom":
        try:
            cw, ch = float(ex.get("custom_w") or 0), float(ex.get("custom_h") or 0)
        except (TypeError, ValueError):
            return None
        return (cw, ch) if cw >= 16 and ch >= 16 else None
    return ASPECTS.get(aspect)


def _geometry(info, ex):
    """Filters that give the export its frame (crop to fill it, or fit the picture over a background) and size.

    Returns (filters, w, h). Filters may contain '@', which callers replace with a unique label prefix."""
    w, h = int(info.get("width") or 1920), int(info.get("height") or 1080)
    res = str(ex.get("resolution", "source"))
    target_h = int(res) if res.isdigit() else None
    out = []
    shape = frame_shape(ex)
    if shape:
        rw, rh = shape
        if ex.get("fit") == "fit":  # the whole picture, with a background around it
            if w * rh > h * rw:  # the frame is taller than the picture
                cw, ch = w // 2 * 2, round(w * rh / rw / 2) * 2
            else:
                cw, ch = round(h * rw / rh / 2) * 2, h // 2 * 2
        elif w * rh > h * rw:  # fill: the picture is wider, crop its sides
            cw, ch = int(h * rw / rh) // 2 * 2, h // 2 * 2
        else:
            cw, ch = w // 2 * 2, int(w * rh / rw) // 2 * 2
        if ex.get("aspect") == "custom":  # exact pixel size
            nw, nh = int(rw) // 2 * 2, int(rh) // 2 * 2
        elif target_h:  # "1080" means the short side for vertical/portrait/square
            short = min(target_h, min(cw, ch)) // 2 * 2
            if short == min(cw, ch):  # already that size: keep the frame's own pixels
                nw, nh = cw, ch
            elif cw <= ch:
                nw, nh = short, round(short * ch / cw / 2) * 2
            else:
                nh, nw = short, round(short * cw / ch / 2) * 2
        else:
            nw, nh = cw, ch
        if ex.get("fit") == "fit":
            color = str(ex.get("bg_color") or "#000000").lstrip("#")
            color = color if len(color) == 6 else "000000"
            fg = f"scale={nw}:{nh}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1"
            if ex.get("bg", "blur") == "blur":
                sw, sh = max(16, nw // 8 // 2 * 2), max(16, nh // 8 // 2 * 2)
                out.append(f"split=2[@a][@b];[@a]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},"
                           f"gblur=sigma=5,eq=brightness=-0.06:saturation=1.1,scale={nw}:{nh},setsar=1[@bg];[@b]{fg}[@fg];"
                           f"[@bg][@fg]overlay=(W-w)/2:(H-h)/2")
            else:
                out.append(f"{fg},pad={nw}:{nh}:(ow-iw)/2:(oh-ih)/2:color=0x{color}")
        else:
            cx = min(max(float(ex.get("crop_x", 0.5)), 0), 1)
            cy = min(max(float(ex.get("crop_y", 0.5)), 0), 1)
            out.append(f"crop={cw}:{ch}:{int((w - cw) * cx)}:{int((h - ch) * cy)}")
            if (nw, nh) != (cw, ch):
                out.append(f"scale={nw}:{nh}:flags=lanczos")
        w, h = nw, nh
    elif target_h and target_h < h:
        nw = int(w * target_h / h) // 2 * 2
        out.append(f"scale={nw}:{target_h}:flags=lanczos")
        w, h = nw, target_h
    return out, w, h


def _fps(info, ex):
    fps = str(ex.get("fps", "source"))
    if fps.isdigit():
        return float(fps)
    return float(info.get("fps") or 60) or 60.0


def transition_plan(info, project):
    """The transitions this export will render (see transitions.plan), with what's needed to render them."""
    dur = float(info.get("duration") or 0)
    segs, trs, flips, _ = _segments(project, dur)
    ex = project.get("export", {})
    fps = _fps(info, ex)
    if ex.get("format") in AUDIO_ONLY or transitions.np is None:
        return segs, flips, [], fps
    return segs, flips, transitions.plan(segs, trs, dur, fps), fps


def effect_intervals(info, project):
    """The edit's effects as disjoint stretches of output frames: [(f0, f1, [(effect id, params, e0, e1)])], where
    e0..e1 is each effect's whole stretch in frames (for its progress) and params include its length in seconds."""
    dur = float(info.get("duration") or 0)
    segs, _, _, _ = _segments(project, dur)
    _, _, _, fps = transition_plan(info, project)
    if project.get("export", {}).get("format") in AUDIO_ONLY or transitions.np is None:
        return [], fps
    fx = []
    for e in project.get("effects") or []:
        item = transitions.BY_ID.get(e.get("effect"))
        if not item or item.get("kind") != "effect":
            continue
        a = to_output_time(float(e.get("start", 0)), segs)
        b = to_output_time(float(e.get("end", 0)), segs)
        f0, f1 = int(round(a * fps)), int(round(b * fps))
        if f1 - f0 >= 2:
            params = transitions.clean_params(item["id"], e.get("params") or {})
            params["len"] = (f1 - f0) / fps
            pk = []  # keyframed params, as (progress 0..1 within the effect, cleaned params)
            for kf in e.get("pk") or []:
                kfr = int(round(to_output_time(float(kf.get("t", 0)), segs) * fps))
                prog = (kfr - f0) / (f1 - f0) if f1 > f0 else 0.0
                pk.append((min(max(prog, 0.0), 1.0), transitions.clean_params(item["id"], kf.get("params") or {})))
            pk.sort(key=lambda x: x[0])
            fx.append((f0, f1, item["id"], params, pk, e.get("mask") or None))
    cuts = sorted({f for f0, f1, *_ in fx for f in (f0, f1)})
    out = []
    for f0, f1 in zip(cuts, cuts[1:]):
        live = [(i, p_, e0, e1, pk, mask) for e0, e1, i, p_, pk, mask in fx if e0 < f1 and e1 > f0]
        if live:
            out.append((f0, f1, live))
    return out, fps


def fx_file(workdir, k):
    return Path(workdir) / f"fx{k}.mkv"


def _anim_at(windows, T, a):
    """(animation id, progress, seconds since the text started, loop speed) at output time T, from _text_windows()."""
    for w0, w1, aid, spd in windows:
        if w0 <= T < w1:
            return aid, (T - w0) / max(w1 - w0, 1e-6), T - a, spd
    return None, 0.0, T - a, 1.5


def _text_windows(t, a, b):
    """A text's animated stretches in output seconds [(start, end, animation id, loop speed)] and the enable expression
    for the still text in between ('' if none). Same windows as taAt() in the editor."""
    from . import textanim
    an = t.get("anim") if isinstance(t.get("anim"), dict) else {}
    ok = lambda kind: isinstance(an.get(kind), dict) and an[kind].get("id") in textanim.BY_ID \
        and textanim.BY_ID[an[kind]["id"]]["kind"] == kind
    length = b - a
    if length <= 0:
        return [], ""
    if ok("loop"):
        sp = float(an["loop"].get("speed") or textanim.BY_ID[an["loop"]["id"]]["speed"]["default"])
        return [(a, b, an["loop"]["id"], sp)], ""
    din = min(float(an["in"].get("dur") or 0.6), length / 2 if ok("out") else length) if ok("in") else 0.0
    dout = min(float(an["out"].get("dur") or 0.6), length - din) if ok("out") else 0.0
    wins = ([(a, a + din, an["in"]["id"], 1.5)] if din > 0 else []) + ([(b - dout, b, an["out"]["id"], 1.5)] if dout > 0 else [])
    s0, s1 = a + din, b - dout
    return wins, (f"between(t,{s0:.4f},{s1 - 0.0005:.4f})" if s1 - s0 > 0.001 else "")


def anim_plan(info, project):
    """The animation clips this export will render: for each animated part, which frames of it, from where in the source.

    A part's animation covers the frames its transitions don't (the half of each neighbouring transition that sits on
    this part); a transition on a cut takes the place of the In or Out animation at that cut. Frame k of an animation
    is drawn at progress k/n, which is what the editor shows at that frame's time."""
    dur = float(info.get("duration") or 0)
    segs, _, flips, anims = _segments(project, dur)
    _, _, plan, fps = transition_plan(info, project)
    if project.get("export", {}).get("format") in AUDIO_ONLY or transitions.np is None:
        return []
    after = {x["k"]: x for x in plan}
    out = []
    for i, ((a, b, sp), an) in enumerate(zip(segs, anims)):
        if not an:
            continue
        h_in = after[i - 1]["d"] / 2 if i - 1 in after else 0.0
        h_out = after[i]["d"] / 2 if i in after else 0.0
        n = int((b - a) / sp * fps - (h_in + h_out) * fps + 1e-6)
        if n < 2:
            continue
        start = a + h_in * sp
        if "combo" in an:
            x = an["combo"]
            out.append({"k": i, "kind": "combo", "id": x["id"], "params": x["params"], "frames": n, "start": start, "speed": sp,
                        "flip": flips[i], "offset": 0})
            continue
        # a transition on a cut replaces this part's In (or Out) animation at that cut
        has_in, has_out = "in" in an and i - 1 not in after, "out" in an and i not in after
        n_in = min(int(round(an["in"]["dur"] * fps)), n if not has_out else n // 2) if has_in else 0
        n_out = min(int(round(an["out"]["dur"] * fps)), n - n_in) if has_out else 0
        if n_in >= 2:
            out.append({"k": i, "kind": "in", "id": an["in"]["id"], "params": an["in"]["params"], "frames": n_in, "start": start,
                        "speed": sp, "flip": flips[i], "offset": 0})
        if n_out >= 2:
            out.append({"k": i, "kind": "out", "id": an["out"]["id"], "params": an["out"]["params"], "frames": n_out,
                        "start": start + (n - n_out) / fps * sp, "speed": sp, "flip": flips[i], "offset": n - n_out})
    return out


def anim_file(workdir, k, kind):
    return Path(workdir) / f"anim{k}_{kind}.mkv"


def transition_file(workdir, k):
    return Path(workdir) / f"transition{k}.mkv"


def volume_expr(vk):
    """An FFmpeg volume expression (piecewise linear in source time t) from [{t, v}] keyframes, or None."""
    pts = sorted(({"t": float(k.get("t", 0)), "v": max(0.0, float(k.get("v", 1)))} for k in (vk or []) if isinstance(k, dict)), key=lambda x: x["t"])
    if not pts:
        return None
    if len(pts) == 1:
        return f"{pts[0]['v']:.4f}"
    expr = f"{pts[-1]['v']:.4f}"
    for i in range(len(pts) - 1, 0, -1):
        a, b = pts[i - 1], pts[i]
        slope = (b["v"] - a["v"]) / (b["t"] - a["t"]) if b["t"] > a["t"] else 0.0
        expr = f"if(lt(t,{b['t']:.4f}),({a['v']:.4f}+({slope:.5f})*(t-{a['t']:.4f})),{expr})"
    return f"if(lt(t,{pts[0]['t']:.4f}),{pts[0]['v']:.4f},{expr})"


def _ts(seconds, vtt=False):
    seconds = max(0.0, seconds)
    h = int(seconds // 3600); m = int((seconds % 3600) // 60); sec = seconds % 60
    sep = "." if vtt else ","
    return f"{h:02d}:{m:02d}:{sec:06.3f}".replace(".", sep)


def caption_cues(project, info):
    """Captions mapped to output time (after cuts and speed), in order, each clipped to the exported length."""
    dur = float(info.get("duration") or 0)
    segs, _, _, _ = _segments(project, dur)
    out_dur = sum((b - a) / sp for a, b, sp in segs)
    cues = []
    for c in project.get("captions") or []:
        text = str(c.get("text", "")).strip()
        if not text:
            continue
        a = max(0.0, min(to_output_time(float(c.get("start", 0)), segs), out_dur))
        b = max(0.0, min(to_output_time(float(c.get("end", 0)), segs), out_dur))
        if b - a > 0.05:
            cues.append((a, b, text))
    cues.sort()
    return cues


def captions_srt(cues):
    return "".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{text}\n\n" for i, (a, b, text) in enumerate(cues, 1))


def captions_vtt(cues):
    return "WEBVTT\n\n" + "".join(f"{_ts(a, True)} --> {_ts(b, True)}\n{text}\n\n" for a, b, text in cues)


def to_output_time(t, segs, src_dur=None):
    """Where clip time t lands in the exported video (after cuts and speed changes). With src_dur given, a time past the
    end of the footage (the editor lets text, images and sounds sit after the video, like CapCut) lands the same distance
    after the end of the video; without it such a time is held at the end (effects need a picture, so they stop there)."""
    if src_dur is not None and t > src_dur + 1e-9:
        return sum((b - a) / sp for a, b, sp in segs) + (t - src_dur)
    out = 0.0
    for a, b, sp in segs:
        if t < a:
            return out
        if t <= b:
            return out + (t - a) / sp
        out += (b - a) / sp
    return out


def _atempo(sp):
    parts = []
    while sp > 2.0:
        parts.append("atempo=2.0")
        sp /= 2.0
    while sp < 0.5:
        parts.append("atempo=0.5")
        sp /= 0.5
    if abs(sp - 1) > 1e-3:
        parts.append(f"atempo={sp:.4f}")
    return parts


def _ranges(ranges):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)


def build(ff, src, info, project, workdir, encoder, assets):
    """Return (ffmpeg args without the output path, output duration, file extension)."""
    # Unified overlay tracks (CapCut-style): texts and images share one stack of tracks. The picture is composited in a
    # single order that MUST match the editor's preview exactly (ui/js/editor.js computeOvZ / ovSorted): by track
    # ascending, then images before texts on the same track, then array order. Later composited = nearer the viewer.
    # A stable sort by track keeps an all-on-track-0 project byte-for-byte unchanged (images then texts, as before).
    project = dict(project)
    project["overlays"] = sorted(project.get("overlays") or [], key=lambda o: int(o.get("track", 0) or 0))
    project["texts"] = sorted(project.get("texts") or [], key=lambda t: int(t.get("track", 0) or 0))
    dur = float(info.get("duration") or 0)
    segs, flips, plan, fps_out = transition_plan(info, project)
    plan = [x for x in plan if transition_file(workdir, x["k"]).exists()]  # rendered ones only; others are cuts
    out_dur = sum((b - a) / sp for a, b, sp in segs)

    def tout(t):  # clip time -> output time, including the black after the video
        return to_output_time(t, segs, dur)
    # Text, images and sounds placed after the end of the video: the export carries on in black (and silence) until the
    # last one ends, exactly as the editor's preview plays past the video (ui/js/editor.js projectEnd). Hidden items don't count.
    ends = [tout(float(o.get("end", 0) or 0)) for o in (project.get("overlays") or []) + (project.get("texts") or []) if not o.get("hidden")]
    ends += [tout(float(f.get("start", 0) or 0) + float(f.get("dur", 0) or 0)) for f in project.get("sfx") or [] if not f.get("hidden")]
    tail = max(0.0, max(ends, default=0.0) - out_dur)
    tail = tail if tail > 0.02 else 0.0
    out_dur += tail
    n = len(segs)
    ex = project.get("export", {})
    fmt = ex.get("format", "mp4")
    fmt = fmt if fmt in AUDIO_ONLY or fmt in VIDEO_FORMATS else "mp4"
    audio_only = fmt in AUDIO_ONLY
    silent = fmt == "gif" or (ex.get("audio") == "none" and not audio_only)  # no sound in the file
    inputs = ["-i", str(src)]
    n_inputs = 1
    g = []
    geo, gw, gh = _geometry(info, ex)
    after = {x["k"]: x for x in plan}            # transition after segment k
    h_in = [after[i - 1]["d"] / 2 if i - 1 in after else 0.0 for i in range(n)]   # output seconds each part
    h_out = [after[i]["d"] / 2 if i in after else 0.0 for i in range(n)]          # hands to its transitions

    aplan = [x for x in anim_plan(info, project) if anim_file(workdir, x["k"], x["kind"]).exists()]
    anim_at = {}
    for x in aplan:
        anim_at.setdefault(x["k"], {})[x["kind"]] = x

    fxs = [] if project.get("export", {}).get("_base") else \
        [(k, x) for k, x in enumerate(effect_intervals(info, project)[0]) if fx_file(workdir, k).exists()]
    normed = bool(plan or aplan or fxs)  # parts normalised and joined one by one (transitions, animations or effects)

    # ---------------------------------------------------------------- video pieces
    if not audio_only and normed:
        # Each part keeps only what the transitions around it don't cover; the transitions are clips rendered
        # beforehand (transitions.render_clip), already at the export's shape and size.
        norm = f"fps={fps_out:g}" + "".join("," + f for f in geo) + ",setsar=1,format=yuv420p"  # '@' made unique below
        g.append(f"[0:v]split={n}" + "".join(f"[vs{i}]" for i in range(n)))
        order = []
        def add_clip(path, label):
            nonlocal n_inputs, inputs
            idx, n_inputs = n_inputs, n_inputs + 1
            inputs += ["-i", str(path)]
            g.append(f"[{idx}:v]setpts=PTS-STARTPTS,fps={fps_out:g},setsar=1,format=yuv420p[{label}]")
            order.append(f"[{label}]")
        for i, (a, b, sp) in enumerate(segs):
            fl = f"{flips[i]}," if flips[i] else ""
            an = anim_at.get(i, {})
            if "combo" in an:
                g.append(f"[vs{i}]nullsink")
                add_clip(anim_file(workdir, i, "combo"), f"an{i}c")
            else:
                if "in" in an:
                    add_clip(anim_file(workdir, i, "in"), f"an{i}i")
                ms = a + h_in[i] * sp + (an["in"]["frames"] / fps_out * sp if "in" in an else 0.0)
                me = b - h_out[i] * sp - (an["out"]["frames"] / fps_out * sp if "out" in an else 0.0)
                if "out" in an:  # the out clip starts where the frames run out; end the middle exactly there
                    me = an["out"]["start"]
                frames = int(round((me - ms) / sp * fps_out))
                if frames >= 1:  # an exact number of frames, so later parts land on the frames the preview shows
                    g.append(f"[vs{i}]trim=start={ms:.4f}:end={me + 3 * sp / fps_out:.4f},setpts=(PTS-STARTPTS)/{sp:.4f},{fl}"
                             f"{norm.replace('@', f'g{i}')},trim=end_frame={frames},setpts=PTS-STARTPTS[v{i}]")
                    order.append(f"[v{i}]")
                else:
                    g.append(f"[vs{i}]nullsink")
                if "out" in an:
                    add_clip(anim_file(workdir, i, "out"), f"an{i}o")
            if i in after:
                add_clip(transition_file(workdir, i), f"tv{i}")
        g.append("".join(order) + f"concat=n={len(order)}:v=1:a=0[vcat0]")
        if not fxs:
            g.append("[vcat0]null[vcat]")
        else:  # swap in the effect clips (rendered from a first pass of this same edit) frame for frame
            keeps, prev = [], 0
            for _k, (f0, f1, _live) in fxs:
                keeps.append((prev, f0))
                prev = f1
            keeps.append((prev, None))
            g.append(f"[vcat0]split={len(keeps)}" + "".join(f"[vk{j}]" for j in range(len(keeps))))
            seq = []
            for j, (s0, s1) in enumerate(keeps):
                if s1 is not None and s1 <= s0:
                    g.append(f"[vk{j}]nullsink")
                else:
                    g.append(f"[vk{j}]trim=start_frame={s0}" + (f":end_frame={s1}" if s1 is not None else "") + f",setpts=PTS-STARTPTS[vkt{j}]")
                    seq.append(f"[vkt{j}]")
                if j < len(fxs):
                    k = fxs[j][0]
                    idx, n_inputs = n_inputs, n_inputs + 1
                    inputs += ["-i", str(fx_file(workdir, k))]
                    g.append(f"[{idx}:v]setpts=PTS-STARTPTS,fps={fps_out:g},setsar=1,format=yuv420p[fxc{k}]")
                    seq.append(f"[fxc{k}]")
            g.append("".join(seq) + f"concat=n={len(seq)}:v=1:a=0[vcat]")
    elif not audio_only:
        if n == 1:
            a, b, sp = segs[0]
            g.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{sp:.4f}{',' + flips[0] if flips[0] else ''}[v0]")
        else:
            g.append(f"[0:v]split={n}" + "".join(f"[vs{i}]" for i in range(n)))
            for i, (a, b, sp) in enumerate(segs):
                g.append(f"[vs{i}]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{sp:.4f}{',' + flips[i] if flips[i] else ''}[v{i}]")

    # ---------------------------------------------------------------- audio pieces
    n_audio = 0 if silent else len(info.get("audio", []))
    settings = {t["index"]: t for t in project.get("tracks", [])}
    active = []
    for k in range(n_audio):
        t = settings.get(k, {})
        vol = float(t.get("volume", 1.0))
        if t.get("muted") or vol <= 0.001:
            continue
        chain = f"[0:a:{k}]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,apad=whole_dur={dur:.3f}"
        vexpr = volume_expr(t.get("vk"))
        if vexpr:
            chain += f",volume=eval=frame:volume='{vexpr}'"
        elif abs(vol - 1) > 0.001:
            chain += f",volume={vol:.3f}"
        mutes = [(float(a), float(b)) for a, b in t.get("mutes", []) if float(b) > float(a)]
        if mutes:
            chain += f",volume=0:enable='{_ranges(mutes)}'"
        labels = []
        if normed:
            g.append(chain + f",asplit={n}" + "".join(f"[as{k}_{i}]" for i in range(n)))
            for i, (a, b, sp) in enumerate(segs):
                g.append(",".join([f"[as{k}_{i}]atrim=start={a - h_in[i] * sp:.4f}:end={b + h_out[i] * sp:.4f},asetpts=PTS-STARTPTS",
                                   *_atempo(sp)]) + f"[a{k}_{i}]")
            acc = f"[a{k}_0]"
            if n == 1:
                g.append(f"{acc}anull[ac{k}]")
            for i in range(1, n):  # crossfade the sound over each transition, using the same handles
                lab = f"[a{k}_j{i}]" if i < n - 1 else f"[ac{k}]"
                if i - 1 in after:
                    g.append(f"{acc}[a{k}_{i}]acrossfade=d={after[i - 1]['d']:.4f}:c1=tri:c2=tri{lab}")
                else:
                    g.append(f"{acc}[a{k}_{i}]concat=n=2:v=0:a=1{lab}")
                acc = lab
        elif n == 1:
            a, b, sp = segs[0]
            g.append(",".join([f"{chain},atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS", *_atempo(sp)]) + f"[a{k}_0]")
        else:
            g.append(chain + f",asplit={n}" + "".join(f"[as{k}_{i}]" for i in range(n)))
            for i, (a, b, sp) in enumerate(segs):
                g.append(",".join([f"[as{k}_{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS", *_atempo(sp)])
                         + f"[a{k}_{i}]")
        active.append(k)
    m = len(active)

    # ---------------------------------------------------------------- join pieces
    if normed:
        pass  # video and each audio track were joined above
    elif audio_only:
        if m:
            joined = "".join("".join(f"[a{k}_{i}]" for k in active) for i in range(n))
            g.append(f"{joined}concat=n={n}:v=0:a={m}" + "".join(f"[ac{k}]" for k in active))
    else:
        joined = "".join(f"[v{i}]" + "".join(f"[a{k}_{i}]" for k in active) for i in range(n))
        g.append(f"{joined}concat=n={n}:v=1:a={m}[vcat]" + "".join(f"[ac{k}]" for k in active))

    # ---------------------------------------------------------------- picture
    w, h = gw, gh
    res = str(ex.get("resolution", "source"))
    target_h = int(res) if res.isdigit() else None
    fps = str(ex.get("fps", "source"))
    if not audio_only:
        post = [] if normed else list(geo)
        if fps.isdigit() and not normed:
            post.append(f"fps={fps}")
        color = ex.get("color") or {}
        if not colour.is_identity(color):  # the same table the editor shows the video through
            (workdir / "look.cube").write_text(colour.cube_text(colour.build(color)))
            post.append("format=rgb24,lut3d=file=look.cube:interp=trilinear")
        vin = "[vcat]"
        if tail:  # black after the video, before text and images go on, so they draw over it
            g.append(f"[vcat]tpad=stop_mode=add:stop_duration={tail:.3f}:color=black[vtail]")
            vin = "[vtail]"
        g.append(vin + (",".join(post).replace("@", "gp") if post else "null") + "[vb0]")
        base = "vb0"

        # image / GIF / meme overlay j, applied on top of `base`; returns the new base label (unchanged if the asset is
        # missing). Identical filters to before — only the call order changed, so it can be interleaved with texts.
        def emit_image(base, j, ov):
            nonlocal n_inputs, inputs
            try:
                path = assets.path(ov["asset"])
            except KeyError:
                return base
            a = tout(float(ov.get("start", 0)))
            b = tout(float(ov.get("end", out_dur)))
            ow = max(8, int(w * min(max(float(ov.get("w", 0.3)), 0.02), 2.0)) // 2 * 2)
            x, y = float(ov.get("x", 0.5)), float(ov.get("y", 0.5))
            rot = float(ov.get("rot", 0) or 0)
            flip = str(ov.get("flip") or "")
            flipf = "".join("," + f for k, f in (("h", "hflip"), ("v", "vflip")) if k in flip)
            turn = flipf + (f",rotate={math.radians(rot):.5f}:ow=rotw({math.radians(rot):.5f}):oh=roth({math.radians(rot):.5f}):c=none" if abs(rot) > 0.01 else "")
            windows, still = _text_windows(ov, a, b) if ov.get("anim") else ([], f"between(t,{a:.3f},{b:.3f})")
            anim_wins = windows
            if ov.get("keys"):
                windows, still = [(a, b, None, 1.5)], ""
            for wi, (w0, w1, anim_id, speed) in enumerate(windows):  # animated stretches: full-frame PNGs, like text
                n = max(1, int(round((w1 - w0) * fps_out)))
                d = workdir / f"ov{j}_{wi}"
                for f in range(n):
                    T_ = w0 + f / fps_out
                    aid, pp, ts, spd = _anim_at(anim_wins, T_, a) if anim_id is None else (anim_id, f / n, T_ - a, speed)
                    oo = keyframes.at(ov, float(ov.get("start", 0)) + (T_ - a)) if ov.get("keys") else ov
                    oww = max(8, int(w * min(max(float(oo.get("w", 0.3)), 0.02), 4.0)) // 2 * 2)
                    textrender.render_image_frame(path, oo, w, h, oww, aid, pp, ts, T_ - a, d / f"{f:04d}.png", speed=spd)
                idx2, n_inputs = n_inputs, n_inputs + 1
                inputs += ["-framerate", f"{fps_out:g}", "-i", str(d / "%04d.png")]
                g.append(f"[{idx2}:v]format=rgba,setpts=PTS-STARTPTS+{w0:.4f}/TB[ov{j}a{wi}]")
                g.append(f"[{base}][ov{j}a{wi}]overlay=x=0:y=0:enable='between(t,{w0:.4f},{w1 - 0.5 / fps_out:.4f})':eof_action=pass[vb{j + 1}a{wi}]")
                base = f"vb{j + 1}a{wi}"
            if still:  # the image itself (a looping input, ended by shortest=1)
                idx, n_inputs = n_inputs, n_inputs + 1
                inputs += (["-ignore_loop", "0"] if path.suffix.lower() == ".gif" else ["-loop", "1", "-framerate", "30"]) + ["-i", str(path)]
                fade = f",colorchannelmixer=aa={op:.4f}" if (op := min(max(float(ov.get("opacity", 1) if ov.get("opacity") is not None else 1), 0.0), 1.0)) < 0.999 else ""
                g.append(f"[{idx}:v]scale={ow}:-2,format=rgba{turn}{fade},setpts=PTS-STARTPTS+{a:.3f}/TB[ov{j}]")
                g.append(f"[{base}][ov{j}]overlay=x={x:.4f}*W-w/2:y={y:.4f}*H-h/2:enable='{still}'"
                         f":shortest=1:eof_action=pass[vb{j + 1}]")
            else:
                g.append(f"[{base}]null[vb{j + 1}]")
            return f"vb{j + 1}"

        n_ov = len(project.get("overlays", []))

        # text i, applied on top of `base`; returns the new base. Free/positioned or styled texts are drawn by Pillow
        # (matching the preview's CSS); legacy slot texts (and Pillow failures) use drawtext. Each is its own step so it
        # can sit between images in the unified z-order.
        def emit_text(base, i, t):
            nonlocal n_inputs, inputs
            text = str(t.get("text", "")).strip()
            if not text:
                return base
            font = next((f for f in FONTS.get(t.get("font"), FONTS["bold"]) if Path(f).exists()), None)
            if t.get("x") is not None:  # Pillow path: full-frame PNGs centred on (x, y), rotation and styles honoured
                size = textrender.render(t, w, h, font, workdir / f"text{i}.png")
                if size:
                    a, b = tout(float(t.get("start", 0))), tout(float(t.get("end", out_dur)))
                    x, y = float(t["x"]), float(t.get("y", 0.5))
                    k = n_ov + i + 1
                    windows, still = _text_windows(t, a, b)
                    anim_wins = windows
                    if t.get("keys"):  # keyframed: every frame of it is drawn, with any animation on top
                        windows, still = [(a, b, None, 1.5)], ""
                    for j, (w0, w1, anim_id, speed) in enumerate(windows):  # animated stretches: one full-frame PNG per frame
                        n = max(1, int(round((w1 - w0) * fps_out)))
                        d = workdir / f"text{i}_{j}"
                        for f in range(n):
                            T_ = w0 + f / fps_out
                            aid, pp, ts, spd = _anim_at(anim_wins, T_, a) if anim_id is None else (anim_id, f / n, T_ - a, speed)
                            tt = keyframes.at(t, float(t.get("start", 0)) + (T_ - a)) if t.get("keys") else t
                            textrender.render_frame(tt, w, h, font, aid, pp, ts, d / f"{f:04d}.png", speed=spd)
                        idx, n_inputs = n_inputs, n_inputs + 1
                        inputs += ["-framerate", f"{fps_out:g}", "-i", str(d / "%04d.png")]
                        g.append(f"[{idx}:v]format=rgba,setpts=PTS-STARTPTS+{w0:.4f}/TB[tx{i}a{j}]")
                        g.append(f"[{base}][tx{i}a{j}]overlay=x=0:y=0:enable='between(t,{w0:.4f},{w1 - 0.5 / fps_out:.4f})'"
                                 f":eof_action=pass[vb{k}a{j}]")
                        base = f"vb{k}a{j}"
                    if still:
                        idx, n_inputs = n_inputs, n_inputs + 1
                        inputs += ["-loop", "1", "-framerate", "30", "-i", str(workdir / f"text{i}.png")]
                        g.append(f"[{idx}:v]format=rgba,setpts=PTS-STARTPTS+{a:.3f}/TB[tx{i}]")
                        g.append(f"[{base}][tx{i}]overlay=x={x:.4f}*W-w/2:y={y:.4f}*H-h/2:enable='{still}'"
                                 f":shortest=1:eof_action=pass[vb{k}]")
                        base = f"vb{k}"
                    return base
                # Pillow produced nothing: fall through to a positioned drawtext below
            if font:
                shutil.copy(font, workdir / f"font{i}.ttf")
            if t.get("x") is not None:  # no Pillow: same place, without rotation
                size = int(textrender.font_px(t, w, h))
                (workdir / f"text{i}.txt").write_text(str(t.get("text", "")), encoding="utf-8")
                a, b = tout(float(t.get("start", 0))), tout(float(t.get("end", out_dur)))
                color = str(t.get("color", "#ffffff")).lstrip("#")
                df = ((f"drawtext=fontfile=font{i}.ttf:" if font else "drawtext=")
                      + f"textfile=text{i}.txt:expansion=none:fontsize={size}:fontcolor={'0x' + color if len(color) == 6 else 'white'}"
                      + f":borderw={max(1, round(max(2, size / 14) / 2))}:bordercolor=black@0.85"
                      + f":x={float(t['x']):.4f}*w-text_w/2:y={float(t.get('y', 0.5)):.4f}*h-text_h/2"
                      + f":enable='between(t,{a:.3f},{b:.3f})'")
            else:
                (workdir / f"text{i}.txt").write_text(text, encoding="utf-8")
                size = int(min(w, h) * float(t.get("size", 8)) / 100)
                longest = max(len(line) for line in text.splitlines())
                size = max(8, min(size, int(0.92 * w / (0.58 * max(longest, 1)))))
                y = {"top": "h*0.07", "center": "(h-text_h)/2", "bottom": "h*0.88-text_h"}.get(t.get("pos"), "h*0.88-text_h")
                a, b = tout(float(t.get("start", 0))), tout(float(t.get("end", out_dur)))
                color = str(t.get("color", "#ffffff")).lstrip("#")
                color = f"0x{color}" if len(color) == 6 else "white"
                box = ":box=1:boxcolor=black@0.55:boxborderw={}".format(max(4, size // 4)) if t.get("background") else ""
                df = ((f"drawtext=fontfile=font{i}.ttf:" if font else "drawtext=")
                      + f"textfile=text{i}.txt:expansion=none:fontsize={size}:fontcolor={color}"
                      + f":borderw={max(2, size // 14)}:bordercolor=black@0.85:x=(w-text_w)/2:y={y}{box}"
                      + f":enable='between(t,{a:.3f},{b:.3f})'")
            g.append(f"[{base}]{df}[vbt{i}]")
            return f"vbt{i}"

        # Composite images and texts in ONE unified order: track ascending, images before texts on the same track, then
        # array order. This is exactly the preview's ovSorted()/computeOvZ() order, so preview == export.
        overlay_order = sorted(
            [("img", j, ov) for j, ov in enumerate(project.get("overlays", []))]
            + [("text", i, t) for i, t in enumerate(project.get("texts", []))],
            key=lambda e: (int(e[2].get("track", 0) or 0), 0 if e[0] == "img" else 1, e[1]))
        for kind, idx, obj in overlay_order:
            base = emit_image(base, idx, obj) if kind == "img" else emit_text(base, idx, obj)

        post = []
        fi, fo = float(ex.get("fade_in", 0)), float(ex.get("fade_out", 0))
        if fi > 0:
            post.append(f"fade=t=in:st=0:d={min(fi, out_dur / 2):.2f}")
        if fo > 0:
            post.append(f"fade=t=out:st={max(0, out_dur - fo):.3f}:d={min(fo, out_dur / 2):.2f}")
        if fmt == "gif":
            gfps = int(fps) if fps.isdigit() else 15
            gw = min(w, target_h and int(w * min(target_h, h) / h) or 480) // 2 * 2
            post.append(f"fps={min(gfps, 24)},scale={gw}:-2:flags=lanczos,split[g1][g2];[g1]palettegen=stats_mode=diff[pal];"
                        f"[g2][pal]paletteuse=dither=bayer:bayer_scale=4")
        else:
            post.append("format=yuv420p")
        g.append(f"[{base}]" + ",".join(post) + "[vout]")

    # ---------------------------------------------------------------- sound effects
    sfx_labels = []
    for j, fx in enumerate(project.get("sfx", [])):
        if silent:
            break
        try:
            path = assets.path(fx["asset"])
        except KeyError:
            continue
        idx, n_inputs = n_inputs, n_inputs + 1
        inputs += ["-i", str(path)]
        delay = int(tout(float(fx.get("start", 0))) * 1000)
        vol = float(fx.get("volume", 1))
        fin, fout = float(fx.get("fade_in", 0) or 0), float(fx.get("fade_out", 0) or 0)
        sdur = float(fx.get("dur", 0) or 0)
        fade = ""
        if fin > 0:
            fade += f",afade=t=in:st=0:d={min(fin, sdur or fin):.3f}"
        if fout > 0 and sdur > 0:
            fade += f",afade=t=out:st={max(0.0, sdur - fout):.3f}:d={min(fout, sdur):.3f}"
        g.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.3f}{fade},adelay={delay}|{delay}[sfx{j}]")
        sfx_labels.append(f"[sfx{j}]")

    # ---------------------------------------------------------------- audio out
    maps = [] if audio_only else ["-map", "[vout]"]
    meta = []
    names = project.get("track_names") or []
    fi, fo = float(ex.get("fade_in", 0)), float(ex.get("fade_out", 0))

    def finish_audio(label, out_label):
        chain = []
        if fi > 0:
            chain.append(f"afade=t=in:st=0:d={min(fi, out_dur / 2):.2f}")
        if fo > 0:
            chain.append(f"afade=t=out:st={max(0, out_dur - fo):.3f}:d={min(fo, out_dur / 2):.2f}")
        g.append(f"{label}" + (",".join(chain) if chain else "anull") + f"[{out_label}]")

    if not silent and tail and active:  # silence under the black after the video, so sounds placed there still play
        for k in active:
            g.append(f"[ac{k}]apad=pad_dur={tail:.3f}[act{k}]")
    acl = (lambda k: f"[act{k}]") if (not silent and tail and active) else (lambda k: f"[ac{k}]")

    if not silent:
        if ex.get("audio", "mix") == "mix" or audio_only:
            parts = [acl(k) for k in active]
            if parts or sfx_labels:
                if not parts:
                    g.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={out_dur:.3f}[asil]")
                    parts = ["[asil]"]
                allp = parts + sfx_labels
                if len(allp) > 1:   # duration=first deadlocks FFmpeg 6.1 on some clips' timing; longest + trim is the same length
                    g.append("".join(allp) + f"amix=inputs={len(allp)}:normalize=0:duration=longest,atrim=duration={out_dur:.3f}[amix]")
                    finish_audio("[amix]", "aout")
                else:
                    finish_audio(allp[0], "aout")
                maps += ["-map", "[aout]"]
        else:
            for j, k in enumerate(active):
                finish_audio(acl(k), f"aout{j}")
                maps += ["-map", f"[aout{j}]"]
                if k < len(names):
                    meta += [f"-metadata:s:a:{j}", f"title={names[k]}"]
            if sfx_labels:
                g.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={out_dur:.3f}[sfxbase]")
                g.append("[sfxbase]" + "".join(sfx_labels) + f"amix=inputs={len(sfx_labels) + 1}:normalize=0:duration=longest,atrim=duration={out_dur:.3f}[sfxmix]")
                maps += ["-map", "[sfxmix]"]
                meta += [f"-metadata:s:a:{len(active)}", "title=Sound effects"]

    # ---------------------------------------------------------------- encoding
    if ex.get("_base"):  # first pass for effects: the joined picture only, lossless
        cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(g), "-map", "[vout]", "-an",
               *(["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"] if ff.has_encoder("libx264") else ["-c:v", "ffv1"]),
               "-progress", "pipe:1", "-nostats"]
        return cmd, out_dur, ".mkv"
    cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(g), *maps]
    has_sound = any(m_ == "-map" and v_ != "[vout]" for m_, v_ in zip(maps, maps[1:]))
    a_opts = audio_args(ex, fmt) if has_sound else []
    if audio_only:
        if fmt == "wav":
            cmd += ["-c:a", "pcm_s16le", *a_opts]
            ext = ".wav"
        elif fmt == "flac" and ff.has_encoder("flac"):
            cmd += ["-c:a", "flac", *a_opts]
            ext = ".flac"
        elif fmt == "mp3" and ff.has_encoder("libmp3lame"):
            cmd += ["-c:a", "libmp3lame", "-b:a", f"{audio_kbps(ex, 192)}k", *a_opts]
            ext = ".mp3"
        else:  # M4A (AAC), also the stand-in when this FFmpeg has no MP3 or FLAC encoder
            cmd += ["-c:a", "aac", "-b:a", f"{audio_kbps(ex, 192)}k", *a_opts, "-movflags", "+faststart"]
            ext = ".m4a"
    elif fmt == "gif":
        cmd += ["-loop", "0"]
        ext = ".gif"
    else:
        codecs = VIDEO_FORMATS[fmt]
        codec = ex.get("codec") if ex.get("codec") in codecs else codecs[0]
        mbps = video_mbps(ex, w, h)
        target = float(ex.get("target_mb") or 0)
        if target > 0:  # fit under a size limit (e.g. Discord's)
            kbps = max(150, int(target * 8 * 1024 * 0.94 / max(out_dur, 0.5) - 128))
        else:
            kbps = int(mbps * 1000)
        rate = ["-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * (1.15 if target > 0 else 1.5))}k", "-bufsize", f"{kbps * (1 if target > 0 else 2)}k"]
        if ex.get("hw") is False:
            encoder = "x264"
        if codec == "prores":
            cmd += ["-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0", "-pix_fmt", "yuv422p10le"]
        elif codec == "vp9":
            cmd += ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "6", "-row-mt", "1", *rate]
        else:
            vendor = encoder if ff.has_encoder(ffmpeg_tools.VENDORS[encoder][codec]) else "x264"
            if vendor == "x264" and codec == "av1":
                rate = ["-b:v", f"{kbps}k"]  # SVT-AV1 takes an average bitrate on its own
            cmd += [*ffmpeg_tools.codec_args(vendor, codec), *rate]
            if codec == "hevc" and fmt in ("mp4", "mov"):
                cmd += ["-tag:v", "hvc1"]
        if has_sound:
            if codec == "prores":
                cmd += ["-c:a", "pcm_s16le"]
            elif fmt == "webm" or codec == "vp9":
                cmd += ["-c:a", "libopus", "-b:a", f"{audio_kbps(ex, 128)}k"]
            else:
                cmd += ["-c:a", "aac", "-b:a", f"{audio_kbps(ex, 128 if target else 192)}k"]
            cmd += a_opts
        if fmt in ("mp4", "mov"):
            cmd += ["-movflags", "+faststart"]
        ext = "." + fmt
    cmd += [*meta, "-progress", "pipe:1", "-nostats"]
    (workdir / "graph.txt").write_text(";\n".join(g), encoding="utf-8")  # kept for debugging
    return cmd, out_dur, ext


def build_montage(ff, items, opts, encoder):
    """Join several clips into one video, oldest first, scaled to the same size."""
    first = items[0][1]
    res = str(opts.get("resolution", "1080"))
    th = int(res) if res.isdigit() else min(int(first.get("height") or 1080), 1080)
    tw = int((first.get("width") or 1920) * th / (first.get("height") or 1080)) // 2 * 2
    fps = int(opts.get("fps", 60)) if str(opts.get("fps", "60")).isdigit() else 60
    fade = float(opts.get("fade", 0.25))
    inputs, g, joined = [], [], ""
    total = 0.0
    for i, (path, info) in enumerate(items):
        d = float(info.get("duration") or 0)
        total += d
        inputs += ["-i", str(path)]
        vf = f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p"
        if fade > 0 and d > fade * 3:
            vf += f",fade=t=in:st=0:d={fade},fade=t=out:st={d - fade:.3f}:d={fade}"
        g.append(f"[{i}:v]{vf}[v{i}]")
        na = len(info.get("audio", []))
        if na:
            for k in range(na):  # line every track up with the picture before mixing
                g.append(f"[{i}:a:{k}]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo[m{i}_{k}]")
            mix = "".join(f"[m{i}_{k}]" for k in range(na))
            g.append(f"{mix}amix=inputs={na}:normalize=0,apad=whole_dur={d:.3f},atrim=duration={d:.3f}[a{i}]"
                     if na > 1 else f"{mix}apad=whole_dur={d:.3f},atrim=duration={d:.3f}[a{i}]")
        else:
            g.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.3f}[a{i}]")
        joined += f"[v{i}][a{i}]"
    g.append(f"{joined}concat=n={len(items)}:v=1:a=1[vout][aout]")
    mbps = EXPORT_MBPS.get(opts.get("quality", "high"), 20)
    cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(g),
           "-map", "[vout]", "-map", "[aout]", *ffmpeg_tools.codec_args(encoder, "h264"), "-b:v", f"{mbps}M",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats"]
    return cmd, total


class Exporter:
    """Runs exports one at a time (so they never fight a game for the GPU), with real progress."""

    def __init__(self, app):
        self.app = app
        self.jobs = {}
        self._queue = []
        self._cv = threading.Condition()
        threading.Thread(target=self._worker, daemon=True, name="exports").start()

    def _new_job(self, kind, title, **extra):
        job = {"id": uuid.uuid4().hex[:8], "kind": kind, "title": title, "progress": 0.0, "state": "queued",
               "error": None, "entry": None, "path": None, "eta": None, "created": time.time(), **extra}
        self.jobs[job["id"]] = job
        with self._cv:
            self._queue.append(job["id"])
            self._cv.notify()
        self.app.emit("export", self.public(job))
        return self.public(job)

    def start(self, project):
        entry = self.app.library.get(project["clip_id"])
        if not entry:
            raise KeyError("Clip not found")
        title = (project.get("export", {}).get("title") or f"{entry['title']} edit").strip()
        self.out_dir(project, self.app.library.path(entry["id"]))  # a missing folder fails now, not after rendering
        project = dict(project, **{k: [x for x in project.get(k) or [] if not x.get("hidden")]  # turned off in the editor
                                   for k in ("texts", "overlays", "sfx", "effects")})
        return self._new_job("edit", title, project=project, clip_id=entry["id"])

    def fast_trim(self, clip_id, a, b, title=None):
        entry = self.app.library.get(clip_id)
        return self._new_job("trim", title or f"{entry['title']} trim", clip_id=clip_id, a=float(a), b=float(b))

    def montage(self, ids, opts):
        entries = [self.app.library.get(i) for i in ids]
        entries = sorted((e for e in entries if e and e["kind"] != "screenshot"), key=lambda e: e["created"])
        if len(entries) < 2:
            raise ValueError("Pick at least two video clips to combine")
        title = opts.get("title") or f"{entries[0]['game']} montage {datetime.now():%Y-%m-%d}"
        return self._new_job("montage", title, ids=[e["id"] for e in entries], opts=opts)

    def batch(self, ids, export):
        jobs = []
        for eid in ids:
            e = self.app.library.get(eid)
            if e and e["kind"] != "screenshot":
                jobs.append(self.start({"clip_id": eid, "export": dict(export, title=f"{e['title']} ({export.get('label', 'export')})")}))
        return jobs

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if not job:
            return
        if job["state"] == "queued":
            job["state"] = "cancelled"
            self.app.emit("export", self.public(job))
        elif job["state"] == "running":  # rendering transitions/animations/effects checks this between frames
            job["state"] = "cancelled"
            if job.get("proc") and job["proc"].poll() is None:
                job["proc"].terminate()

    def list(self):
        return [self.public(j) for j in sorted(self.jobs.values(), key=lambda j: j["created"], reverse=True)][:50]

    @staticmethod
    def public(job):
        return {k: v for k, v in job.items() if k not in ("proc", "project")}

    # ------------------------------------------------------------------ worker
    def _worker(self):
        while True:
            with self._cv:
                while not self._queue:
                    self._cv.wait()
                job = self.jobs[self._queue.pop(0)]
            if job["state"] == "cancelled":
                continue
            job["state"] = "running"
            job["started"] = time.time()
            self.app.emit("export", self.public(job))
            try:
                getattr(self, f"_run_{job['kind']}")(job)
            except Exception as e:
                log.exception("export")
                job["state"], job["error"] = "error", str(e)
            job.pop("proc", None)
            if job["state"] == "done":
                self.app.sounds.play("export")
                self.app.library.add_export({"title": job["title"], "path": job["path"], "kind": job["kind"],
                                             "finished": datetime.now().isoformat(timespec="seconds"),
                                             "size": job.get("size"), "entry": job["entry"] and job["entry"]["id"]})
            elif job["state"] == "error":
                self.app.sounds.play("error")
            self.app.emit("export", self.public(job))

    def _run_ffmpeg(self, job, cmd, out, out_dur, cwd=None, p0=0.0, p1=1.0):
        proc = subprocess.Popen(cmd + [str(out)], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **no_window())
        job["proc"] = proc
        errors = []
        threading.Thread(target=lambda: errors.append(proc.stderr.read()), daemon=True).start()
        last_emit = 0
        for line in proc.stdout:
            line = line.decode(errors="ignore").strip()
            if line.startswith("out_time_us=") and line[12:].lstrip("-").isdigit():
                done = int(line[12:]) / 1e6
                job["progress"] = p0 + (p1 - p0) * min(0.99, max(0.0, done / max(out_dur, 0.01)))
                spent = time.time() - job["started"]
                if job["progress"] > 0.02:
                    job["eta"] = round(spent / job["progress"] - spent)
                if time.time() - last_emit > 0.25:
                    last_emit = time.time()
                    self.app.emit("export", self.public(job))
        proc.wait()
        return proc.returncode, b"".join(e or b"" for e in errors).decode(errors="ignore").strip()

    def _done(self, job, out, kind_entry, parent, tracks, expect=None):
        ff = self.app.ff
        is_audio = out.suffix in (".mp3", ".m4a", ".wav", ".flac")
        job["phase"] = "Checking the file"
        self.app.emit("export", self.public(job))
        if not out.exists() or (not is_audio and not ff.verify(out)):
            job["state"], job["error"] = "error", "The exported file didn't check out (empty or unreadable)."
            out.unlink(missing_ok=True)
            return
        job["path"] = str(out)
        job["size"] = out.stat().st_size
        job["result"] = self.describe(out)
        job.pop("phase", None)
        if not is_audio and self._in_library(out):
            game = self.app.library.get(parent)["game"] if parent else kind_entry
            job["entry"] = self.app.library.add(out, title=job["title"], game=game, kind="edit", parent=parent, tracks=tracks)
        job["state"], job["progress"] = "done", 1.0

    def _write_captions(self, job, out, project, info, ex):
        """Save .srt and/or .vtt next to the video when the export asked for a caption file."""
        want = ex.get("caption_file")  # "srt", "vtt", "both" or falsy
        if not want or not (project.get("captions")):
            return
        cues = caption_cues(project, info)
        if not cues:
            return
        made = []
        out = Path(out)
        try:
            if want in ("srt", "both"):
                p = out.with_suffix(".srt"); p.write_text(captions_srt(cues), encoding="utf-8"); made.append(p.name)
            if want in ("vtt", "both"):
                p = out.with_suffix(".vtt"); p.write_text(captions_vtt(cues), encoding="utf-8"); made.append(p.name)
            job["captions"] = made
        except OSError:
            log.exception("writing caption file")

    def _in_library(self, path):
        try:
            Path(path).resolve().relative_to(Path(self.app.library.root).resolve())
            return True
        except ValueError:
            return False

    def describe(self, path):
        """What the finished file really is, read back with FFprobe (not the settings that were asked for)."""
        info = self.app.ff.probe(path) if self.app.ff.ok else {}
        audio = info.get("audio") or []
        first = audio[0] if audio and isinstance(audio[0], dict) else {}
        return {"width": info.get("width"), "height": info.get("height"), "fps": info.get("fps"), "codec": info.get("codec"),
                "duration": info.get("duration"), "audio_tracks": len(audio), "audio_codec": first.get("codec"),
                "sample_rate": first.get("sample_rate"), "channels": first.get("channels")}

    def out_dir(self, project, src):
        """The folder an edit is saved in: the one picked in the export dialog, or next to its clip."""
        folder = str(project.get("export", {}).get("folder") or "").strip()
        if not folder:
            return Path(src).parent
        d = Path(folder).expanduser()
        if not d.is_dir():
            raise ValueError(f"The folder {folder} isn't available. Pick another one.")
        return d

    def check(self, project):
        """Everything worth knowing before an export starts: where it goes, and anything that would stop it."""
        lib, ff = self.app.library, self.app.ff
        problems, warnings = [], []
        entry = lib.get(project.get("clip_id"))
        if not entry:
            return {"problems": ["This clip isn't in the library any more."], "warnings": [], "path": None}
        src = lib.path(entry["id"])
        if not Path(src).exists():
            problems.append("The clip's video file is missing.")
        try:
            d = self.out_dir(project, src)
        except ValueError as e:
            return {"problems": [str(e)], "warnings": [], "path": None}
        ex = project.get("export", {})
        title = (ex.get("title") or f"{entry['title']} edit").strip()
        fmt = ex.get("format", "mp4")
        ext = "." + (fmt if fmt in VIDEO_FORMATS or fmt in AUDIO_ONLY else "mp4")
        if fmt == "mp3" and not ff.has_encoder("libmp3lame"):
            ext = ".m4a"
        if fmt == "flac" and not ff.has_encoder("flac"):
            ext = ".m4a"
        want = d / f"{safe_name(title)}{ext}"
        path = unique_path(want)
        probe = d / f".waver-write-test-{uuid.uuid4().hex[:6]}"
        try:
            probe.write_bytes(b"")
            probe.unlink()
        except OSError:
            problems.append(f"Waver can't save files in {d}. Pick another folder.")
        free = shutil.disk_usage(d).free if d.exists() else 0
        need = float(project.get("estimate_mb") or 0) * 1024 * 1024
        if free and free < max(need * 1.2, 200 * 1024 * 1024):
            problems.append(f"Only {free / 1024 ** 3:.1f} GB free on that drive.")
        for kind, items in (("image", project.get("overlays") or []), ("sound", project.get("sfx") or [])):
            missing = 0
            for it in items:
                try:
                    if not Path(self.app.assets.path(it["asset"])).exists():
                        missing += 1
                except (KeyError, TypeError):
                    missing += 1
            if missing:
                warnings.append(f"{missing} {kind}{'s' if missing > 1 else ''} can't be found and will be left out.")
        return {"problems": problems, "warnings": warnings, "path": str(path), "renamed": path != want, "folder": str(d),
                "in_library": self._in_library(path), "free": free}

    def _run_edit(self, job):
        lib, ff = self.app.library, self.app.ff
        project = job["project"]
        entry = lib.get(job["clip_id"])
        src = lib.path(job["clip_id"])
        info = ff.probe(src)
        ex = project.get("export", {})
        workdir = Path(tempfile.mkdtemp(prefix="waver_export_"))
        try:
            p0 = self._render_transitions(job, src, info, project, workdir)
            if job["state"] == "cancelled":
                return
            p0 = self._render_effects(job, src, info, project, workdir, p0)
            if job["state"] == "cancelled":
                return
            encoder = ff.file_encoder(self.app.settings["encoder"], "h264")
            target = float(ex.get("target_mb") or 0)
            folder = self.out_dir(project, src)
            job["phase"] = "Encoding"
            for attempt in (encoder, "x264"):
                cmd, out_dur, ext = build(ff, src, info, project, workdir, attempt, self.app.assets)
                out = unique_path(folder / f"{safe_name(job['title'])}{ext}")
                code, err = self._run_ffmpeg(job, cmd, out, out_dur, cwd=workdir, p0=p0)
                if job["state"] == "cancelled":
                    out.unlink(missing_ok=True)
                    return
                if code == 0 and target and out.exists() and out.stat().st_size > target * 1024 * 1024 * 1.01:
                    # a bit too big for the limit: shrink the bitrate in proportion and encode once more
                    ratio = target * 1024 * 1024 / out.stat().st_size * 0.95
                    project = dict(project, export=dict(ex, target_mb=target * ratio))
                    out.unlink(missing_ok=True)
                    cmd, out_dur, ext = build(ff, src, info, project, workdir, attempt, self.app.assets)
                    code, err = self._run_ffmpeg(job, cmd, out, out_dur, cwd=workdir, p0=p0)
                if code == 0:
                    mixed = ex.get("audio", "mix") == "mix"
                    names = ["Mixed audio"] if mixed else [t for t in (project.get("track_names") or [])]
                    self._done(job, out, None, entry["id"], names)
                    if job["state"] == "done":
                        self._write_captions(job, out, project, info, ex)
                    return
                log.error("export with %s failed: %s", attempt, err[-2000:])
                out.unlink(missing_ok=True)
                if attempt == "x264" or encoder == "x264" or ext in (".gif", ".mp3", ".m4a", ".wav", ".flac"):
                    job["state"], job["error"] = "error", (err.splitlines()[-1] if err else "Export failed")
                    return
                job["progress"] = 0.0  # GPU encoder refused; retry on the CPU
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _render_effects(self, job, src, info, project, workdir, p0):
        """Effects: export the joined picture once, losslessly, then render each effect stretch from it to a clip.
        Returns the progress share used so far."""
        ivs, fps = effect_intervals(info, project)
        if not ivs:
            return p0
        ff, ex = self.app.ff, project.get("export", {})
        base_proj = dict(project, texts=[], overlays=[], sfx=[], tracks=[{"index": k, "muted": True} for k in range(len(info.get("audio", [])))],
                         export=dict(ex, _base=True, color={}, fade_in=0, fade_out=0, target_mb=0, format="mp4"))
        cmd, out_dur, _ = build(ff, src, info, base_proj, workdir, "x264", self.app.assets)
        base = workdir / "base.mkv"
        job["phase"] = "Rendering effects"
        share = p0 + (1 - p0) * 0.3
        code, err = self._run_ffmpeg(job, cmd, base, out_dur, cwd=workdir, p0=p0, p1=p0 + (share - p0) * 0.5)
        if code != 0 or job["state"] == "cancelled":
            if code != 0:
                log.error("effects base pass failed: %s", err[-1500:])
                self.app.notify("warning", "Effects couldn't be rendered", "The video was exported without them.")
            return p0
        b = ff.probe(base)
        w, h = int(b.get("width") or 0), int(b.get("height") or 0)
        lossless = (["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv444p"]
                    if ff.has_encoder("libx264") else ["-c:v", "ffv1", "-pix_fmt", "yuv444p"])
        total = sum(f1 - f0 for f0, f1, _ in ivs)
        done = 0
        mid = p0 + (share - p0) * 0.5
        for k, (f0, f1, live) in enumerate(ivs):
            def prog(f, base_=done, n=f1 - f0):
                job["progress"] = mid + (share - mid) * (base_ + f * n) / total
                self.app.emit("export", self.public(job))
            passes = [(i, p_, (f0 - e0) / (e1 - e0), (f1 - e0) / (e1 - e0), pk, mask) for i, p_, e0, e1, pk, mask in live]
            try:
                transitions.render_passes(ff.path, base, passes, f0 / fps, f1 - f0, f"{fps:g}", w, h, fx_file(workdir, k), lossless,
                                          progress=prog, cancelled=lambda: job["state"] == "cancelled")
            except InterruptedError:
                return share
            except Exception:
                log.exception("effect stretch %d", k)
                fx_file(workdir, k).unlink(missing_ok=True)
                self.app.notify("warning", "An effect couldn't be rendered", "That stretch was exported without it.")
            done += f1 - f0
        job.pop("phase", None)
        return share

    def _render_transitions(self, job, src, info, project, workdir):
        """Render every transition to a short lossless clip before the main encode. Returns the progress share used."""
        ff = self.app.ff
        segs, flips, plan, fps = transition_plan(info, project)
        aplan = anim_plan(info, project)
        if not plan and not aplan:
            return 0.0
        geo, w, h = _geometry(info, project.get("export", {}))
        lossless = (["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv444p"]
                    if ff.has_encoder("libx264") else ["-c:v", "ffv1", "-pix_fmt", "yuv444p"])
        total = sum(x["frames"] for x in plan) + sum(x["frames"] for x in aplan)
        share = 0.45  # of the progress bar
        done = 0
        job["phase"] = "Rendering transitions"
        for item in plan:
            k = item["k"]
            (a0, b0, s0), (a1, b1, s1) = segs[k], segs[k + 1]
            half = item["d"] / 2

            def prog(f, base=done, n=item["frames"]):
                job["progress"] = share * (base + f * n) / total
                self.app.emit("export", self.public(job))
            try:
                transitions.render_clip(ff.path, src, item, b0 - half * s0, s0, a1 - half * s1, s1, f"{fps:g}", ",".join(geo),
                                        w, h, transition_file(workdir, k), lossless, progress=prog,
                                        cancelled=lambda: job["state"] == "cancelled", flips=(flips[k], flips[k + 1]))
            except InterruptedError:
                return share
            except Exception:
                log.exception("transition %s at cut %d", item["id"], k)
                transition_file(workdir, k).unlink(missing_ok=True)  # that cut exports as a plain cut
                self.app.notify("warning", "A transition couldn't be rendered", "That cut was exported without it.")
            done += item["frames"]
        if aplan:
            job["phase"] = "Rendering animations"
        for item in aplan:
            def prog(f, base=done, n=item["frames"]):
                job["progress"] = share * (base + f * n) / total
                self.app.emit("export", self.public(job))
            out = anim_file(workdir, item["k"], item["kind"])
            try:
                transitions.render_single(ff.path, src, item["id"], item["params"], item["start"], item["speed"], item["frames"],
                                          f"{fps:g}", ",".join(geo), w, h, out, lossless, flip=item["flip"], progress=prog,
                                          cancelled=lambda: job["state"] == "cancelled")
            except InterruptedError:
                return share
            except Exception:
                log.exception("animation %s on part %d", item["id"], item["k"])
                out.unlink(missing_ok=True)  # that part exports without it
                self.app.notify("warning", "An animation couldn't be rendered", "That part was exported without it.")
            done += item["frames"]
        job.pop("phase", None)
        return share

    def _run_trim(self, job):
        lib, ff = self.app.library, self.app.ff
        src = lib.path(job["clip_id"])
        out = unique_path(src.parent / f"{safe_name(job['title'])}{src.suffix}")
        dur = job["b"] - job["a"]
        cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{job['a']:.3f}", "-i", str(src),
               "-t", f"{dur:.3f}", "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero",
               "-movflags", "+faststart", "-progress", "pipe:1", "-nostats"]
        code, err = self._run_ffmpeg(job, cmd, out, dur)
        if job["state"] == "cancelled":
            out.unlink(missing_ok=True)
            return
        if code != 0:
            job["state"], job["error"] = "error", err.splitlines()[-1] if err else "Trim failed"
            return
        self._done(job, out, None, job["clip_id"], lib.get(job["clip_id"]).get("tracks", []))

    def _run_montage(self, job):
        lib, ff = self.app.library, self.app.ff
        items = [(lib.path(i), ff.probe(lib.path(i))) for i in job["ids"]]
        encoder = ff.file_encoder(self.app.settings["encoder"], "h264")
        first = lib.get(job["ids"][0])
        folder = lib.root / safe_name(first["game"], "Clips")
        folder.mkdir(parents=True, exist_ok=True)
        for attempt in (encoder, "x264"):
            cmd, total = build_montage(ff, items, job.get("opts", {}), attempt)
            out = unique_path(folder / f"{safe_name(job['title'])}.mp4")
            code, err = self._run_ffmpeg(job, cmd, out, total)
            if job["state"] == "cancelled":
                out.unlink(missing_ok=True)
                return
            if code == 0:
                self._done(job, out, first["game"], None, ["Mixed audio"])
                return
            out.unlink(missing_ok=True)
            log.error("montage with %s failed: %s", attempt, err[-1500:])
            if attempt == "x264" or encoder == "x264":
                job["state"], job["error"] = "error", err.splitlines()[-1] if err else "Combining failed"
                return
